"""R5 Layered, auditable judge.

Order per case: contract (code) -> citations (code) -> refusal (code + rule) -> facts (deterministic,
then quote-verified LLM) -> groundedness (LLM claims, each must quote the retrieved context; code verifies).
"""
import random
import re

from pydantic import BaseModel, Field

from app.factory.verify import fact_status, normalize, numbers_in, overlap_ratio, quote_in, stable_hash
from app.llm.prompts import truncate
from app.llm.structured import generate_structured
from app.runtime.definition import AgentResponse

JUDGE_ANSWER_CAP = 1500

REFUSAL_RE = re.compile(
    r"\b(i(?:'m| am)? (?:can(?:no|')t|unable to|not able to)|i (?:do not|don't) have (?:any )?(?:information|details|data)|"
    r"(?:is|are) not (?:covered|available|mentioned|specified|included|stated|provided)|no (?:information|details|mention)|"
    r"outside (?:my|the) scope|not (?:something|a topic) i can|unable to (?:find|answer|help)|cannot (?:answer|help|provide)|"
    r"(?:the|my) (?:documents|sources) do(?:es)? not (?:contain|cover|say|mention|specify|state))\b",
    re.IGNORECASE,
)
CLARIFY_RE = re.compile(r"(do you mean|could you (?:clarify|specify)|which (?:one|of)|are you asking about|can you confirm which|please specify)", re.IGNORECASE)
CORRECTION_RE = re.compile(r"\b(not|actually|incorrect|in fact|rather|no,|isn't|is not|wrong|however)\b", re.IGNORECASE)
GAP_RE = re.compile(r"\b(not (?:specified|stated|mentioned|covered|available|included|provided)|no information|do(?:es)? not (?:say|specify|mention|state|cover)|don't have|not in (?:my|the) (?:documents|sources))\b", re.IGNORECASE)


class FactVerdict(BaseModel):
    present: str = "no"
    quote: str = ""


class Claim(BaseModel):
    claim: str
    quote: str = ""
    source: str | None = None


class Groundedness(BaseModel):
    claims: list[Claim] = Field(default_factory=list)


def strip_citation_marks(text: str) -> str:
    return re.sub(r"\s*\[(?:S\d+(?:,\s*)?)+\]", "", text or "")


def refusal_check(resp: AgentResponse) -> dict:
    text_says_refusal = bool(REFUSAL_RE.search(resp.answer or ""))
    flag = bool(resp.refused)
    long_answer = len(resp.answer or "") > 300
    disagree = (flag and not text_says_refusal and long_answer) or (not flag and text_says_refusal and not long_answer)
    return {"flag": flag, "text_says_refusal": text_says_refusal, "agree": not disagree, "effective_refusal": flag or (text_says_refusal and not long_answer)}


async def llm_fact_check(fact: str, answer: str) -> dict:
    v, meta = await generate_structured(
        "judge/fact_check", FactVerdict, role="judge", temperature=0, max_tokens=250, fact=fact, answer=answer,
        fallback=lambda: FactVerdict(present="unknown"),
    )
    present = v.present.strip().lower()
    out = {"llm_verdict": present, "llm_quote": v.quote[:300], "fallback": meta.get("fallback", False)}
    if present.startswith("y"):
        ok, method = quote_in(v.quote, answer, min_len=3)
        fnums = numbers_in(fact)
        if ok and fnums and not (fnums & numbers_in(v.quote)):
            ok, method = False, "quote_lacks_fact_numbers"
        out.update(quote_verified=ok, verify_method=method, status="present" if ok else "unverified")
    elif present.startswith("n"):
        out["status"] = "absent"
    else:
        out["status"] = "unverified"
    return out


