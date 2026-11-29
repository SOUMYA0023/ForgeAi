"""forge CLI: same services and database as the API."""
import asyncio
import json
import sys
from pathlib import Path

import typer
import yaml
from rich.console import Console
from rich.table import Table

from app.core.logging import setup_logging

app = typer.Typer(add_completion=False, help="ForgeAI: the agent that builds agents")
console = Console()


def _run(coro):
    return asyncio.run(coro)


async def _migrate():
    from sqlalchemy import text

    from app.db.models import Base
    from app.db.session import get_engine

    async with get_engine().begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(lambda c: Base.metadata.create_all(c, checkfirst=True))


def _score_table(scores: dict, title: str) -> Table:
    t = Table(title=title)
    for col in ("Slice", "Passed", "Rate"):
        t.add_column(col)
    t.add_row("overall", f"{scores['passed']}/{scores['total']}", f"{(scores['pass_rate'] or 0) * 100:.1f}%")
    for sp, v in scores["by_split"].items():
        t.add_row(sp, f"{v['passed']}/{v['total']}", f"{(v['pass_rate'] or 0) * 100:.1f}%")
    for c, v in scores["by_category"].items():
        t.add_row(c, f"{v['passed']}/{v['total']}", f"{(v['pass_rate'] or 0) * 100:.1f}%")
    return t


async def _interactive_intake(build_id: str) -> None:
    from app.artifacts.store import latest_artifact, save_artifact
    from app.db.session import session_scope

    async with session_scope() as s:
        qs = await latest_artifact(s, build_id, "intake_questions")
    answers = {}
    console.print("[bold]Intake questions[/bold] (press Enter to accept the default assumption)")
    for q in qs.content_json["questions"]:
        console.print(f"\n[cyan]{q['id']}[/cyan] {q['question']}\n  why: {q['why_it_matters']}\n  default: {q['default_assumption']}")
        ans = typer.prompt("  answer", default="", show_default=False)
        if ans.strip():
            answers[q["id"]] = ans.strip()
    async with session_scope() as s:
        await save_artifact(s, build_id, "intake_answers", {"answers": answers, "proceed": True, "reason": "cli"})


@app.command()
def build(
    brief: Path = typer.Option(..., exists=True, readable=True, help="Markdown/text file with the brief"),
    docs: Path = typer.Option(..., exists=True, file_okay=False, help="Folder of documents"),
    unattended: bool = typer.Option(False, "--unattended", help="Apply default assumptions, never pause"),
    answers: Path | None = typer.Option(None, "--answers", exists=True, help="YAML mapping of question id or text -> answer"),
    budget_calls: int | None = typer.Option(None, "--budget-calls"),
    budget_minutes: float | None = typer.Option(None, "--budget-minutes"),
    export: Path | None = typer.Option(None, "--export", help="Export artifacts to this folder"),
    demo: bool = typer.Option(False, "--demo", help="Mark as a demo build (public in the library)"),
    note: list[str] = typer.Option([], "--note", help="Note recorded in metadata.json (e.g. why this is a re-run)"),
):
    """Run the full factory on a brief and a document folder."""
    setup_logging(quiet=True)

    async def go():
        from app.artifacts.export import export_folder
        from app.artifacts.store import latest_artifact, save_artifact
        from app.db.models import Build, Status
        from app.db.session import session_scope
        from app.factory.orchestrator import run_build
        from app.factory.service import create_build

        await _migrate()
        files = [(p.name, p.read_bytes()) for p in sorted(docs.iterdir()) if p.is_file() and not p.name.startswith(".")]
        budget = {k: v for k, v in {"max_calls": budget_calls, "max_minutes": budget_minutes}.items() if v}
        b = await create_build(brief.read_text(), files, unattended=unattended, budget=budget, is_demo=demo, enqueue=False)
        if note:
            async with session_scope() as s:
                bb = await s.get(Build, b.id)
                bb.meta = {**(bb.meta or {}), "notes": list(note)}
        console.print(f"[bold]{b.serial}[/bold] created ({len(files)} file(s)); build id {b.id}")
        if answers:
            mapping = yaml.safe_load(answers.read_text()) or {}
            async with session_scope() as s:
                await save_artifact(s, b.id, "intake_answers_preset", {"answers": mapping})
        task = asyncio.create_task(run_build(b.id))
        last = 0
        from sqlalchemy import select

        from app.db.models import Event

        while True:
            await asyncio.sleep(1.0)
            async with session_scope() as s:
                evs = (await s.scalars(select(Event).where(Event.build_id == b.id, Event.id > last).order_by(Event.id))).all()
            for e in evs:
                last = e.id
                if e.kind in ("stage", "score", "consequence", "iteration", "build", "calibration", "needs_input") or e.level in ("warning", "error"):
                    color = {"error": "red", "warning": "yellow"}.get(e.level, "white")
                    console.print(f"[dim]{e.ts:%H:%M:%S}[/dim] [{color}]{e.stage or '':<16} {e.message}[/{color}]")
            if task.done():
                status = task.result()
                if status == Status.NEEDS_INPUT:
                    async with session_scope() as s:
                        preset = await latest_artifact(s, b.id, "intake_answers_preset")
                        qs = await latest_artifact(s, b.id, "intake_questions")
                    if preset is not None:
                        m = preset.content_json["answers"]
                        ans = {q["id"]: str(m.get(q["id"]) or m.get(q["question"]) or "") for q in qs.content_json["questions"]}
                        async with session_scope() as s:
                            await save_artifact(s, b.id, "intake_answers", {"answers": {k: v for k, v in ans.items() if v}, "proceed": True, "reason": "answers file"})
                    elif sys.stdin.isatty():
                        await _interactive_intake(b.id)
                    else:
                        async with session_scope() as s:
                            await save_artifact(s, b.id, "intake_answers", {"answers": {}, "proceed": True, "reason": "non-interactive"})
                    task = asyncio.create_task(run_build(b.id))
                    continue
                break
        async with session_scope() as s:
            bb = await s.get(Build, b.id)
            sc = await latest_artifact(s, b.id, "scorecard")
        if bb.status == Status.COMPLETED and sc:
            console.print(_score_table(sc.content_json["initial"], "Initial"))
            console.print(_score_table(sc.content_json["final"], f"Final (v{sc.content_json['agent_version']})"))
            console.print(f"Readiness: [bold]{bb.readiness}[/bold]")
        else:
            console.print(f"[red]Build {bb.status}: {bb.error}[/red]")
        if export:
            files_written = await export_folder(b.id, export)
            console.print(f"Exported {len(files_written)} file(s) to {export} (report: {export / 'final_report.md'})")
        return bb.status

    status = _run(go())
    raise typer.Exit(0 if status == "completed" else 1)


