"""Explicit, resumable state machine over the factory stages.

Each stage: typed output persisted as an artifact, max attempts, input hash. A stage whose input hash
matches a completed stage_run is reused, so a crashed or redeployed build resumes where it stopped.
"""
import hashlib
import json
import logging
import traceback
from datetime import datetime, timezone
from typing import Awaitable, Callable

from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.models import Build, Document, LLMCall, StageRun, Status
from app.db.session import session_scope
from app.factory import evalgen, generator, groundability, ingest, intake, optimizer, report, requirements, smoke, validate
from app.factory.context import BuildContext, NeedsInput, StageFailed
from app.factory.groundability import to_markdown as ground_md
from app.factory.requirements import to_markdown as req_md
from app.llm.budget import BudgetExhausted, BudgetMeter, CallContext, current_budget, current_call_ctx
from app.llm.provider import LLMError
from app.llm.structured import StructuredOutputError
from app.runtime.definition import AgentDefinition, SystemPrompt

log = logging.getLogger("forge.orchestrator")

STAGE_LABELS = {
    "ingest": "Ingest", "intake": "Intake", "requirements": "Requirements", "groundability": "Groundability", "generate_agent": "Generate",
    "validate_agent": "Validate", "generate_evals": "Evals", "validate_evals": "Evals", "evaluate_initial": "Evaluate", "optimize": "Optimise",
    "evaluate_final": "Evaluate", "runtime_smoke": "Report", "report": "Report",
}


async def _validate_evals(ctx: BuildContext) -> dict:
    es = await ctx.load("eval_set")
    issues = []
    ids = [c["case_id"] for c in es["cases"]]
    if len(ids) != len(set(ids)):
        issues.append("duplicate case ids")
    for c in es["cases"]:
        if c["category"] == "answerable" and (not c.get("key_facts") or not c.get("supporting_quotes")):
            issues.append(f"{c['case_id']}: answerable case without facts/quotes")
        if c["split"] not in ("dev", "holdout"):
            issues.append(f"{c['case_id']}: bad split")
    comp = es["composition"]
    gates = {
        "total >= 20": comp["total"] >= 20, "answerable >= 10": comp["answerable"] >= 10, "refusal >= 5": comp["refusal"] >= 5, "edge >= 5": comp["edge"] >= 5,
        "multi_doc >= 2": comp["edge_subtypes"].get("multi_doc", 0) >= 2, "ambiguous >= 1": comp["edge_subtypes"].get("ambiguous", 0) >= 1,
        "false_premise >= 1": comp["edge_subtypes"].get("false_premise", 0) >= 1, "missing_info >= 1": comp["edge_subtypes"].get("missing_info", 0) >= 1,
        "holdout non-empty": comp["holdout"] > 0,
    }
    failed = [k for k, v in gates.items() if not v]
    if issues:
        raise StageFailed("eval set invalid: " + "; ".join(issues[:5]))
    if comp["total"] < 6:
        raise StageFailed(f"only {comp['total']} validated eval cases; cannot evaluate meaningfully")
    await ctx.emit("Eval composition gates: " + ("all passed." if not failed else f"not met: {', '.join(failed)} (proceeding; shortfall reported honestly)."), level="info" if not failed else "warning")
    return {"gates": gates, "failed_gates": failed, "issues": issues}


async def _evaluate_initial(ctx: BuildContext) -> dict:
    from app.factory.evaluate import evaluate

    d = await ctx.load("agent_definition")
    es = await ctx.load("eval_set")
    await ctx.emit(f"Running {len(es['cases'])} eval cases through the generic runner, then the layered judge.")
    res = await evaluate(ctx, d, es["cases"], label="initial", agent_version=d["agent"]["version"])
    s = res["scores"]
    await ctx.emit(f"Initial score: {s['passed']}/{s['total']} (dev {s['by_split']['dev']['passed']}/{s['by_split']['dev']['total']}, holdout {s['by_split']['holdout']['passed']}/{s['by_split']['holdout']['total']}).", kind="score", payload={"label": "initial", "scores": s})
    return res