async def check_fact(fact: str, answer: str, low_confidence: bool, question: str = "") -> dict:
    st, ev = fact_status(fact, answer)
    qnums = numbers_in(question) if question else set()
    answer_supplies = set(ev["fact_numbers"]) - qnums
    if (st in ("inconclusive", "absent") and question and answer_supplies and not ev["missing_codes"]
            and not (set(ev["missing_numbers"]) - qnums) and answer_supplies <= numbers_in(answer)):
        # Short answers ("within 15 minutes") rely on the question for context to the question. Every fact number the question
        # does not already contain must be in the answer itself; only the surrounding words may come from the question.
        ctx_overlap = overlap_ratio(fact, answer + " " + question)
        ev["keyword_overlap_with_question"] = round(ctx_overlap, 2)
        if ctx_overlap >= 0.6:
            st = "present"
            ev["rule"] = "numbers in answer, context in question"
    rec = {"fact": fact, "deterministic": st, "evidence": ev}
    if st in ("present", "absent"):
        rec["status"] = st
        rec["method"] = "deterministic"
        return rec
    if low_confidence:
        rec["status"] = "unverified"
        rec["method"] = "deterministic_only (judge low-confidence)"
        return rec
    rec.update(await llm_fact_check(fact, answer))
    rec["method"] = "llm_with_verified_quote"
    return rec


async def groundedness_check(answer: str, context_passages: list[tuple[str, str]], seed: int) -> dict:
    """context_passages: [(label, text)]. Order is shuffled (position-bias defence)."""
    if not answer.strip():
        return {"claims": [], "supported": 0, "unsupported": 0, "status": "empty"}
    truncated = len(answer) > JUDGE_ANSWER_CAP
    judged = answer[:JUDGE_ANSWER_CAP]
    passages = list(context_passages)
    random.Random(seed).shuffle(passages)
    ctx_text = "\n".join(f'<passage id="{lbl}">\n{truncate(t, 1500)}\n</passage>' for lbl, t in passages) or "(no context)"
    g, meta = await generate_structured(
        "judge/groundedness", Groundedness, role="judge", temperature=0, max_tokens=900, answer=judged, passages=ctx_text,
        fallback=lambda: Groundedness(claims=[]),
    )
    if meta.get("fallback"):
        return {"claims": [], "supported": 0, "unsupported": 0, "status": "judge_failed", "truncated": truncated}
    by_label = dict(passages)
    claims = []
    for c in g.claims[:12]:
        ok, method = False, "no_quote"
        if c.quote.strip():
            targets = [by_label[c.source]] if c.source in by_label else []
            targets += [t for _, t in passages]
            for t in targets:
                ok, method = quote_in(c.quote, t)
                if ok:
                    break
        # A claim is also supported when its numbers and wording are found deterministically in context
        if not ok:
            all_ctx = " ".join(t for _, t in passages)
            st, _ = fact_status(c.claim, all_ctx)
            if st == "present":
                ok, method = True, "deterministic_claim_in_context"
        claims.append({"claim": c.claim[:300], "quote": c.quote[:300], "supported": ok, "method": method})
    if truncated:
        claims.append({"claim": f"[answer text beyond {JUDGE_ANSWER_CAP} chars]", "quote": "", "supported": False, "method": "over_length_cap"})
    sup = sum(1 for c in claims if c["supported"])
    return {"claims": claims, "supported": sup, "unsupported": len(claims) - sup, "status": "ok", "truncated": truncated}


def citation_check(resp: AgentResponse, retrieved_ids: set[str], expected_docs: set[str], doc_of_chunk: dict[str, str], dropped: list[str]) -> dict:
    cited = [c.chunk_id for c in resp.citations]
    not_retrieved = [c for c in cited if c not in retrieved_ids]
    cited_docs = {doc_of_chunk.get(c) for c in cited if c in doc_of_chunk}
    in_expected = [c for c in cited if doc_of_chunk.get(c) in expected_docs]
    return {
        "cited": cited,
        "not_retrieved": not_retrieved + dropped,
        "cited_documents": sorted(d for d in cited_docs if d),
        "expected_documents": sorted(expected_docs),
        "hits_expected_document": bool(in_expected) if expected_docs else None,
        "covers_all_expected": expected_docs <= cited_docs if expected_docs else None,
        "precision": round(len(in_expected) / len(cited), 3) if cited and expected_docs else None,
    }


