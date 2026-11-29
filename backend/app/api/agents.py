from collections import OrderedDict

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.artifacts.store import latest_artifact
from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import client_ip, limiter, require_access_code
from app.db.models import Agent, AgentVersion, Build, ChatMessage, ChatSession
from app.db.session import session_scope
from app.factory.validate import check_definition
from app.llm.budget import BudgetExhausted
from app.llm.provider import LLMError
from app.runtime.definition import AgentDefinition
from app.runtime.runner import AgentRunner

router = APIRouter(tags=["agents"])
_runners: "OrderedDict[tuple[str, int], AgentRunner]" = OrderedDict()


async def _runner(agent_id: str, version: int, definition: dict) -> AgentRunner:
    key = (agent_id, version)
    if key in _runners:
        _runners.move_to_end(key)
        return _runners[key]
    r = await AgentRunner.load(definition)
    _runners[key] = r
    while len(_runners) > 16:
        _runners.popitem(last=False)
    return r


async def _agent_and_def(s, agent_id: str, version: int | None = None):
    agent = await s.get(Agent, agent_id)
    if agent is None:
        raise ApiError(404, "not_found", "Agent not found.")
    v = await s.scalar(select(AgentVersion).where(AgentVersion.agent_id == agent.id, AgentVersion.version == (version or agent.current_version)))
    if v is None:
        raise ApiError(404, "not_found", "Agent version not found.")
    return agent, v


@router.get("/agents")
async def list_agents():
    async with session_scope() as s:
        rows = (await s.execute(select(Agent, Build).join(Build, Build.id == Agent.build_id).order_by(Agent.created_at.desc()))).all()
        out = []
        for a, b in rows:
            v = await s.scalar(select(AgentVersion).where(AgentVersion.agent_id == a.id, AgentVersion.version == a.current_version))
            d = v.definition if v else {}
            out.append({
                "id": a.id, "name": a.name, "description": a.description, "created_at": a.created_at, "version": a.current_version,
                "readiness": b.readiness, "score": b.final_score, "build_id": b.id, "serial": b.serial, "build_status": b.status, "is_demo": b.is_demo,
                "documents": len(d.get("knowledge", {}).get("document_ids", [])), "tools": [t["name"] for t in d.get("tools", [])],
            })
    return out


@router.get("/agents/{agent_id}")
async def get_agent(agent_id: str):
    async with session_scope() as s:
        agent, v = await _agent_and_def(s, agent_id)
        b = await s.get(Build, agent.build_id)
        versions = (await s.scalars(select(AgentVersion).where(AgentVersion.agent_id == agent.id).order_by(AgentVersion.version))).all()
        tool_cfg = await latest_artifact(s, b.id, "tool_config")
    return {
        "id": agent.id, "name": agent.name, "description": agent.description, "current_version": agent.current_version, "definition": v.definition,
        "build": {"id": b.id, "serial": b.serial, "status": b.status, "readiness": b.readiness, "final_score": b.final_score},
        "versions": [{"version": x.version, "parent_version": x.parent_version, "change_log": x.change_log, "created_at": x.created_at} for x in versions],
        "tool_config": tool_cfg.content_json if tool_cfg else None,
    }


@router.get("/agents/{agent_id}/versions/{version}")
async def get_version(agent_id: str, version: int):
    async with session_scope() as s:
        _, v = await _agent_and_def(s, agent_id, version)
    return {"version": v.version, "parent_version": v.parent_version, "definition": v.definition, "change_log": v.change_log}


class DefinitionPatch(BaseModel):
    definition: dict
    note: str = Field("edited in the UI", max_length=300)


@router.patch("/agents/{agent_id}/definition", dependencies=[Depends(require_access_code)])
async def patch_definition(agent_id: str, body: DefinitionPatch):
    async with session_scope() as s:
        agent, cur = await _agent_and_def(s, agent_id)
    try:
        AgentDefinition.model_validate(body.definition)
    except Exception as e:
        raise ApiError(422, "invalid_definition", "Definition does not match the schema.", {"error": str(e)[:1500]})
    new = dict(body.definition)
    # Documents cannot be swapped through this endpoint
    new["knowledge"] = {**new["knowledge"], "document_ids": cur.definition["knowledge"]["document_ids"], "documents": cur.definition["knowledge"].get("documents", [])}
    errors = await check_definition(new)
    if errors:
        raise ApiError(422, "invalid_definition", "Definition failed validation.", {"errors": errors})
    async with session_scope() as s:
        agent = await s.get(Agent, agent_id)
        latest = await s.scalar(select(AgentVersion.version).where(AgentVersion.agent_id == agent_id).order_by(AgentVersion.version.desc()).limit(1))
        version = latest + 1
        new["agent"] = {**new["agent"], "version": version, "id": agent_id}
        s.add(AgentVersion(agent_id=agent_id, version=version, definition=new, parent_version=agent.current_version, change_log=[{"note": body.note, "source": "manual edit"}]))
        agent.current_version = version
        agent.name = new["agent"]["name"]
    return {"version": version}


class ChatIn(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: str | None = None


@router.post("/agents/{agent_id}/chat")
async def chat(agent_id: str, body: ChatIn, request: Request):
    limiter.check(f"chat:{client_ip(request)}", get_settings().rate_limit_chat_per_minute, 60)
    async with session_scope() as s:
        agent, v = await _agent_and_def(s, agent_id)
        sess = await s.get(ChatSession, body.session_id) if body.session_id else None
        if sess is None or sess.agent_id != agent.id:
            sess = ChatSession(agent_id=agent.id)
            s.add(sess)
            await s.flush()
        history = [{"role": m.role, "content": m.content} for m in (await s.scalars(select(ChatMessage).where(ChatMessage.session_id == sess.id).order_by(ChatMessage.id))).all()][-8:]
        session_id, version, definition = sess.id, v.version, v.definition
    runner = await _runner(agent_id, version, definition)
    try:
        t = await runner.run_turn(body.message, history)
    except (LLMError, BudgetExhausted) as e:
        raise ApiError(503, "model_unavailable", "The language model is unavailable right now. Please try again shortly.", {"reason": str(e)[:200]})
    payload = t.to_dict()
    payload["retrieved"] = [{k: c[k] for k in ("chunk_id", "document", "page_or_rows", "dense_sim")} for c in payload["retrieved"]]
    async with session_scope() as s:
        s.add(ChatMessage(session_id=session_id, role="user", content=body.message))
        s.add(ChatMessage(session_id=session_id, role="assistant", content=t.response.answer, payload=payload))
    return {"session_id": session_id, "agent_version": version, **payload}


@router.delete("/agents/{agent_id}/chat/{session_id}")
async def reset_chat(agent_id: str, session_id: str):
    async with session_scope() as s:
        sess = await s.get(ChatSession, session_id)
        if sess and sess.agent_id == agent_id:
            await s.delete(sess)
    return {"ok": True}
