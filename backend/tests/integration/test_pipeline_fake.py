"""Full pipeline on the unseen fixture with the scripted FakeLLM.

Proves the stages wire together, artifacts are produced, the groundability guard moves an unsupported
topic to refusal, tool selection rejects an unjustified tool, and resume skips completed stages.
It says nothing about quality: that comes only from real-provider runs.
"""
import os
from pathlib import Path

import pytest
from sqlalchemy import func, select, text

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "unseen"


@pytest.fixture(scope="module", autouse=True)
def fake_env():
    os.environ["LLM_PROVIDER"] = "fake"
    os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql+asyncpg://soumyasumankar@localhost:5432/forgeai_test")
    from app.core.config import get_settings

    get_settings.cache_clear()
    yield
    os.environ.pop("LLM_PROVIDER", None)
    get_settings.cache_clear()


async def test_full_pipeline_with_fake_llm():
    from app.artifacts.export import collect
    from app.db.models import Base, StageRun
    from app.db.session import get_engine, reset_engine, session_scope
    from app.factory.orchestrator import run_build
    from app.factory.service import create_build
    from tests.integration.fake_responders import install

    await reset_engine()
    async with get_engine().begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    install()
    files = [(p.name, p.read_bytes()) for p in sorted((FIXTURE / "docs").iterdir())]
    b = await create_build((FIXTURE / "brief.md").read_text(), files, unattended=True, enqueue=False)
    status = await run_build(b.id)
    async with session_scope() as s:
        from app.db.models import Build

        build = await s.get(Build, b.id)
    assert status == "completed", build.error
    files_out = await collect(b.id)
    for required in ["intake.json", "requirements.json", "groundability_report.json", "agent_definition.json", "system_prompt.md", "tool_config.json",
                     "eval_set.json", "initial_evaluation.json", "final_evaluation.json", "scorecard.json", "final_report.md", "llm_usage.json", "metadata.json"]:
        assert required in files_out, required

    import json

    ground = json.loads(files_out["groundability_report.json"])
    assert any("salary" in u["topic"] for u in ground["unsupported"])
    req = json.loads(files_out["requirements.json"])
    assert any("salary" in r["topic"] for r in req["must_refuse"])
    assert not any("salary" in m["topic"] for m in req["must_answer"])
    tools = json.loads(files_out["tool_config.json"])
    assert tools["selected"] == [] and any(r["name"] == "weather" for r in tools["rejected"])
    definition = json.loads(files_out["agent_definition.json"])
    assert "salary bands" in definition["system_prompt"]["sections"]["refusal_rules"]
    es = json.loads(files_out["eval_set.json"])
    assert es["composition"]["refusal"] >= 5 and es["composition"]["holdout"] > 0
    report = files_out["final_report.md"].decode()
    sc = json.loads(files_out["scorecard.json"])
    assert f"{sc['final']['passed']}/{sc['final']['total']}" in report

    # Resume: a second run reuses every completed stage (no new stage runs)
    async with session_scope() as s:
        before = await s.scalar(select(func.count()).select_from(StageRun).where(StageRun.build_id == b.id))
    assert await run_build(b.id) == "completed"
    async with session_scope() as s:
        after = await s.scalar(select(func.count()).select_from(StageRun).where(StageRun.build_id == b.id))
    assert before == after
    await reset_engine()