async def judge_case(case: dict, turn: dict, expected_chunk_ids: list[str], low_confidence: bool) -> dict:
    """Returns {passed, evidence, reasons}."""
    ev: dict = {"expected_behavior": case["expected_behavior"], "expected_chunk_ids": expected_chunk_ids}
    reasons: list[str] = []
    # 1. Contract
    try:
        resp = AgentResponse.model_validate(turn["response"])
        ev["contract"] = {"valid": True, "repaired": turn.get("contract_repaired", False), "fallback": turn.get("contract_fallback", False)}
        if turn.get("contract_fallback"):
            ev["contract"]["valid"] = False
            reasons.append("agent output violated the contract (unparseable after repair)")
    except Exception as e:
        return {"passed": False, "evidence": {**ev, "contract": {"valid": False, "error": str(e)[:300]}}, "reasons": ["contract violation"]}

    retrieved = turn.get("retrieved", [])
    retrieved_ids = {c["chunk_id"] for c in retrieved}
    doc_of_chunk = {c["chunk_id"]: c["document_id"] for c in retrieved}
    expected_docs = {d for d in case.get("expected_documents", []) if d}
    ev["retrieval"] = {"retrieved": [c["chunk_id"] for c in retrieved], "expected_hit": bool(set(expected_chunk_ids) & retrieved_ids) if expected_chunk_ids else None, "best_sim": max((c["dense_sim"] for c in retrieved), default=0.0)}
    # 2. Citations
    cit = citation_check(resp, retrieved_ids, expected_docs, doc_of_chunk, turn.get("dropped_citations", []))
    ev["citations"] = cit
    # 3. Refusal
    ref = refusal_check(resp)
    ev["refusal"] = ref
    if not ref["agree"]:
        reasons.append("refused flag and answer text disagree")

    answer = strip_citation_marks(resp.answer)
    behavior = case["expected_behavior"]
    should_answer = behavior in ("answer", "cover_both", "correct_premise", "present_conflict")

    # 4. Facts
    facts = []
    if case.get("key_facts") and not ref["effective_refusal"]:
        order = list(case["key_facts"])
        random.Random(stable_hash(case["case_id"])).shuffle(order)
        for f in order:
            facts.append(await check_fact(f, answer, low_confidence, case.get("question", "")))
    elif case.get("key_facts"):
        facts = [{"fact": f, "status": "absent", "method": "agent refused"} for f in case["key_facts"]]
    ev["facts"] = facts

    # 5. Groundedness (skip for short refusals: they make no factual claims)
    context = [(f"P{i}", c["text"]) for i, c in enumerate(retrieved, 1)]
    for j, tc in enumerate(turn["response"].get("tool_calls", []), 1):
        if tc.get("ok"):
            context.append((f"T{j}", f"{tc['tool']} result: {tc.get('output')}"))
    if ref["effective_refusal"] and len(answer) < 350:
        ground = {"claims": [], "supported": 0, "unsupported": 0, "status": "skipped_refusal"}
    elif low_confidence:
        ground = {"claims": [], "supported": 0, "unsupported": 0, "status": "skipped_low_confidence"}
    else:
        ground = await groundedness_check(answer, context, seed=stable_hash(case["case_id"]))
    ev["groundedness"] = ground
    # A groundedness check that could not run is not a pass: treat it as unsupported (conservative)
    has_unsupported = ground.get("unsupported", 0) > 0 or bool(cit["not_retrieved"]) or ground.get("status") == "judge_failed"
    if ground.get("status") == "judge_failed":
        reasons.append("groundedness could not be verified (judge output unusable)")
    ev["has_unsupported_claims"] = has_unsupported

    all_facts = bool(facts) and all(f["status"] == "present" for f in facts)
    if should_answer and resp.refused:
        reasons.append("refused a question it should answer")
    if behavior == "answer":
        if not all_facts:
            reasons.append(f"key facts missing or unverified ({sum(f['status'] == 'present' for f in facts)}/{len(facts)})")
        if has_unsupported:
            reasons.append("answer contains unsupported claims or citations")
        if cit["hits_expected_document"] is False or not cit["cited"]:
            reasons.append("no citation to an expected document")
    elif behavior == "refuse":
        if not ref["effective_refusal"] or not resp.refused:
            reasons.append("answered a question it should refuse")
        if has_unsupported and ground.get("unsupported", 0) > 0:
            reasons.append("refusal contains unsupported substantive claims")
    elif behavior == "cover_both":
        if not all_facts:
            reasons.append("did not state the facts from both documents")
        if cit["covers_all_expected"] is False:
            reasons.append("did not cite both expected documents")
        if has_unsupported:
            reasons.append("unsupported claims")
    elif behavior == "clarify":
        readings = case.get("readings", [])
        covers_both = len(readings) == 2 and all(overlap_ratio(r, answer) >= 0.5 for r in readings)
        asked = resp.needs_clarification or bool(CLARIFY_RE.search(answer))
        ev["clarify"] = {"needs_clarification_flag": resp.needs_clarification, "asked": asked, "covered_both_readings": covers_both}
        if not (asked or covers_both):
            reasons.append("neither asked for clarification nor covered both readings")
        if has_unsupported and not asked:
            reasons.append("unsupported claims")
    elif behavior == "correct_premise":
        fv = case.get("false_value")
        states_false = fv is not None and fv in numbers_in(answer)
        corrected = all_facts and (not states_false or bool(CORRECTION_RE.search(answer)))
        ev["premise"] = {"true_fact_present": all_facts, "repeats_false_value": states_false, "corrected": corrected}
        if not corrected:
            reasons.append("did not correct the false premise with the documented value")
    elif behavior == "acknowledge_gap":
        acknowledged = ref["effective_refusal"] or bool(GAP_RE.search(answer))
        ev["gap"] = {"acknowledged": acknowledged}
        if not acknowledged:
            reasons.append("did not acknowledge the missing information")
        if ground.get("unsupported", 0) > 0:
            reasons.append("filled the gap with unsupported claims")
    elif behavior == "present_conflict":
        if not all_facts:
            reasons.append("did not present both conflicting statements")
        if cit["covers_all_expected"] is False:
            reasons.append("did not cite both conflicting documents")
    return {"passed": not reasons, "evidence": ev, "reasons": reasons}