async def _evaluate_final(ctx: BuildContext) -> dict:
    opt = await ctx.load("optimize")
    initial = await ctx.load("initial_evaluation")
    from app.factory.evaluate import compute_scores

    results = opt["best_results"]
    note = (
        f"the final evaluation is the full dev+holdout run of the accepted version v{opt['best_version']} ({opt['best_run_label']}); "
        "it was not re-run a second time, to stay within the LLM budget"
    )
    s = compute_scores(results)
    await ctx.emit(f"Final score (v{opt['best_version']}): {s['passed']}/{s['total']}.", kind="score", payload={"label": "final", "scores": s})
    return {"label": "final", "agent_version": opt["best_version"], "source_run": opt["best_run_label"], "source_note": note, "scores": s, "results": results, "calibration": initial.get("calibration", {})}


async def _optimize(ctx: BuildContext) -> dict:
    return await optimizer.run(ctx)


Stage = tuple[str, Callable[[BuildContext], Awaitable[dict]], str, list[str]]
# (name, function, output artifact kind, dependency artifact kinds for the input hash)
STAGES: list[Stage] = [
    ("ingest", ingest.run, "ingest", []),
    ("intake", intake.run, "intake", ["ingest", "intake_answers"]),
    ("requirements", requirements.run, "requirements_draft", ["intake"]),
    ("groundability", groundability.run, "groundability_report", ["requirements_draft"]),
    ("generate_agent", generator.run, "agent_definition_draft", ["requirements", "groundability_report"]),
    ("validate_agent", validate.run, "agent_validation", ["agent_definition_draft"]),
    ("generate_evals", evalgen.run, "eval_set", ["requirements", "groundability_report"]),
    ("validate_evals", _validate_evals, "eval_validation", ["eval_set"]),
    ("evaluate_initial", _evaluate_initial, "initial_evaluation", ["agent_definition", "eval_set"]),
    ("optimize", _optimize, "optimize", ["initial_evaluation"]),
    ("evaluate_final", _evaluate_final, "final_evaluation", ["optimize"]),
    ("runtime_smoke", smoke.run, "runtime_smoke", ["final_agent_definition"]),
    ("report", report.run, "final_report", ["final_evaluation", "runtime_smoke"]),
]
STAGE_NAMES = [s[0] for s in STAGES]


async def post_stage(ctx: BuildContext, name: str, output: dict) -> None:
    """Derived artifacts written after a stage completes."""
    if name == "groundability":
        final_req = output["requirements_final"]
        await ctx.save("requirements", final_req)
        await ctx.save("requirements_md", content_text=req_md(final_req))
    elif name == "validate_agent":
        d = output["definition"]
        await ctx.save("agent_definition", d)
        await ctx.save("system_prompt_md", content_text=SystemPrompt.model_validate(d["system_prompt"]).render())
    elif name == "optimize":
        d = output["best_definition"]
        await ctx.save("final_agent_definition", d)
        await ctx.save("final_system_prompt_md", content_text=SystemPrompt.model_validate(d["system_prompt"]).render())
    elif name == "report":
        await ctx.save("final_report_md", content_text=output["markdown"])


async def input_hash(ctx: BuildContext, name: str, deps: list[str]) -> str:
    parts = [name]
    if name == "ingest":
        async with session_scope() as s:
            parts += [f"{d.id}:{d.sha256}" for d in (await s.scalars(select(Document).where(Document.build_id == ctx.build_id).order_by(Document.id))).all()]
    for k in deps:
        parts.append(f"{k}={await ctx.artifact_id(k)}")
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


async def _set_build(build_id: str, **fields) -> None:
    async with session_scope() as s:
        b = await s.get(Build, build_id)
        for k, v in fields.items():
            setattr(b, k, v)


