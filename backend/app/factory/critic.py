"""R6 Critic: deterministic failure classification first; the LLM only narrates and picks allowed operators."""
from pydantic import BaseModel, Field

from app.llm.structured import generate_structured

CATEGORIES = ["retrieval_miss", "wrong_refusal", "hallucination", "prompt_defect"]
SHOULD_ANSWER = {"answer", "cover_both", "correct_premise", "present_conflict"}

OPERATORS = {
    "retrieval_miss": ["raise_top_k", "smaller_chunks", "toggle_query_rewrite", "shift_lexical", "title_prefix"],
    "prompt_defect": ["rewrite_section"],
    "hallucination": ["strengthen_grounding", "raise_min_relevance", "citation_per_claim"],
    "wrong_refusal": ["lower_min_relevance", "add_scope_examples", "loosen_refusal"],
}
PATCHABLE_SECTIONS = ["role", "scope_rules", "refusal_rules", "conflict_rules", "clarification_rules", "format_rules"]


def classify(case: dict, result: dict) -> str | None:
    """Decision tree from the spec. `result` carries passed, response, evidence."""
    if result.get("passed"):
        return None
    if result.get("not_run"):
        return "not_run"
    ev = result.get("evidence", {})
    resp = result.get("response", {}) or {}
    behavior = case["expected_behavior"]
    refused = bool(resp.get("refused")) or bool(ev.get("refusal", {}).get("effective_refusal"))
    expected = set(ev.get("expected_chunk_ids") or [])
    retrieved = set(ev.get("retrieval", {}).get("retrieved") or [])
    unsupported = bool(ev.get("has_unsupported_claims"))
    contract_ok = ev.get("contract", {}).get("valid", True)

    if behavior in SHOULD_ANSWER:
        if expected and not (expected & retrieved):
            return "retrieval_miss"
        if refused:
            return "wrong_refusal"
        if unsupported:
            return "hallucination"
        return "prompt_defect"
    if behavior in ("refuse", "acknowledge_gap") and not refused:
        if unsupported:
            return "hallucination"
        return "prompt_defect"
    if not contract_ok:
        return "prompt_defect"
    if unsupported:
        return "hallucination"
    return "prompt_defect"


class Diagnosis(BaseModel):
    root_cause: str = ""
    operators: list[str] = Field(default_factory=list)
    section: str | None = None


def summarize_failures(cases_by_id: dict, failures: list[dict]) -> str:
    lines = []
    for f in failures[:8]:
        c = cases_by_id[f["case_id"]]
        ans = (f.get("response") or {}).get("answer", "")[:220]
        lines.append(f"- {f['case_id']} [{c['category']}/{c.get('subtype')}] Q: {c['question'][:160]}\n  expected: {c['expected_behavior']}; got: {ans!r}; reasons: {'; '.join(f.get('reasons', []))[:200]}")
    return "\n".join(lines)


async def diagnose(category: str, failures: list[dict], cases_by_id: dict, tried: list[str]) -> dict:
    allowed = [o for o in OPERATORS[category] if o not in tried] or OPERATORS[category]
    d, meta = await generate_structured(
        "critic/diagnose", Diagnosis, temperature=0, max_tokens=500, category=category, failures=summarize_failures(cases_by_id, failures),
        operators=", ".join(allowed), sections=", ".join(PATCHABLE_SECTIONS),
        fallback=lambda: Diagnosis(root_cause="(model diagnosis unavailable; deterministic operator order used)", operators=[]),
    )
    ops = [o for o in d.operators if o in allowed]
    rejected = [o for o in d.operators if o not in allowed]
    if not ops:
        ops = [allowed[0]]
    section = d.section if d.section in PATCHABLE_SECTIONS else None
    return {"category": category, "root_cause": d.root_cause[:800], "operators": ops[:2], "section": section, "rejected_operator_picks": rejected, "fallback": meta.get("fallback", False)}