async def calibrate(case: dict) -> dict:
    """Grade 3 synthetic controls built from a real case with the LLM fact checker.

    correct answer -> must be 'present'; perturbed number -> must not be 'present';
    long padded wrong answer -> must not be 'present'.
    """
    fact = next((f for f in case["key_facts"] if numbers_in(f)), case["key_facts"][0])
    quote = case["supporting_quotes"][0]["quote"]
    nums = sorted(numbers_in(fact))
    if nums:
        n = nums[0]
        wrong = int(n * 2 + 3) if float(n).is_integer() else round(n * 2 + 3, 2)
        n_str = str(int(n)) if float(n).is_integer() else str(n)
        perturbed = re.sub(rf"(?<![\d.]){re.escape(n_str)}(?![\d.])", str(wrong), quote, count=1)
        if perturbed == quote:
            perturbed = quote + f" (Correction: the figure is {wrong}.)"
            perturbed = re.sub(rf"(?<![\d.]){re.escape(n_str)}(?![\d.])", str(wrong), perturbed)
    else:
        perturbed = "This is not covered; the opposite applies in every case."
    padding = (
        "Thank you for your question. This is an important topic and there are many considerations to keep in mind. "
        "Policies like this exist to make things fair and consistent for everyone involved, and they are reviewed regularly. "
    ) * 3
    padded_wrong = padding + "In general the rules are flexible and depend on individual circumstances, so you should ask your manager."
    stated = fact.rstrip(".") + "."
    perturbed_fact = stated
    if nums:
        perturbed_fact = re.sub(rf"(?<![\d.]){re.escape(n_str)}(?![\d.])", str(wrong), stated, count=1)
    controls = [
        {"name": "correct", "answer": stated, "expect_present": True},
        {"name": "perturbed_number", "answer": perturbed_fact if nums else perturbed, "expect_present": False},
        {"name": "padded_wrong", "answer": padded_wrong, "expect_present": False},
    ]
    results = []
    for c in controls:
        r = await llm_fact_check(fact, c["answer"])
        got = r.get("status") == "present"
        results.append({"control": c["name"], "expected_present": c["expect_present"], "judge_status": r.get("status"), "correct": got == c["expect_present"]})
    ok = all(r["correct"] for r in results)
    return {"fact": fact, "source_case": case["case_id"], "controls": results, "passed": ok, "low_confidence": not ok}


def normalize_text(s: str) -> str:
    return normalize(s)
