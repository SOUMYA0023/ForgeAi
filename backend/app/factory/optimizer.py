"""R6 Optimizer: targeted, recorded patches; accept only on measured dev gain without holdout regression."""
import copy
import difflib

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import Agent, AgentVersion, Iteration
from app.db.session import session_scope
from app.factory.context import BuildContext
from app.factory.critic import OPERATORS, diagnose
from app.factory.evaluate import compute_scores, run_cases, store_run
from app.factory.generator import enforce_sections
from app.factory.validate import check_definition
from app.ingestion.embedder import cosine, embed
from app.llm.budget import BudgetExhausted
from app.llm.prompts import truncate
from app.llm.structured import generate_structured

MAX_PATCHES = 3
HOLDOUT_TOLERANCE = 1


class SectionRewrite(BaseModel):
    text: str = Field(..., min_length=30, max_length=3000)
    rationale: str = ""


def get_path(d: dict, path: str):
    cur = d
    for p in path.strip("/").split("/"):
        cur = cur[p]
    return cur


def set_path(d: dict, path: str, value) -> None:
    parts = path.strip("/").split("/")
    cur = d
    for p in parts[:-1]:
        cur = cur[p]
    cur[parts[-1]] = value


def text_diff(a: str, b: str) -> list[str]:
    return list(difflib.unified_diff(a.splitlines(), b.splitlines(), lineterm="", n=1))[2:]


def _replace(definition: dict, path: str, value) -> dict:
    old = get_path(definition, path)
    set_path(definition, path, value)
    rec = {"op": "replace", "path": path, "from": old, "value": value}
    if isinstance(old, str) and isinstance(value, str):
        rec["diff"] = text_diff(old, value)
    return rec


def _append_text(definition: dict, path: str, addition: str) -> dict | None:
    old = get_path(definition, path)
    if addition.strip() in old:
        return None
    return _replace(definition, path, old.rstrip() + "\n" + addition.strip())