async def _load_definition(target: str) -> dict:
    from sqlalchemy import select

    from app.db.models import Agent, AgentVersion
    from app.db.session import session_scope

    p = Path(target)
    if p.exists():
        return json.loads(p.read_text())
    async with session_scope() as s:
        agent = await s.get(Agent, target)
        if agent is None:
            raise typer.BadParameter(f"no definition file or agent id '{target}'")
        v = await s.scalar(select(AgentVersion).where(AgentVersion.agent_id == agent.id, AgentVersion.version == agent.current_version))
        return v.definition


@app.command()
def chat(target: str = typer.Argument(..., help="definition.json path or agent id")):
    """Chat with any agent definition through the generic runner."""
    setup_logging(quiet=True)

    async def go():
        from app.runtime.runner import AgentRunner

        d = await _load_definition(target)
        runner = await AgentRunner.load(d)
        console.print(f"[bold]{d['agent']['name']}[/bold] v{d['agent']['version']} | tools: {', '.join(runner.allowed_tools) or 'none'} | Ctrl-D to quit")
        history: list[dict] = []
        while True:
            try:
                msg = console.input("[cyan]you> [/cyan]")
            except (EOFError, KeyboardInterrupt):
                break
            if not msg.strip():
                continue
            t = await runner.run_turn(msg, history)
            r = t.response
            style = "yellow" if r.refused else "white"
            console.print(f"[{style}]{r.answer}[/{style}]")
            for i, c in enumerate(r.citations, 1):
                console.print(f"  [dim][{i}] {c.document} {c.page_or_rows or ''} ({c.chunk_id[:8]})[/dim]")
            for tc in r.tool_calls:
                console.print(f"  [dim]tool {tc['tool']} {json.dumps(tc['input'])} -> {json.dumps(tc.get('output'), default=str)[:200] if tc['ok'] else tc['error']} ({tc['ms']} ms)[/dim]")
            if r.refused:
                console.print(f"  [yellow]refused: {r.refusal_reason}[/yellow]")
            history += [{"role": "user", "content": msg}, {"role": "assistant", "content": r.answer}]

    _run(go())


@app.command("eval")
def eval_cmd(agent_id: str, split: str = typer.Option("all", "--split")):
    """Re-run the build's eval set against the agent's current version."""
    setup_logging(quiet=True)

    async def go():
        from app.artifacts.store import latest_artifact
        from app.db.models import Agent, Build
        from app.db.session import session_scope
        from app.factory.context import BuildContext
        from app.factory.evaluate import evaluate
        from app.llm.budget import BudgetMeter

        async with session_scope() as s:
            agent = await s.get(Agent, agent_id)
            build = await s.get(Build, agent.build_id)
            es = await latest_artifact(s, build.id, "eval_set")
        d = await _load_definition(agent_id)
        cases = [c for c in es.content_json["cases"] if split == "all" or c["split"] == split]
        ctx = BuildContext(build, BudgetMeter(10**6, 10**9, 10**4))
        res = await evaluate(ctx, d, cases, label=f"cli_{split}", agent_version=d["agent"]["version"])
        console.print(_score_table(res["scores"], f"{d['agent']['name']} v{d['agent']['version']} ({split})"))

    _run(go())


@app.command()
def export(build_id: str, out: Path = typer.Option(..., "--out")):
    """Export a build's artifacts to a folder."""
    setup_logging(quiet=True)

    async def go():
        from app.artifacts.export import export_folder

        files = await export_folder(build_id, out)
        console.print(f"wrote {len(files)} files to {out}")

    _run(go())


@app.command()
def doctor():
    """Check DB, pgvector, embeddings, LLM provider, both models, tools."""
    setup_logging(quiet=True)

    async def go():
        from app.core.health import readiness

        r = await readiness(deep=True)
        for k, v in r["checks"].items():
            mark = "[green]ok[/green]" if v.get("ok") else "[red]FAIL[/red]"
            console.print(f"{mark} {k}: {v.get('detail', '')}")
        return r["ok"]

    ok = _run(go())
    raise typer.Exit(0 if ok else 1)


@app.command()
def migrate():
    """Create the schema (idempotent)."""
    _run(_migrate())
    console.print("schema ready")


if __name__ == "__main__":
    app()
