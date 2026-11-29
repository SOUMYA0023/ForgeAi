"""validate_agent: schema + referential + policy checks on the generated definition; deterministic repair once."""
from sqlalchemy import select

from app.db.models import Agent, AgentVersion, Document
from app.db.session import session_scope
from app.factory.context import BuildContext, StageFailed
from app.factory.generator import enforce_sections
from app.runtime.definition import SECTION_ORDER, AgentDefinition
from app.tools.registry import REGISTRY


async def check_definition(definition: dict, req: dict | None = None) -> list[str]:
    errors: list[str] = []
    try:
        d = AgentDefinition.model_validate(definition)
    except Exception as e:
        return [f"schema: {str(e)[:500]}"]
    async with session_scope() as s:
        found = set((await s.scalars(select(Document.id).where(Document.id.in_(d.knowledge.document_ids)))).all()) if d.knowledge.document_ids else set()
    for i in d.knowledge.document_ids:
        if i not in found:
            errors.append(f"knowledge: document {i} does not exist")
    if not d.knowledge.document_ids:
        errors.append("knowledge: no documents bound")
    for t in d.tools:
        if t.name not in REGISTRY:
            errors.append(f"tools: '{t.name}' is not in the registry")
        if not t.justification.strip() or not t.requirement_ref.strip():
            errors.append(f"tools: '{t.name}' lacks a justification or requirement reference")
    for k in SECTION_ORDER:
        if not getattr(d.system_prompt.sections, k).strip():
            errors.append(f"system_prompt: section '{k}' is empty")
    refusal = d.system_prompt.sections.refusal_rules.lower()
    for topic in d.scope.must_refuse:
        if topic.lower() not in refusal:
            errors.append(f"refusal_rules: must-refuse topic '{topic}' is not stated")
    return errors


async def run(ctx: BuildContext) -> dict:
    definition = await ctx.load("agent_definition_draft")
    req = await ctx.load("requirements")
    errors = await check_definition(definition, req)
    repaired = False
    if errors:
        await ctx.emit(f"Definition failed {len(errors)} check(s); applying deterministic repair once.", level="warning")
        secs, _ = enforce_sections(dict(definition["system_prompt"]["sections"]), req)
        definition["system_prompt"]["sections"] = secs
        definition["tools"] = [t for t in definition["tools"] if t["name"] in REGISTRY and t.get("justification") and t.get("requirement_ref")]
        repaired = True
        errors2 = await check_definition(definition, req)
        if errors2:
            raise StageFailed("agent definition invalid after repair: " + "; ".join(errors2))
    async with session_scope() as s:
        agent = await s.scalar(select(Agent).where(Agent.build_id == ctx.build_id))
        if agent is None:
            agent = Agent(build_id=ctx.build_id, name=definition["agent"]["name"], description=definition["agent"]["description"], current_version=1)
            s.add(agent)
            await s.flush()
            s.add(AgentVersion(agent_id=agent.id, version=1, definition=definition, parent_version=None, change_log=[{"note": "initial generation"}]))
        definition["agent"]["id"] = agent.id
    await ctx.emit("Agent definition is schema-valid; documents, tools, sections and refusal coverage verified.", kind="agent")
    return {"definition": definition, "checks_failed_before_repair": errors, "repaired": repaired, "agent_id": definition["agent"]["id"]}
