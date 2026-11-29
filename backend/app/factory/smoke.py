"""runtime_smoke: load the final definition in the generic runner and answer two eval questions."""
from app.factory.context import BuildContext
from app.llm.budget import BudgetExhausted
from app.runtime.definition import AgentResponse
from app.runtime.runner import AgentRunner


async def run(ctx: BuildContext) -> dict:
    definition = await ctx.load("final_agent_definition")
    eval_set = await ctx.load("eval_set")
    picks = [c for c in eval_set["cases"] if c["category"] == "answerable"][:1] + [c for c in eval_set["cases"] if c["category"] == "refusal"][:1]
    turns, ok = [], True
    try:
        runner = await AgentRunner.load(definition)
    except Exception as e:
        await ctx.emit(f"Runtime smoke: the generic runner could not load the final definition: {e}", level="error")
        return {"passed": False, "error": str(e)[:300], "turns": []}
    for c in picks:
        try:
            t = await runner.run_turn(c["question"])
        except BudgetExhausted as e:
            turns.append({"case_id": c["case_id"], "error": f"budget: {e}", "contract_valid": False, "citations": 0, "refused": None, "latency_ms": 0})
            ok = False
            continue
        valid = True
        try:
            AgentResponse.model_validate(t.response.model_dump())
        except Exception:
            valid = False
        retrieved = {x.chunk_id for x in t.retrieved}
        cites_ok = all(ci.chunk_id in retrieved for ci in t.response.citations)
        ok = ok and valid and cites_ok and not t.contract_fallback
        turns.append({"case_id": c["case_id"], "question": c["question"], "answer": t.response.answer[:400], "contract_valid": valid and not t.contract_fallback, "citations": len(t.response.citations), "citations_point_to_retrieved": cites_ok, "refused": t.response.refused, "tool_calls": len(t.response.tool_calls), "latency_ms": t.latency_ms})
    await ctx.emit(f"Runtime smoke test {'passed' if ok else 'found issues'}: {len(turns)} turn(s) through the generic runner.", kind="smoke")
    return {"passed": ok, "turns": turns}
