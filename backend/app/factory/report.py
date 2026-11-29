"""R7 Honest report: template + stored data. Every number is injected by code from recorded results."""
from sqlalchemy import case, func, select

from app.db.models import LLMCall
from app.db.session import session_scope
from app.factory.context import BuildContext


def pct(x) -> str:
    return "n/a" if x is None else f"{x * 100:.1f}%"


def readiness(scores: dict, unsupported_answered: int, eval_total: int, shortfalls: list | None = None) -> tuple[str, str]:
    overall = scores.get("pass_rate") or 0
    hold = (scores.get("by_split", {}).get("holdout", {}) or {}).get("pass_rate") or 0
    refusal = scores.get("refusal_accuracy")
    refusal = 0 if refusal is None else refusal
    rule = (
        "ready: overall >= 85%, holdout >= 80%, refusal accuracy >= 80%, no must-refuse question answered, >= 20 cases, eval composition met. "
        "ready_with_limitations: overall >= 60% and holdout >= 50%. Otherwise not_ready."
    )
    if overall >= 0.85 and hold >= 0.8 and refusal >= 0.8 and unsupported_answered == 0 and eval_total >= 20 and not shortfalls:
        return "ready", rule
    if overall >= 0.6 and hold >= 0.5:
        return "ready_with_limitations", rule
    return "not_ready", rule


async def llm_usage(build_id: str) -> dict:
    async with session_scope() as s:
        rows = (await s.execute(
            select(LLMCall.stage, LLMCall.role, LLMCall.model, func.count(), func.sum(LLMCall.tokens_in), func.sum(LLMCall.tokens_out), func.sum(case((LLMCall.repaired, 1), else_=0)), func.sum(LLMCall.latency_ms), func.sum(case((LLMCall.ok, 0), else_=1)))
            .where(LLMCall.build_id == build_id).group_by(LLMCall.stage, LLMCall.role, LLMCall.model)
        )).all()
    by_stage = [
        {"stage": r[0], "role": r[1], "model": r[2], "calls": int(r[3]), "tokens_in": int(r[4] or 0), "tokens_out": int(r[5] or 0), "repaired": int(r[6] or 0), "latency_ms": int(r[7] or 0), "failed": int(r[8] or 0)}
        for r in rows
    ]
    return {
        "by_stage": by_stage,
        "total_calls": sum(x["calls"] for x in by_stage),
        "total_tokens_in": sum(x["tokens_in"] for x in by_stage),
        "total_tokens_out": sum(x["tokens_out"] for x in by_stage),
        "repaired_calls": sum(x["repaired"] for x in by_stage),
        "failed_calls": sum(x["failed"] for x in by_stage),
    }


def _case_table(results: list[dict], cases_by_id: dict, passed: bool) -> list[str]:
    rows = [r for r in results if r["passed"] == passed]
    if not rows:
        return ["(none)"]
    lines = ["| Case | Split | Category | Question | " + ("Notes |" if passed else "Failure | Why |"), "|---|---|---|---|" + ("---|" if passed else "---|---|")]
    for r in sorted(rows, key=lambda x: x["case_id"]):
        q = cases_by_id[r["case_id"]]["question"].replace("|", "/")[:90]
        cat = f"{r['category']}/{r.get('subtype') or ''}".rstrip("/")
        if passed:
            lines.append(f"| {r['case_id']} | {r['split']} | {cat} | {q} | |")
        else:
            lines.append(f"| {r['case_id']} | {r['split']} | {cat} | {q} | {r.get('failure_category') or ''} | {'; '.join(r.get('reasons', [])).replace('|', '/')[:140]} |")
    return lines


def scores_block(s: dict) -> list[str]:
    bc, bs = s["by_category"], s["by_split"]
    return [
        "| Metric | Value |", "|---|---|",
        f"| Overall pass rate | {s['passed']}/{s['total']} ({pct(s['pass_rate'])}) |",
        f"| Dev | {bs['dev']['passed']}/{bs['dev']['total']} ({pct(bs['dev']['pass_rate'])}) |",
        f"| Holdout | {bs['holdout']['passed']}/{bs['holdout']['total']} ({pct(bs['holdout']['pass_rate'])}) |",
        f"| Answerable | {bc['answerable']['passed']}/{bc['answerable']['total']} ({pct(bc['answerable']['pass_rate'])}) |",
        f"| Refusal | {bc['refusal']['passed']}/{bc['refusal']['total']} ({pct(bc['refusal']['pass_rate'])}) |",
        f"| Edge | {bc['edge']['passed']}/{bc['edge']['total']} ({pct(bc['edge']['pass_rate'])}) |",
        f"| Fact recall | {pct(s['fact_recall'])} |",
        f"| Citation precision | {pct(s['citation_precision'])} |",
        f"| Groundedness (claims with verified quotes) | {pct(s['groundedness_rate'])} |",
        f"| Refusal accuracy | {pct(s['refusal_accuracy'])} |",
        f"| False refusal rate (answerable refused) | {pct(s['false_refusal_rate'])} |",
        f"| Cases not run (budget) | {s.get('not_run', 0)} |",
    ]


