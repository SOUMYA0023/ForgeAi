import asyncio
import json

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sse_starlette.sse import EventSourceResponse

from app.artifacts.export import export_zip
from app.artifacts.store import latest_artifact, list_artifacts, save_artifact
from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import client_ip, limiter, require_access_code
from app.db.models import Agent, Build, CaseResult, Chunk, Document, EvalRun, Event, Iteration, Status, StageRun
from app.db.session import session_scope
from app.factory.orchestrator import stage_list
from app.factory.requirements import to_markdown as req_md
from app.factory.service import BuildRejected, create_build, enqueue_build, queue_position

router = APIRouter(tags=["builds"])

HIDDEN_KINDS = {"intake_answers_preset"}


async def _get_build(s, build_id: str) -> Build:
    b = await s.get(Build, build_id)
    if b is None:
        b = await s.scalar(select(Build).where(Build.serial == build_id.upper()))
    if b is None:
        raise ApiError(404, "not_found", "Build not found.")
    return b


def _build_summary(b: Build, agent: Agent | None) -> dict:
    return {
        "id": b.id, "serial": b.serial, "status": b.status, "current_stage": b.current_stage, "brief": b.brief, "unattended": b.unattended,
        "readiness": b.readiness, "final_score": b.final_score, "is_demo": b.is_demo, "error": b.error,
        "created_at": b.created_at, "started_at": b.started_at, "finished_at": b.finished_at,
        "agent": {"id": agent.id, "name": agent.name, "version": agent.current_version} if agent else None,
        "models": b.model_config_snapshot,
    }


@router.post("/builds", dependencies=[Depends(require_access_code)])
async def create(
    request: Request,
    brief: str = Form(...),
    files: list[UploadFile] = File(...),
    unattended: bool = Form(True),
    pause_for_requirements: bool = Form(False),
    budget_calls: int | None = Form(None),
    budget_minutes: float | None = Form(None),
):
    s = get_settings()
    limiter.check(f"build:{client_ip(request)}", s.rate_limit_builds_per_hour, 3600)
    max_bytes = s.upload_max_mb * 1024 * 1024
    payload = []
    for f in files[: s.upload_max_files + 1]:
        data = await f.read(max_bytes + 1)
        payload.append((f.filename or "document", data))
    budget = {}
    if budget_calls:
        budget["max_calls"] = max(20, min(int(budget_calls), s.budget_max_calls))
    if budget_minutes:
        budget["max_minutes"] = max(2.0, min(float(budget_minutes), float(s.budget_max_minutes)))
    try:
        b = await create_build(brief, payload, unattended=unattended, budget=budget, pause_for_requirements=pause_for_requirements)
    except BuildRejected as e:
        raise ApiError(400, "build_rejected", str(e))
    return {"id": b.id, "serial": b.serial, "status": b.status, "rejected_uploads": b.meta.get("rejected_uploads", []), "queue_position": await queue_position(b.id)}


@router.get("/builds")
async def list_builds(limit: int = 50):
    async with session_scope() as s:
        rows = (await s.execute(select(Build, Agent).outerjoin(Agent, Agent.build_id == Build.id).order_by(Build.created_at.desc()).limit(min(limit, 200)))).all()
        return [_build_summary(b, a) | {"brief": b.brief[:240]} for b, a in rows]


@router.get("/builds/{build_id}")
async def get_build(build_id: str):
    async with session_scope() as s:
        b = await _get_build(s, build_id)
        agent = await s.scalar(select(Agent).where(Agent.build_id == b.id))
        runs = (await s.scalars(select(StageRun).where(StageRun.build_id == b.id).order_by(StageRun.id))).all()
        docs = (await s.execute(select(Document.id, Document.filename, Document.size, Document.status, Document.error, Document.page_count, Document.title, Document.mime).where(Document.build_id == b.id).order_by(Document.filename))).all()
        chunk_counts = dict((await s.execute(select(Chunk.document_id, func.count(func.distinct(Chunk.ordinal))).where(Chunk.build_id == b.id).group_by(Chunk.document_id))).all())
        kinds = [a.kind for a in await list_artifacts(s, b.id) if a.kind not in HIDDEN_KINDS]
    stages = []
    latest: dict[str, StageRun] = {}
    first_start: dict[str, object] = {}
    for r in runs:
        latest[r.stage] = r
        first_start.setdefault(r.stage, r.started_at)
    for st in stage_list():
        r = latest.get(st["name"])
        dur = (r.finished_at - first_start[st["name"]]).total_seconds() if r and r.finished_at else None
        stages.append({**st, "status": r.status if r else "pending", "attempt": r.attempt if r else 0, "started_at": first_start.get(st["name"]), "finished_at": r.finished_at if r else None, "duration_s": round(dur, 1) if dur is not None else None, "error": r.error if r and r.status == Status.FAILED else None})
    return _build_summary(b, agent) | {
        "stages": stages,
        "documents": [{"id": d[0], "filename": d[1], "bytes": d[2], "status": d[3], "error": d[4], "pages": d[5], "title": d[6], "mime": d[7], "chunks": chunk_counts.get(d[0], 0)} for d in docs],
        "artifacts": kinds,
        "queue_position": await queue_position(b.id) if b.status == Status.QUEUED else None,
        "intake_deadline": b.intake_deadline,
        "checkpoint": (b.meta or {}).get("checkpoint") if b.status == Status.NEEDS_INPUT else None,
        "budget_final": (b.meta or {}).get("budget_final"),
        "rejected_uploads": (b.meta or {}).get("rejected_uploads", []),
    }


