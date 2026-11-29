"""R2 Requirements draft. Finalised by the groundability stage, which folds its findings back in."""
import re

from pydantic import BaseModel, Field, field_validator

from app.factory.context import BuildContext
from app.factory.intake import inventory_text
from app.factory.verify import is_near_duplicate, normalize, overlap_ratio
from app.ingestion.embedder import cosine, embed
from app.llm.structured import generate_structured

MAX_MUST_ANSWER = 12
# A capability must be traceable to the brief: shared words, or a brief sentence that says the same thing
BRIEF_OVERLAP = 0.5
BRIEF_SIM = 0.72


class RequirementsDraft(BaseModel):
    agent_name: str = Field(..., min_length=2, max_length=80)
    purpose: str = Field(..., min_length=5)
    audience: str = "General users"
    tone: str = "Clear, concise and professional"
    scope: str = ""
    must_answer: list[str] = Field(default_factory=list, description="knowledge topics the agent must answer from documents")
    capabilities: list[str] = Field(default_factory=list, description="actions: lookups, calculations, comparisons, date maths")
    must_refuse: list[str] = Field(default_factory=list)
    live_data_needs: list[str] = Field(default_factory=list)
    out_of_scope_behaviour: str = "Politely say the question is outside what the assistant covers and suggest who to ask."

    @field_validator("must_answer", "capabilities", "must_refuse", "live_data_needs", mode="before")
    @classmethod
    def coerce_list(cls, v):
        if isinstance(v, str):
            return [x.strip() for x in re.split(r"[;\n]", v) if x.strip()]
        return [str(x).strip() for x in (v or []) if str(x).strip()]


def _fallback(brief: str, inventory: list[dict]):
    def make():
        first = re.split(r"(?<=[.!?])\s", brief.strip(), maxsplit=1)[0][:200]
        topics = []
        for d in inventory:
            topics.extend(d.get("outline", [])[:3] or [d["title"]])
        return RequirementsDraft(agent_name="Document Assistant", purpose=first or "Answer questions from the provided documents", must_answer=topics[:8])

    return make


def with_ids(draft: RequirementsDraft, intake: dict) -> dict:
    req = draft.model_dump()
    # Cap the topic list: small models sometimes list every section heading, which multiplies checks without adding signal
    req["must_answer"] = [{"id": f"MA-{i + 1}", "topic": t} for i, t in enumerate(list(dict.fromkeys(draft.must_answer))[:MAX_MUST_ANSWER])]
    req["capabilities"] = [{"id": f"CAP-{i + 1}", "capability": t} for i, t in enumerate(dict.fromkeys(draft.capabilities))]
    req["must_refuse"] = [{"id": f"MR-{i + 1}", "topic": t, "reason": "requested by brief or intake"} for i, t in enumerate(dict.fromkeys(draft.must_refuse))]
    req["live_data_needs"] = [{"id": f"LD-{i + 1}", "need": t} for i, t in enumerate(dict.fromkeys(draft.live_data_needs))]
    req["assumptions"] = intake.get("assumptions", [])
    req["acknowledge_gaps"] = []
    req["conflict_rules"] = []
    req["risks"] = []
    req["changes_from_groundability"] = []
    return req


def requirement_index(req: dict) -> dict[str, str]:
    idx = {}
    for m in req.get("must_answer", []):
        idx[m["id"]] = m["topic"]
    for c in req.get("capabilities", []):
        idx[c["id"]] = c["capability"]
    for l in req.get("live_data_needs", []):
        idx[l["id"]] = l["need"]
    for r in req.get("must_refuse", []):
        idx[r["id"]] = r["topic"]
    return idx