async def run(ctx: BuildContext) -> dict:
    req = await ctx.load("requirements")
    intake = await ctx.load("intake")
    ground = await ctx.load("groundability_report")
    tool_cfg = await ctx.load("tool_config")
    eval_set = await ctx.load("eval_set")
    initial = await ctx.load("initial_evaluation")
    opt = await ctx.load("optimize", required=False) or {"iterations": [], "stop_reason": "optimisation did not run", "best_version": initial["agent_version"]}
    final = await ctx.load("final_evaluation")
    definition = await ctx.load("final_agent_definition")
    smoke = await ctx.load("runtime_smoke", required=False)
    build = await ctx.build_row()
    cases_by_id = {c["case_id"]: c for c in eval_set["cases"]}
    usage = await llm_usage(ctx.build_id)
    fs, is_ = final["scores"], initial["scores"]
    refuse_topics_answered = [r for r in final["results"] if r["category"] == "refusal" and r.get("subtype") == "must_refuse" and not r["passed"]]
    verdict, rule = readiness(fs, len(refuse_topics_answered), fs["total"], eval_set["shortfalls"])
    cal = initial.get("calibration", {})
    cal_detail = cal.get("error") or ", ".join(c["control"] + "=" + ("ok" if c["correct"] else "wrong") for c in cal.get("controls", []))

    L: list[str] = [f"# Final report: {definition['agent']['name']} ({ctx.serial})", ""]
    L += [f"**Readiness:** `{verdict}`  ", f"**Rule:** {rule}", ""]
    if fs["pass_rate"] == 1.0:
        L += [f"> Note: 100% on {fs['total']} generated cases. The eval set is small and generated by the same factory from the same documents; treat this as a smoke-level signal, not proof of correctness.", ""]
    L += ["## Brief", "", "> " + ctx.brief.replace("\n", "\n> "), ""]
    L += ["## Requirements summary", "", f"- **Purpose:** {req['purpose']}", f"- **Audience:** {req['audience']}", f"- **Tone:** {req['tone']}",
          f"- **Must answer ({len(req['must_answer'])}):** " + "; ".join(m["topic"] for m in req["must_answer"]),
          f"- **Must refuse ({len(req['must_refuse'])}):** " + ("; ".join(f"{r['topic']} ({r.get('reason', '')})" for r in req["must_refuse"]) or "none"), ""]
    L += ["## Assumptions taken", ""] + ([f"- {a}" for a in intake.get("assumptions", [])] or ["- None (all intake questions answered or none needed)."]) + [""]
    L += ["## Groundability findings", ""]
    L += [f"- Topics checked: {len(ground['topics'])}; supported {sum(t['verdict'] == 'supported' for t in ground['topics'])}, partial {sum(t['verdict'] == 'partial' for t in ground['topics'])}, unsupported {sum(t['verdict'] == 'unsupported' for t in ground['topics'])}, unverified (judge failed) {sum(t['verdict'] == 'unverified' for t in ground['topics'])}."]
    L += [f"- **Unsupported (moved to refusal):** " + ("; ".join(u["topic"] for u in ground["unsupported"]) or "none")]
    vc = [c for c in ground["contradictions"] if c["verified"]]
    L += [f"- **Contradictions (quotes verified):** {len(vc)}"] + [f"  - {c['topic']}: {c['document_a']} \"{c['quote_a']}\" vs {c['document_b']} \"{c['quote_b']}\"" for c in vc]
    L += [f"- **Prompt-injection risks:** {len(ground['injection_flags'])} chunk(s) flagged", ""] + [f"- Change: {c}" for c in ground["changes"]] + [""]
    r = definition["retrieval"]
    ch = definition["knowledge"]["chunking"]
    L += ["## Final agent definition", "", f"- Version: v{definition['agent']['version']}", f"- Documents: {len(definition['knowledge']['document_ids'])}",
          f"- Retrieval: {r['mode']}, top_k={r['top_k']}, rrf_k={r['rrf_k']}, min_relevance={r['min_relevance']}, query_rewrite={r['query_rewrite']}, lexical_weight={r.get('lexical_weight', 1.0)}",
          f"- Chunking: {ch['strategy']}, size={ch['size']} tokens, overlap={ch['overlap']}, csv_rows_per_chunk={ch['csv_rows_per_chunk']}",
          f"- Model: {definition['model']['model']} (temperature {definition['model']['temperature']})", ""]
    L += ["## Tools", ""]
    L += [f"- **{t['name']}** for `{t['requirement_ref']}` ({t.get('requirement', '')}): {t['justification']}" for t in tool_cfg["selected"]] or ["- No tools attached."]
    L += ["", "Rejected:"] + [f"- {t['name']}: {t['reason']}" for t in tool_cfg["rejected"]] + [""]
    comp = eval_set["composition"]
    L += ["## Evaluation methodology", "",
          f"- {comp['total']} generated cases: {comp['answerable']} answerable, {comp['refusal']} refusal, {comp['edge']} edge ({', '.join(f'{k} {v}' for k, v in comp['edge_subtypes'].items()) or 'none'}). Split: {comp['dev']} dev / {comp['holdout']} holdout (stratified). The optimizer only sees dev failures.",
          f"- Generation shortfalls: {', '.join(eval_set['shortfalls']) or 'none'}. Candidates dropped by quality gates: {sum(1 for g in eval_set['quality_gates'] if g.get('dropped'))}.",
          "- Every answerable case's supporting quote was found verbatim (or near-verbatim, ≥0.9 similarity) in its source chunk by code; each key fact was matched to the quote. Refusal cases were confirmed unanswerable by retrieval plus a quote-backed check.",
          "- Judge layers per case: contract (code) → citations must point to retrieved chunks (code) → refusal flag vs text agreement (code) → each key fact checked deterministically (numbers, codes, keywords), LLM only when inconclusive and only with a quote that code verifies in the answer → groundedness: every claim needs a quote verified in the retrieved context.",
          f"- Judge model: `{build.model_config_snapshot.get('judge_model')}` (different family from agent model `{build.model_config_snapshot.get('agent_model')}`) to reduce self-preference.",
          "- Verbosity defence: facts judged one at a time against short spans; answers over 1500 chars are truncated for the judge and the overflow counts as an unsupported claim.",
          "- Position defence: fact order and context passage order are shuffled with a fixed seed per case.",
          f"- Calibration (3 synthetic controls from case {cal.get('source_case', 'n/a')}): " + ("passed" if cal.get("passed") else f"FAILED, so the LLM judge was treated as low-confidence and inconclusive facts counted as unverified ({cal_detail})"),
          ""]
    L += ["## Initial score", ""] + scores_block(is_) + [""]
    L += ["## Optimisation", "", f"Stop reason: {opt['stop_reason']}", ""]
    if opt["iterations"]:
        L += ["| Iter | Version | Patches | Dev before → after | Holdout before → after | Decision |", "|---|---|---|---|---|---|"]
        for it in opt["iterations"]:
            b, a = it.get("score_before"), it.get("score_after")
            pats = ", ".join(f"{p['operator']} ({p['category']})" for p in it.get("applied_patches", [])) or "none"
            db = f"{b['dev']['passed']}/{b['dev']['total']}" if b else "-"
            da = f"{a['dev']['passed']}/{a['dev']['total']}" if a else "not re-run"
            hb = f"{b['holdout']['passed']}/{b['holdout']['total']}" if b else "-"
            ha = f"{a['holdout']['passed']}/{a['holdout']['total']}" if a else "not re-run"
            L.append(f"| {it['number']} | v{it.get('version', '-')} | {pats} | {db} → {da} | {hb} → {ha} | {it['decision']} |")
        L.append("")
        for it in opt["iterations"]:
            for d in it.get("diagnosis", []):
                L.append(f"- Iteration {it['number']} diagnosis ({d['category']}): {d['root_cause']}")
        L.append("")
    else:
        L += ["No optimisation iterations ran.", ""]
    L += ["## Failure classification (final)", "", "| Category | Count |", "|---|---|"] + [f"| {k} | {v} |" for k, v in sorted(fs["failure_categories"].items())] + [""]
    L += ["## Final score", "", f"Final evaluation source: {final.get('source_note', '')}", ""] + scores_block(fs) + [""]
    if fs.get("by_subtype"):
        L += ["Edge subtypes: " + ", ".join(f"{k} {v['passed']}/{v['total']}" for k, v in fs["by_subtype"].items()), ""]
    L += ["## What still fails and why", ""] + _case_table(final["results"], cases_by_id, passed=False) + [""]
    L += ["## Passed cases", ""] + _case_table(final["results"], cases_by_id, passed=True) + [""]
    L += ["## Unsupported capabilities", ""] + ([f"- {u['topic']}: {u['reason']}" for u in ground["unsupported"]] or ["- None identified."]) + [""]
    lim = [
        "Eval cases are generated by the factory from the same documents; they test grounding and behaviour, not every real user phrasing.",
        "Small open models are used for every stage; groundedness and fact checks lean on deterministic quote verification, which can mark correct paraphrases as unverified.",
        "OCR is out of scope: scanned/image-only PDFs are rejected.",
    ]
    if cal and not cal.get("passed"):
        lim.append("Judge calibration failed for this build, so LLM-judged facts were not trusted (stricter, may under-count passes).")
    if eval_set["shortfalls"]:
        lim.append("Eval composition shortfall: " + ", ".join(eval_set["shortfalls"]) + ".")
    if smoke and not smoke.get("passed"):
        lim.append("Runtime smoke test did not fully pass: see below.")
    L += ["## Known limitations", ""] + [f"- {x}" for x in lim] + [""]
    b = build.meta.get("budget_final") or ctx.budget.snapshot()
    L += ["## Budget used", "", f"- LLM calls: {usage['total_calls']} (budget {b['max_calls']}); repaired outputs: {usage['repaired_calls']}; failed calls: {usage['failed_calls']}",
          f"- Tokens: {usage['total_tokens_in']} in / {usage['total_tokens_out']} out (budget {b['max_tokens']})", f"- Wall clock at report time: {b['minutes']} min (budget {b['max_minutes']})",
          f"- Budget ended the run: {'yes: ' + b['exhausted_reason'] if b.get('exhausted_reason') else 'no'}", ""]
    recs = []
    fc = fs["failure_categories"]
    if fc.get("retrieval_miss"):
        recs.append(f"{fc['retrieval_miss']} retrieval miss(es): consider more descriptive section headings in the documents or a reranker.")
    if fc.get("hallucination"):
        recs.append(f"{fc['hallucination']} hallucination(s): a larger answer model or a stricter relevance gate would help.")
    if fc.get("wrong_refusal"):
        recs.append(f"{fc['wrong_refusal']} wrong refusal(s): review the refusal rules for over-breadth.")
    if fc.get("prompt_defect"):
        recs.append(f"{fc['prompt_defect']} prompt defect(s): review the failing edge behaviours (clarify / premise / gap) in the table above.")
    if ground["unsupported"]:
        recs.append("Add documents covering the excluded topics if they should be answerable.")
    L += ["## Recommendations", ""] + ([f"- {x}" for x in recs] or ["- None beyond monitoring real usage."]) + [""]
    if smoke:
        L += ["## Runtime smoke test", "", f"Loaded the final definition in the generic runner and asked {len(smoke['turns'])} eval questions: {'passed' if smoke['passed'] else 'issues found'}."]
        L += [f"- {t['case_id']}: valid contract={t['contract_valid']}, citations={t['citations']}, refused={t['refused']}, {t['latency_ms']} ms" for t in smoke["turns"]] + [""]

    scorecard = {
        "build": ctx.serial, "agent": definition["agent"]["name"], "agent_version": definition["agent"]["version"], "readiness": verdict, "readiness_rule": rule,
        "initial": is_, "final": fs, "iterations": [{"number": it["number"], "accepted": it["accepted"], "decision": it["decision"], "score_after": it.get("score_after")} for it in opt["iterations"]],
        "stop_reason": opt["stop_reason"], "calibration": cal, "eval_composition": comp, "shortfalls": eval_set["shortfalls"], "llm_usage": usage,
        "unsupported_topics": [u["topic"] for u in ground["unsupported"]], "contradictions_verified": len(vc), "tools": [t["name"] for t in tool_cfg["selected"]],
    }
    await ctx.save("scorecard", scorecard)
    await ctx.save("llm_usage", usage)
    await ctx.emit(f"Report written. Readiness: {verdict}. Final {fs['passed']}/{fs['total']} ({pct(fs['pass_rate'])}).", kind="report", payload={"readiness": verdict, "pass_rate": fs["pass_rate"]})
    return {"markdown": "\n".join(L) + "\n", "readiness": verdict, "pass_rate": fs["pass_rate"]}
