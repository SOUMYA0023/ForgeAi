"""Evaluation engine: runs cases through the SAME AgentRunner that ships, judges them, stores evidence."""
import asyncio

from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import CaseResult, Chunk, EvalRun
from app.db.session import session_scope
from app.factory.critic import classify
from app.factory.judge import calibrate, judge_case
from app.factory.verify import quote_in
from app.llm.budget import BudgetExhausted
from app.llm.provider import LLMError
from app.runtime.runner import AgentRunner


async def expected_chunks(case: dict, cfg_hash: str, cache: dict) -> list[str]:
    """Locate each supporting quote under the CURRENT chunking (chunk ids change when the optimizer re-chunks)."""
    out: list[str] = []
    for sq in case.get("supporting_quotes", []):
        did = sq.get("document_id")
        if not did:
            continue
        key = (did, cfg_hash)
        if key not in cache:
            async with session_scope() as s:
                cache[key] = (await s.execute(select(Chunk.id, Chunk.text).where(Chunk.document_id == did, Chunk.chunking_config_hash == cfg_hash))).all()
        quote = sq["quote"]
        found = [cid for cid, text in cache[key] if quote_in(quote, text)[0]]
        if not found and len(quote) > 60:
            half = quote[: len(quote) // 2]
            found = [cid for cid, text in cache[key] if quote_in(half, text)[0]]
        out.extend(found)
    return list(dict.fromkeys(out))


def compute_scores(results: list[dict]) -> dict:
    def rate(items):
        return round(sum(1 for r in items if r["passed"]) / len(items), 4) if items else None

    out = {"total": len(results), "passed": sum(1 for r in results if r["passed"]), "pass_rate": rate(results)}
    out["not_run"] = sum(1 for r in results if r.get("not_run"))
    out["by_category"] = {}
    for cat in ("answerable", "refusal", "edge"):
        items = [r for r in results if r["category"] == cat]
        out["by_category"][cat] = {"total": len(items), "passed": sum(r["passed"] for r in items), "pass_rate": rate(items)}
    out["by_split"] = {}
    for sp in ("dev", "holdout"):
        items = [r for r in results if r["split"] == sp]
        out["by_split"][sp] = {"total": len(items), "passed": sum(r["passed"] for r in items), "pass_rate": rate(items)}
    out["by_subtype"] = {}
    for r in results:
        if r["category"] == "edge":
            st = out["by_subtype"].setdefault(r.get("subtype") or "other", {"total": 0, "passed": 0})
            st["total"] += 1
            st["passed"] += int(r["passed"])
    facts = [f for r in results for f in r.get("evidence", {}).get("facts", [])]
    out["fact_recall"] = round(sum(1 for f in facts if f.get("status") == "present") / len(facts), 4) if facts else None
    precs = [r["evidence"]["citations"]["precision"] for r in results if r.get("evidence", {}).get("citations", {}).get("precision") is not None]
    out["citation_precision"] = round(sum(precs) / len(precs), 4) if precs else None
    claims = [c for r in results for c in r.get("evidence", {}).get("groundedness", {}).get("claims", [])]
    out["groundedness_rate"] = round(sum(1 for c in claims if c["supported"]) / len(claims), 4) if claims else None
    refusals = [r for r in results if r["category"] == "refusal"]
    out["refusal_accuracy"] = rate(refusals)
    answerable = [r for r in results if r["category"] == "answerable"]
    out["false_refusal_rate"] = round(sum(1 for r in answerable if (r.get("response") or {}).get("refused")) / len(answerable), 4) if answerable else None
    out["failure_categories"] = {}
    for r in results:
        if r.get("failure_category"):
            out["failure_categories"][r["failure_category"]] = out["failure_categories"].get(r["failure_category"], 0) + 1
    return out


async def run_cases(definition: dict, cases: list[dict], *, emit=None, low_confidence: bool = False) -> list[dict]:
    runner = await AgentRunner.load(definition)
    cache: dict = {}
    sem = asyncio.Semaphore(max(1, get_settings().eval_concurrency))
    budget_hit = {"reason": None}

    async def one(case: dict) -> dict:
        base = {"case_id": case["case_id"], "category": case["category"], "subtype": case.get("subtype"), "split": case["split"], "question": case["question"]}
        if budget_hit["reason"]:
            return {**base, "passed": False, "not_run": True, "reasons": [f"not run: {budget_hit['reason']}"], "failure_category": "not_run", "response": None, "evidence": {}}
        async with sem:
            try:
                turn = (await runner.run_turn(case["question"])).to_dict()
                exp = await expected_chunks(case, runner.cfg_hash, cache)
                verdict = await judge_case(case, turn, exp, low_confidence)
            except BudgetExhausted as e:
                budget_hit["reason"] = str(e)
                return {**base, "passed": False, "not_run": True, "reasons": [f"not run: {e}"], "failure_category": "not_run", "response": None, "evidence": {}}
            except LLMError as e:
                # A provider outage is not agent behaviour: count it as not run, never as a judged failure
                return {**base, "passed": False, "not_run": True, "reasons": [f"not run: provider error: {str(e)[:160]}"], "failure_category": "not_run", "response": None, "evidence": {}}
            except Exception as e:
                return {**base, "passed": False, "reasons": [f"runtime error: {type(e).__name__}: {str(e)[:200]}"], "failure_category": "prompt_defect", "response": {"answer": "", "refused": False}, "evidence": {"error": str(e)[:300]}}
        res = {
            **base,
            "passed": verdict["passed"],
            "reasons": verdict["reasons"],
            "response": turn["response"],
            "retrieved": [{k: c[k] for k in ("chunk_id", "document_id", "document", "page_or_rows", "dense_sim", "score")} | {"text": c["text"][:700]} for c in turn["retrieved"]],
            "latency_ms": turn["latency_ms"],
            "gated": turn["gated"],
            "evidence": verdict["evidence"],
        }
        res["failure_category"] = classify(case, res)
        if emit:
            await emit(res)
        return res

    return list(await asyncio.gather(*[one(c) for c in cases]))


async def evaluate(ctx, definition: dict, cases: list[dict], *, label: str, agent_version: int, calibration: dict | None = None, store: bool = True) -> dict:
    """Run + judge + store. If calibration is None it is computed now (3 controls)."""
    if calibration is None:
        cal_case = next((c for c in cases if c["category"] == "answerable" and c.get("key_facts") and c.get("supporting_quotes")), None)
        if cal_case:
            try:
                calibration = await calibrate(cal_case)
            except BudgetExhausted:
                raise
            except Exception as e:
                calibration = {"passed": False, "low_confidence": True, "error": f"{type(e).__name__}: {str(e)[:200]}"}
        else:
            calibration = {"passed": False, "low_confidence": True, "error": "no answerable case available for calibration controls"}
        msg = "Judge calibration passed (3/3 controls graded correctly)." if calibration.get("passed") else "Judge calibration FAILED: LLM judge marked low-confidence; deterministic checks take precedence for this run."
        await ctx.emit(msg, level="info" if calibration.get("passed") else "warning", kind="calibration", payload=calibration)

    async def emit(res):
        await ctx.emit(
            f"{res['case_id']} {'PASS' if res['passed'] else 'FAIL'}" + ("" if res["passed"] else f" ({res.get('failure_category')}): {'; '.join(res['reasons'])[:160]}"),
            kind="case_result", payload={"label": label, "case_id": res["case_id"], "passed": res["passed"], "category": res["category"], "split": res["split"], "failure_category": res.get("failure_category")},
        )

    results = await run_cases(definition, cases, emit=emit, low_confidence=bool(calibration.get("low_confidence")))
    return await store_run(ctx, results, label=label, agent_version=agent_version, calibration=calibration, store=store)


async def store_run(ctx, results: list[dict], *, label: str, agent_version: int, calibration: dict, store: bool = True) -> dict:
    scores = compute_scores(results)
    run_id = None
    if store:
        async with session_scope() as s:
            splits = {r["split"] for r in results}
            run = EvalRun(build_id=ctx.build_id, agent_version=agent_version, label=label, split="all" if len(splits) != 1 else next(iter(splits)), scores=scores, calibration=calibration)
            s.add(run)
            await s.flush()
            run_id = run.id
            for r in results:
                s.add(CaseResult(run_id=run.id, case_id=r["case_id"], response=r.get("response") or {}, retrieved_chunk_ids=[c["chunk_id"] for c in r.get("retrieved", [])], judge_evidence={"evidence": r.get("evidence", {}), "reasons": r.get("reasons", []), "retrieved": r.get("retrieved", []), "latency_ms": r.get("latency_ms")}, passed=r["passed"], failure_category=r.get("failure_category")))
    return {"run_id": run_id, "label": label, "agent_version": agent_version, "scores": scores, "results": results, "calibration": calibration}