def to_markdown(req: dict) -> str:
    lines = [f"# Requirements: {req['agent_name']}", "", f"**Purpose:** {req['purpose']}", f"**Audience:** {req['audience']}", f"**Tone:** {req['tone']}"]
    if req.get("scope"):
        lines.append(f"**Scope:** {req['scope']}")
    lines += ["", "## Must answer"] + ([f"- `{m['id']}` {m['topic']}" for m in req["must_answer"]] or ["- (none)"])
    lines += ["", "## Capabilities"] + ([f"- `{c['id']}` {c['capability']}" for c in req["capabilities"]] or ["- (none)"])
    lines += ["", "## Must refuse"] + ([f"- `{r['id']}` {r['topic']} ({r.get('reason', '')})" for r in req["must_refuse"]] or ["- (none)"])
    if req.get("live_data_needs"):
        lines += ["", "## Live / external data needs"] + [f"- `{l['id']}` {l['need']}" for l in req["live_data_needs"]]
    if req.get("acknowledge_gaps"):
        lines += ["", "## Partially covered (answer with stated uncertainty)"] + [f"- {g['topic']}: {g['instruction']}" for g in req["acknowledge_gaps"]]
    if req.get("conflict_rules"):
        lines += ["", "## Conflicting sources"] + [f"- {c['topic']}: {c['rule']}" for c in req["conflict_rules"]]
    lines += ["", "## Out-of-scope behaviour", req["out_of_scope_behaviour"], "", "## Assumptions"] + ([f"- {a}" for a in req["assumptions"]] or ["- (none)"])
    if req.get("changes_from_groundability"):
        lines += ["", "## Changes applied by the groundability guard"] + [f"- {c}" for c in req["changes_from_groundability"]]
    if req.get("risks"):
        lines += ["", "## Risks"] + [f"- {r}" for r in req["risks"]]
    return "\n".join(lines) + "\n"


def _example_items(prompt_name: str) -> list[str]:
    """String values inside the prompt's few-shot example, used to catch copied example content."""
    from app.llm.prompts import load_prompt

    t = load_prompt(prompt_name)
    example = t.system.split("Example", 1)[1] if "Example" in t.system else ""
    return [normalize(x) for x in re.findall(r'"([^"]{6,})"', example)]


async def filter_draft(draft: RequirementsDraft, brief: str) -> tuple[RequirementsDraft, list[dict]]:
    """Deterministic guards against two small-model failure modes:
    1. copying the prompt's few-shot example into the output;
    2. inventing capabilities or live-data needs the brief never asked for (which would justify tools)."""
    removed: list[dict] = []
    examples = _example_items("requirements/draft")

    def copied(item: str) -> bool:
        n = normalize(item)
        return any(n == e or (len(n) > 12 and (n in e or e in n)) or is_near_duplicate(n, e) for e in examples)

    sentences = [x.strip() for x in re.split(r"(?<=[.!?])\s+|\n+", brief) if len(x.strip()) > 8] or [brief]
    svecs = await embed(sentences)

    async def grounded_in_brief(item: str) -> tuple[bool, float, float]:
        ov = overlap_ratio(item, brief)
        v = (await embed([item]))[0]
        sim = max(cosine(v, sv) for sv in svecs)
        return ov >= BRIEF_OVERLAP or sim >= BRIEF_SIM, round(ov, 2), round(sim, 3)

    data = draft.model_dump()
    for field in ("must_answer", "capabilities", "must_refuse", "live_data_needs"):
        kept = []
        for item in data[field]:
            if copied(item):
                removed.append({"field": field, "item": item, "reason": "copied from the prompt's few-shot example"})
                continue
            if field in ("capabilities", "live_data_needs"):
                ok, ov, sim = await grounded_in_brief(item)
                if not ok:
                    removed.append({"field": field, "item": item, "reason": f"not asked for in the brief (word overlap {ov}, best sentence similarity {sim})"})
                    continue
            kept.append(item)
        data[field] = kept
    return RequirementsDraft.model_validate(data), removed


async def run(ctx: BuildContext) -> dict:
    ingest = await ctx.load("ingest")
    intake = await ctx.load("intake")
    qa = "\n".join(f"- {q['question']} -> {q['effective']}{' (assumed)' if q['assumed'] else ''}" for q in intake["questions"]) or "(none)"
    draft, meta = await generate_structured(
        "requirements/draft",
        RequirementsDraft,
        temperature=0.2,
        max_tokens=1200,
        brief=ctx.brief,
        inventory=inventory_text(ingest["documents"]),
        intake=qa,
        fallback=_fallback(ctx.brief, ingest["documents"]),
    )
    if meta.get("fallback"):
        await ctx.emit("Requirements model output was unusable after repair; used a deterministic draft from the brief and document outline.", level="warning")
    draft, removed = await filter_draft(draft, ctx.brief)
    for r in removed:
        await ctx.emit(f"Removed {r['field']} item '{r['item']}': {r['reason']}.", kind="consequence")
    req = with_ids(draft, intake)
    req["filtered_items"] = removed
    await ctx.emit(
        f"Drafted requirements for '{req['agent_name']}': {len(req['must_answer'])} must-answer topics, {len(req['capabilities'])} capabilities, {len(req['must_refuse'])} must-refuse.",
        kind="requirements",
    )
    return req