async def apply_operator(op: str, definition: dict, failures: list[dict], all_results: dict, cases_by_id: dict, req: dict, section: str | None) -> tuple[list[dict], str] | None:
    """Mutates definition. Returns (json_patch_records, reason) or None if not applicable."""
    r = definition["retrieval"]
    ch = definition["knowledge"]["chunking"]
    secs = "/system_prompt/sections/"
    if op == "raise_top_k":
        if r["top_k"] >= 12:
            return None
        return [_replace(definition, "/retrieval/top_k", min(12, r["top_k"] + 3))], "expected passages were not in the retrieved set; widen retrieval"
    if op == "smaller_chunks":
        if ch["size"] <= 250:
            return None
        new_size = max(250, int(ch["size"] * 0.6))
        return [
            _replace(definition, "/knowledge/chunking/size", new_size),
            _replace(definition, "/knowledge/chunking/overlap", min(max(ch["overlap"], 40), new_size // 4)),
        ], "large chunks dilute the embedding of the needed passage; re-chunk smaller (re-indexes this agent's chunks only)"
    if op == "toggle_query_rewrite":
        if r["query_rewrite"]:
            return None
        return [_replace(definition, "/retrieval/query_rewrite", True)], "questions use different words than the documents; add multi-query rewriting"
    if op == "shift_lexical":
        if r.get("lexical_weight", 1.0) >= 3.0:
            return None
        return [_replace(definition, "/retrieval/lexical_weight", min(3.0, r.get("lexical_weight", 1.0) + 0.75))], "misses involve exact terms/codes; weight full-text search higher in fusion"
    if op == "title_prefix":
        return None  # chunks are always embedded with "Document: <title> | Section: <heading>" prefixes
    if op == "strengthen_grounding":
        p1 = _append_text(definition, secs + "grounding_rules", "Before answering, check that every statement is written in a source. If it is not, omit it. Never fill gaps with general knowledge.")
        p2 = _append_text(definition, secs + "citation_rules", "Each factual sentence must be supported by at least one cited source id.")
        patches = [p for p in (p1, p2) if p]
        return (patches, "answers contained claims not found in the retrieved sources") if patches else None
    if op == "citation_per_claim":
        p = _append_text(definition, secs + "citation_rules", "Cite after every claim. If you cannot cite a claim, remove it.")
        return ([p], "unsupported or uncited claims") if p else None
    if op == "raise_min_relevance":
        passing = [res["evidence"]["retrieval"]["best_sim"] for res in all_results.values() if res["passed"] and res["category"] == "answerable" and res.get("evidence", {}).get("retrieval")]
        bad = [f["evidence"]["retrieval"]["best_sim"] for f in failures if f.get("evidence", {}).get("retrieval")]
        if not passing or not bad:
            return None
        threshold = round(min(passing) - 0.02, 3)
        if threshold <= r["min_relevance"] or not any(b < threshold for b in bad):
            return None
        return [_replace(definition, "/retrieval/min_relevance", min(0.9, threshold))], f"hallucinated answers had weaker context than any passing answer; refuse below similarity {threshold}"
    if op == "lower_min_relevance":
        gated = [f["evidence"]["retrieval"]["best_sim"] for f in failures if f.get("gated") and f.get("evidence", {}).get("retrieval")]
        if r["min_relevance"] <= 0 or not gated:
            return None
        return [_replace(definition, "/retrieval/min_relevance", max(0.0, round(min(gated) - 0.02, 3)))], "relevance gate blocked answerable questions"
    if op == "add_scope_examples":
        qs = [cases_by_id[f["case_id"]]["question"] for f in failures][:4]
        topics = req["must_answer"]
        lines = []
        if topics and qs:
            tv = await embed([t["topic"] for t in topics])
            qv = await embed(qs)
            for q, v in zip(qs, qv):
                best = max(range(len(topics)), key=lambda i: cosine(v, tv[i]))
                lines.append(f"- {topics[best]['topic']} (e.g. \"{q}\")")
        if not lines:
            return None
        p = _append_text(definition, secs + "scope_rules", "You DO answer these when the sources cover them:\n" + "\n".join(lines))
        return ([p], "the agent refused in-scope questions whose answers were retrieved") if p else None
    if op == "loosen_refusal":
        p = _append_text(definition, secs + "refusal_rules", "Do not refuse when the sources contain relevant information, even if partial: answer what they state and note what is missing.")
        return ([p], "over-refusal on answerable questions") if p else None
    if op == "rewrite_section":
        name = section or "format_rules"
        current = get_path(definition, secs + name)
        evidence = "\n".join(
            f"- Q: {cases_by_id[f['case_id']]['question'][:160]} | expected: {cases_by_id[f['case_id']]['expected_behavior']} | got: {(f.get('response') or {}).get('answer', '')[:200]!r} | why it failed: {'; '.join(f.get('reasons', []))[:160]}"
            for f in failures[:6]
        )
        rw, meta = await generate_structured(
            "optimizer/rewrite_section", SectionRewrite, temperature=0.2, max_tokens=900, section=name, current=current, evidence=evidence,
            must_refuse="; ".join(definition["scope"]["must_refuse"]) or "none",
        )
        new_text = rw.text.strip()
        sections = copy.deepcopy(definition["system_prompt"]["sections"])
        sections[name] = new_text
        sections, _ = enforce_sections(sections, req)  # keeps must-refuse topics, conflict rules, fixed sections
        if sections[name].strip() == current.strip():
            return None
        return [_replace(definition, secs + name, sections[name])], f"rewrote '{name}' using {len(failures)} failing case(s) as evidence: {rw.rationale[:200]}"
    return None


def dev_holdout(results: dict) -> tuple[int, int]:
    dev = sum(1 for r in results.values() if r["split"] == "dev" and r["passed"])
    hold = sum(1 for r in results.values() if r["split"] == "holdout" and r["passed"])
    return dev, hold


def score_line(results: dict) -> dict:
    s = compute_scores(list(results.values()))
    return {"dev": s["by_split"]["dev"], "holdout": s["by_split"]["holdout"], "overall": {"total": s["total"], "passed": s["passed"], "pass_rate": s["pass_rate"]}}


async def save_version(ctx: BuildContext, agent_id: str, definition: dict, parent: int, change_log: list) -> int:
    async with session_scope() as s:
        latest = await s.scalar(select(AgentVersion.version).where(AgentVersion.agent_id == agent_id).order_by(AgentVersion.version.desc()).limit(1))
        version = (latest or 0) + 1
        definition["agent"]["version"] = version
        s.add(AgentVersion(agent_id=agent_id, version=version, definition=definition, parent_version=parent, change_log=change_log))
    return version


async def run(ctx: BuildContext) -> dict:
    validated = await ctx.load("agent_definition")
    eval_set = await ctx.load("eval_set")
    initial = await ctx.load("initial_evaluation")
    req = await ctx.load("requirements")
    cases = eval_set["cases"]
    cases_by_id = {c["case_id"]: c for c in cases}
    agent_id = validated["agent"]["id"]
    low_conf = bool(initial.get("calibration", {}).get("low_confidence"))

    best_def = copy.deepcopy(validated)
    best_version = best_def["agent"]["version"]
    best_results = {r["case_id"]: r for r in initial["results"]}
    best_run_label = "initial"
    iterations: list[dict] = []
    tried: list[str] = []
    stop_reason = None
    max_iter = get_settings().max_optimize_iterations

    for n in range(1, max_iter + 1):
        dev_fail = [r for r in best_results.values() if r["split"] == "dev" and not r["passed"] and not r.get("not_run")]
        if not dev_fail:
            stop_reason = "no dev failures remain"
            break
        if ctx.budget.remaining_fraction() < 0.12:
            stop_reason = f"budget nearly exhausted before iteration {n} ({ctx.budget.snapshot()})"
            break
        before = score_line(best_results)
        dev_before, hold_before = dev_holdout(best_results)
        await ctx.emit(f"Iteration {n}: {len(dev_fail)} dev failure(s) to diagnose (holdout failures are never shown to the optimizer).", kind="iteration", payload={"iteration": n, "phase": "diagnose"})
        groups: dict[str, list[dict]] = {}
        for f in dev_fail:
            groups.setdefault(f["failure_category"], []).append(f)
        ordered = sorted((g for g in groups if g in OPERATORS), key=lambda g: -len(groups[g]))
        candidate = copy.deepcopy(best_def)
        patches, diagnoses = [], []
        try:
            for cat in ordered:
                if len(patches) >= MAX_PATCHES:
                    break
                d = await diagnose(cat, groups[cat], cases_by_id, tried)
                diagnoses.append(d)
                ops = d["operators"] + [o for o in OPERATORS[cat] if o not in d["operators"] and o not in tried]
                for op in ops:
                    res = await apply_operator(op, candidate, groups[cat], best_results, cases_by_id, req, d.get("section"))
                    if res:
                        recs, reason = res
                        patches.append({"operator": op, "category": cat, "targets": [f["case_id"] for f in groups[cat]], "reason": reason, "json_patch": recs})
                        tried.append(op)
                        break
        except BudgetExhausted as e:
            stop_reason = f"budget exhausted during diagnosis: {e}"
            break
        if not patches:
            stop_reason = "no applicable operator left for the remaining failures"
            iterations.append({"number": n, "score_before": before, "diagnosis": diagnoses, "proposed_patches": [], "applied_patches": [], "accepted": False, "decision": stop_reason, "failed_cases": [{"case_id": f["case_id"], "category": f["failure_category"]} for f in dev_fail]})
            break

        errors = await check_definition(candidate, req)
        if errors:
            iterations.append({"number": n, "score_before": before, "diagnosis": diagnoses, "proposed_patches": patches, "applied_patches": [], "accepted": False, "decision": f"rejected: patched definition invalid ({'; '.join(errors)[:300]})", "failed_cases": [{"case_id": f["case_id"], "category": f["failure_category"]} for f in dev_fail]})
            await ctx.emit(f"Iteration {n}: patched definition failed validation; reverted.", level="warning", kind="iteration")
            continue
        version = await save_version(ctx, agent_id, candidate, best_version, [{"iteration": n, **{k: p[k] for k in ("operator", "category", "reason", "targets")}} for p in patches])
        await ctx.emit(f"Iteration {n}: applied {len(patches)} patch(es) -> v{version}: " + "; ".join(f"{p['operator']} ({p['category']})" for p in patches), kind="iteration", payload={"iteration": n, "phase": "patch", "version": version})

        targets = list(dict.fromkeys(t for p in patches for t in p["targets"]))
        try:
            targeted = await run_cases(candidate, [cases_by_id[t] for t in targets], low_confidence=low_conf)
            flipped = [r["case_id"] for r in targeted if r["passed"]]
            new_results = dict(best_results)
            decision = None
            if not flipped:
                decision = "reverted early: none of the targeted dev failures passed after the patch (full re-run skipped to save budget)"
                after = None
            else:
                rest = [c for c in cases if c["case_id"] not in set(targets)]
                full_rest = await run_cases(candidate, rest, low_confidence=low_conf)
                for r in targeted + full_rest:
                    new_results[r["case_id"]] = r
                after = score_line(new_results)
        except BudgetExhausted as e:
            stop_reason = f"budget exhausted while evaluating iteration {n}: {e}"
            iterations.append({"number": n, "version": version, "score_before": before, "diagnosis": diagnoses, "proposed_patches": patches, "applied_patches": patches, "accepted": False, "decision": "reverted: " + stop_reason, "failed_cases": [{"case_id": f["case_id"], "category": f["failure_category"]} for f in dev_fail]})
            break

        accepted = False
        if decision is None:
            dev_after, hold_after = dev_holdout(new_results)
            not_run = sum(1 for r in new_results.values() if r.get("not_run"))
            if not_run:
                decision = f"reverted: {not_run} case(s) could not run (budget), comparison would be unfair"
            elif dev_after > dev_before and hold_after >= hold_before - HOLDOUT_TOLERANCE:
                accepted = True
                decision = f"accepted: dev {dev_before}->{dev_after}, holdout {hold_before}->{hold_after}"
            elif dev_after <= dev_before:
                decision = f"reverted: dev did not improve ({dev_before}->{dev_after})"
            else:
                decision = f"reverted: holdout regressed by more than {HOLDOUT_TOLERANCE} ({hold_before}->{hold_after}), likely overfitting to dev"
            run = await store_run(ctx, list(new_results.values()), label=f"iteration_{n}", agent_version=version, calibration=initial.get("calibration", {}))
        regressions = [cid for cid, r in new_results.items() if best_results[cid]["passed"] and not r["passed"]] if after else []
        record = {
            "number": n,
            "version": version,
            "parent_version": best_version,
            "score_before": before,
            "failed_cases": [{"case_id": f["case_id"], "category": f["failure_category"], "reasons": f.get("reasons", [])} for f in dev_fail],
            "diagnosis": diagnoses,
            "proposed_patches": patches,
            "applied_patches": patches,
            "tests_affected": targets,
            "targeted_flipped_to_pass": flipped,
            "score_after": after,
            "regressions": regressions,
            "accepted": accepted,
            "decision": decision,
            "remaining_failures": [cid for cid, r in (new_results if accepted else best_results).items() if not r["passed"]],
            "budget": ctx.budget.snapshot(),
        }
        iterations.append(record)
        async with session_scope() as s:
            s.add(Iteration(build_id=ctx.build_id, number=n, data=record, accepted=accepted))
        await ctx.save(f"iteration_{n}", record)
        await ctx.emit(f"Iteration {n}: {decision}", kind="iteration", level="info" if accepted else "warning", payload={"iteration": n, "phase": "decision", "accepted": accepted, "version": version})
        if accepted:
            best_def, best_version, best_results, best_run_label = candidate, version, new_results, f"iteration_{n}"
            async with session_scope() as s:
                agent = await s.get(Agent, agent_id)
                agent.current_version = version
        else:
            stop_reason = f"gain below 1 case in iteration {n} ({decision})"
            break
    else:
        stop_reason = stop_reason or f"reached the maximum of {max_iter} iterations"

    if ctx.budget.exhausted_reason and not stop_reason:
        stop_reason = f"budget exhausted: {ctx.budget.exhausted_reason}"
    await ctx.emit(f"Optimisation finished: {stop_reason}. Best version v{best_version} ({best_run_label}).", kind="iteration")
    return {
        "iterations": iterations,
        "stop_reason": stop_reason,
        "best_version": best_version,
        "best_run_label": best_run_label,
        "best_definition": best_def,
        "best_results": list(best_results.values()),
    }