async def _init_budget(build: Build) -> BudgetMeter:
    s = get_settings()
    cfg = build.budget or {}
    meter = BudgetMeter(
        max_calls=int(cfg.get("max_calls") or s.budget_max_calls),
        max_tokens=int(cfg.get("max_tokens") or s.budget_max_tokens),
        max_minutes=float(cfg.get("max_minutes") or s.budget_max_minutes),
    )
    async with session_scope() as sess:
        calls, tin, tout = (await sess.execute(select(func.count(), func.coalesce(func.sum(LLMCall.tokens_in), 0), func.coalesce(func.sum(LLMCall.tokens_out), 0)).where(LLMCall.build_id == build.id))).one()
    meter.calls, meter.tokens = int(calls), int(tin) + int(tout)
    if build.started_at:
        import time

        elapsed = (datetime.now(timezone.utc) - build.started_at).total_seconds()
        # Time spent waiting for human input does not count against the wall-clock budget
        waited = float((build.meta or {}).get("waited_seconds", 0))
        meter.started = time.monotonic() - max(0.0, elapsed - waited)
    return meter


async def run_build(build_id: str) -> str:
    """Run (or resume) a build. Returns the final build status."""
    async with session_scope() as s:
        build = await s.get(Build, build_id)
        if build is None:
            raise ValueError(f"unknown build {build_id}")
        if build.started_at is None:
            build.started_at = datetime.now(timezone.utc)
        if build.status == Status.NEEDS_INPUT and build.meta.get("paused_at"):
            paused = datetime.fromisoformat(build.meta["paused_at"])
            build.meta = {**build.meta, "waited_seconds": float(build.meta.get("waited_seconds", 0)) + (datetime.now(timezone.utc) - paused).total_seconds(), "paused_at": None}
        build.status = Status.RUNNING
        build.error = None
        await s.flush()
        meter = await _init_budget(build)
        ctx = BuildContext(build, meter)
    budget_token = current_budget.set(meter)
    try:
        s_cfg = get_settings()
        if s_cfg.llm_provider != "fake" and (not s_cfg.llm_api_key and "localhost" not in s_cfg.llm_base_url):
            raise StageFailed("LLM provider is not configured (LLM_API_KEY missing); refusing to run a build without a real model")
        for name, fn, kind, deps in STAGES:
            ctx.stage = name
            current_call_ctx.set(CallContext(build_id=build_id, stage=name))
            h = await input_hash(ctx, name, deps)
            async with session_scope() as s:
                done = await s.scalar(
                    select(StageRun).where(StageRun.build_id == build_id, StageRun.stage == name, StageRun.status == Status.COMPLETED, StageRun.input_hash == h).order_by(StageRun.id.desc()).limit(1)
                )
            if done and await ctx.artifact_id(kind):
                continue
            await _set_build(build_id, current_stage=name)
            await ctx.emit(f"Stage started: {name}", kind="stage", payload={"stage": name, "status": "running", "label": STAGE_LABELS[name]})
            attempts = 2 if name not in ("evaluate_initial", "optimize") else 1
            for attempt in range(1, attempts + 1):
                async with session_scope() as s:
                    run = StageRun(build_id=build_id, stage=name, status=Status.RUNNING, attempt=attempt, input_hash=h)
                    s.add(run)
                    await s.flush()
                    run_id = run.id
                try:
                    output = await fn(ctx)
                    art = await ctx.save(kind, output) if kind != "final_report" else await ctx.save(kind, {k: v for k, v in output.items() if k != "markdown"})
                    await post_stage(ctx, name, output)
                    async with session_scope() as s:
                        r = await s.get(StageRun, run_id)
                        r.status, r.finished_at, r.output_ref = Status.COMPLETED, datetime.now(timezone.utc), art
                    await ctx.emit(f"Stage completed: {name}", kind="stage", payload={"stage": name, "status": "completed"})
                    break
                except NeedsInput as e:
                    async with session_scope() as s:
                        r = await s.get(StageRun, run_id)
                        r.status, r.finished_at, r.error = Status.NEEDS_INPUT, datetime.now(timezone.utc), str(e)
                        b = await s.get(Build, build_id)
                        b.status = Status.NEEDS_INPUT
                        b.meta = {**(b.meta or {}), "paused_at": datetime.now(timezone.utc).isoformat()}
                    await ctx.emit(f"Paused for input at {name}: {e}", kind="stage", payload={"stage": name, "status": "needs_input"})
                    return Status.NEEDS_INPUT
                except (StageFailed, BudgetExhausted) as e:
                    await _fail_stage(ctx, run_id, name, str(e))
                    raise
                except (LLMError, StructuredOutputError) as e:
                    await _fail_stage(ctx, run_id, name, str(e), final=attempt == attempts)
                    if attempt == attempts:
                        raise StageFailed(f"{name}: {e}") from e
                except Exception as e:
                    log.error("stage %s crashed: %s", name, traceback.format_exc())
                    await _fail_stage(ctx, run_id, name, f"{type(e).__name__}: {e}", final=attempt == attempts)
                    if attempt == attempts:
                        raise StageFailed(f"{name} crashed: {type(e).__name__}: {str(e)[:300]}") from e
            if name == "groundability" and ctx.pause_for_requirements and not await ctx.artifact_id("requirements_approved"):
                async with session_scope() as s:
                    b = await s.get(Build, build_id)
                    b.status = Status.NEEDS_INPUT
                    b.meta = {**(b.meta or {}), "paused_at": datetime.now(timezone.utc).isoformat(), "checkpoint": "requirements"}
                await ctx.emit("Paused at the requirements checkpoint: review, edit and approve the requirements to continue.", kind="needs_input", payload={"stage": "requirements", "status": "needs_input", "checkpoint": "requirements"})
                return Status.NEEDS_INPUT

        rep = await ctx.load("final_report")
        fe = await ctx.load("final_evaluation")
        async with session_scope() as s:
            b = await s.get(Build, build_id)
            b.status, b.finished_at, b.current_stage = Status.COMPLETED, datetime.now(timezone.utc), None
            b.readiness, b.final_score = rep["readiness"], fe["scores"]["pass_rate"]
            b.meta = {**(b.meta or {}), "budget_final": meter.snapshot()}
        await ctx.emit(f"Build completed. Readiness: {rep['readiness']}.", kind="build", payload={"status": "completed", "readiness": rep["readiness"]})
        return Status.COMPLETED
    except (StageFailed, BudgetExhausted) as e:
        msg = str(e) if isinstance(e, StageFailed) else f"budget exhausted before the agent could be evaluated: {e}"
        async with session_scope() as s:
            b = await s.get(Build, build_id)
            b.status, b.finished_at, b.error = Status.FAILED, datetime.now(timezone.utc), msg[:2000]
            b.meta = {**(b.meta or {}), "budget_final": meter.snapshot()}
        await ctx.emit(f"Build failed: {msg}", level="error", kind="build", payload={"status": "failed"})
        return Status.FAILED
    finally:
        current_budget.reset(budget_token)


async def _fail_stage(ctx: BuildContext, run_id: int, name: str, error: str, final: bool = True) -> None:
    async with session_scope() as s:
        r = await s.get(StageRun, run_id)
        r.status, r.finished_at, r.error = Status.FAILED, datetime.now(timezone.utc), error[:2000]
    await ctx.emit(
        f"Stage {name} failed{'' if final else ' (will retry)'}: {error[:300]}", level="error" if final else "warning", kind="stage",
        payload={"stage": name, "status": "failed" if final else "retrying", "error": error[:500]},
    )


def stage_list() -> list[dict]:
    return [{"name": n, "label": STAGE_LABELS[n]} for n in STAGE_NAMES]


__all__ = ["run_build", "STAGE_NAMES", "stage_list", "AgentDefinition", "json"]