@router.get("/builds/{build_id}/events")
async def events(build_id: str, request: Request):
    async with session_scope() as s:
        b = await _get_build(s, build_id)
    bid = b.id
    try:
        last_id = int(request.headers.get("last-event-id") or request.query_params.get("after") or 0)
    except ValueError:
        last_id = 0

    async def gen():
        nonlocal last_id
        idle = 0
        while True:
            if await request.is_disconnected():
                break
            async with session_scope() as s:
                evs = (await s.scalars(select(Event).where(Event.build_id == bid, Event.id > last_id).order_by(Event.id).limit(200))).all()
                status = await s.scalar(select(Build.status).where(Build.id == bid))
            for e in evs:
                last_id = e.id
                yield {"id": str(e.id), "event": "build_event", "data": json.dumps({"id": e.id, "ts": e.ts.isoformat(), "stage": e.stage, "level": e.level, "kind": e.kind, "message": e.message, "payload": e.payload})}
            if not evs:
                idle += 1
                if status in (Status.COMPLETED, Status.FAILED) and idle > 1:
                    yield {"event": "end", "data": json.dumps({"status": status})}
                    break
                if idle % 15 == 0:
                    yield {"event": "ping", "data": "{}"}
            else:
                idle = 0
            await asyncio.sleep(1.0)

    return EventSourceResponse(gen(), headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"})


@router.get("/builds/{build_id}/events/history")
async def events_history(build_id: str, after: int = 0, limit: int = 2000):
    async with session_scope() as s:
        b = await _get_build(s, build_id)
        evs = (await s.scalars(select(Event).where(Event.build_id == b.id, Event.id > after).order_by(Event.id).limit(min(limit, 5000)))).all()
    return [{"id": e.id, "ts": e.ts, "stage": e.stage, "level": e.level, "kind": e.kind, "message": e.message, "payload": e.payload} for e in evs]


@router.get("/builds/{build_id}/intake")
async def get_intake(build_id: str):
    async with session_scope() as s:
        b = await _get_build(s, build_id)
        qs = await latest_artifact(s, b.id, "intake_questions")
        final = await latest_artifact(s, b.id, "intake")
    return {"status": b.status, "unattended": b.unattended, "deadline": b.intake_deadline, "questions": qs.content_json if qs else None, "final": final.content_json if final else None}


class IntakeAnswers(BaseModel):
    answers: dict[str, str | None] = {}


@router.post("/builds/{build_id}/intake/answers", dependencies=[Depends(require_access_code)])
async def answer_intake(build_id: str, body: IntakeAnswers):
    async with session_scope() as s:
        b = await _get_build(s, build_id)
        if b.status != Status.NEEDS_INPUT:
            raise ApiError(409, "not_paused", "This build is not waiting for intake answers.")
        qs = await latest_artifact(s, b.id, "intake_questions")
        valid = {q["id"] for q in (qs.content_json["questions"] if qs else [])}
        answers = {k: (v or "").strip()[:1000] for k, v in body.answers.items() if k in valid and (v or "").strip()}
        await save_artifact(s, b.id, "intake_answers", {"answers": answers, "proceed": True, "reason": "user"})
    await enqueue_build(b.id)
    return {"ok": True, "answered": len(answers)}


@router.post("/builds/{build_id}/intake/proceed", dependencies=[Depends(require_access_code)])
async def proceed_intake(build_id: str):
    return await answer_intake(build_id, IntakeAnswers(answers={}))


class RequirementsPatch(BaseModel):
    requirements: dict


@router.patch("/builds/{build_id}/requirements", dependencies=[Depends(require_access_code)])
async def patch_requirements(build_id: str, body: RequirementsPatch):
    async with session_scope() as s:
        b = await _get_build(s, build_id)
        if b.status != Status.NEEDS_INPUT or (b.meta or {}).get("checkpoint") != "requirements":
            raise ApiError(409, "not_paused", "Requirements can only be edited while the build is paused at the requirements checkpoint.")
        cur = await latest_artifact(s, b.id, "requirements")
        req = dict(cur.content_json)
        incoming = body.requirements
        for key in ("agent_name", "purpose", "audience", "tone", "scope", "out_of_scope_behaviour"):
            if key in incoming:
                if not isinstance(incoming[key], str) or not incoming[key].strip():
                    raise ApiError(422, "invalid_requirements", f"'{key}' must be a non-empty string")
                req[key] = incoming[key].strip()[:2000]
        for key, field, prefix in (("must_answer", "topic", "MA"), ("must_refuse", "topic", "MR")):
            if key in incoming:
                if not isinstance(incoming[key], list) or not all(isinstance(x, str) and x.strip() for x in incoming[key]):
                    raise ApiError(422, "invalid_requirements", f"'{key}' must be a list of non-empty strings")
                old = {x[field].lower(): x for x in req[key]}
                req[key] = [old.get(t.strip().lower(), {"id": f"{prefix}-{i + 1}", field: t.strip(), **({"reason": "added by reviewer"} if key == "must_refuse" else {})}) | {"id": f"{prefix}-{i + 1}"} for i, t in enumerate(incoming[key])]
        req["changes_from_groundability"] = req.get("changes_from_groundability", []) + ["Requirements edited by a reviewer at the checkpoint."]
        await save_artifact(s, b.id, "requirements", req)
        await save_artifact(s, b.id, "requirements_md", content_text=req_md(req))
    return req


@router.post("/builds/{build_id}/requirements/approve", dependencies=[Depends(require_access_code)])
async def approve_requirements(build_id: str):
    async with session_scope() as s:
        b = await _get_build(s, build_id)
        if b.status != Status.NEEDS_INPUT or (b.meta or {}).get("checkpoint") != "requirements":
            raise ApiError(409, "not_paused", "This build is not waiting at the requirements checkpoint.")
        await save_artifact(s, b.id, "requirements_approved", {"approved": True})
        b.meta = {**(b.meta or {}), "checkpoint": None}
    await enqueue_build(b.id)
    return {"ok": True}


@router.post("/builds/{build_id}/retry", dependencies=[Depends(require_access_code)])
async def retry(build_id: str):
    async with session_scope() as s:
        b = await _get_build(s, build_id)
        if b.status != Status.FAILED:
            raise ApiError(409, "not_failed", "Only failed builds can be retried.")
    await enqueue_build(b.id)
    return {"ok": True}


@router.get("/builds/{build_id}/artifacts/{kind}")
async def get_artifact(build_id: str, kind: str):
    if kind in HIDDEN_KINDS:
        raise ApiError(404, "not_found", "Artifact not found.")
    async with session_scope() as s:
        b = await _get_build(s, build_id)
        a = await latest_artifact(s, b.id, kind)
    if a is None:
        raise ApiError(404, "not_found", f"Artifact '{kind}' not available yet.")
    return {"kind": a.kind, "version": a.version, "created_at": a.created_at, "json": a.content_json, "text": a.content_text}


@router.get("/builds/{build_id}/export.zip")
async def download_zip(build_id: str):
    async with session_scope() as s:
        b = await _get_build(s, build_id)
    data = await export_zip(b.id)
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{b.serial}.zip"'})


@router.get("/builds/{build_id}/evaluations")
async def evaluations(build_id: str):
    async with session_scope() as s:
        b = await _get_build(s, build_id)
        runs = (await s.scalars(select(EvalRun).where(EvalRun.build_id == b.id).order_by(EvalRun.created_at))).all()
        out = []
        for r in runs:
            results = (await s.scalars(select(CaseResult).where(CaseResult.run_id == r.id).order_by(CaseResult.case_id))).all()
            out.append({"id": r.id, "label": r.label, "agent_version": r.agent_version, "scores": r.scores, "calibration": r.calibration, "created_at": r.created_at,
                        "cells": [{"case_id": c.case_id, "passed": c.passed, "failure_category": c.failure_category} for c in results]})
    return out


@router.get("/builds/{build_id}/evaluations/{run_id}/cases/{case_id}")
async def case_dossier(build_id: str, run_id: str, case_id: str):
    async with session_scope() as s:
        b = await _get_build(s, build_id)
        cr = await s.scalar(select(CaseResult).join(EvalRun, EvalRun.id == CaseResult.run_id).where(EvalRun.build_id == b.id, CaseResult.run_id == run_id, CaseResult.case_id == case_id))
        es = await latest_artifact(s, b.id, "eval_set")
    if cr is None:
        raise ApiError(404, "not_found", "Case result not found.")
    case = next((c for c in es.content_json["cases"] if c["case_id"] == case_id), None)
    return {"case": case, "passed": cr.passed, "failure_category": cr.failure_category, "response": cr.response, **cr.judge_evidence}


@router.get("/builds/{build_id}/iterations")
async def iterations(build_id: str):
    async with session_scope() as s:
        b = await _get_build(s, build_id)
        its = (await s.scalars(select(Iteration).where(Iteration.build_id == b.id).order_by(Iteration.number))).all()
        opt = await latest_artifact(s, b.id, "optimize")
    return {"iterations": [i.data for i in its], "stop_reason": opt.content_json.get("stop_reason") if opt else None, "best_version": opt.content_json.get("best_version") if opt else None}


@router.get("/chunks/{chunk_id}")
async def chunk(chunk_id: str):
    async with session_scope() as s:
        row = (await s.execute(select(Chunk, Document.title, Document.filename).join(Document, Document.id == Chunk.document_id).where(Chunk.id == chunk_id))).first()
    if not row:
        raise ApiError(404, "not_found", "Chunk not found.")
    c, title, fn = row
    return {"id": c.id, "document": title or fn, "filename": fn, "page": c.page, "row_start": c.row_start, "row_end": c.row_end, "heading": c.heading, "text": c.text}
