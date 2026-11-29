"""Seed a database with committed demo builds, exactly as they ran (no re-running, no re-scoring).

    python scripts/seed_demos.py dump <build_id> artifacts/demo_hr     # after `forge build --export`
    python scripts/seed_demos.py [--if-empty]                          # load every artifacts/*/_seed/db.json

Rows are restored with their original ids; document bytes come from the artifact folder's documents/;
chunks and embeddings are rebuilt locally (deterministic fastembed), so citations resolve in the playground.
"""
import argparse
import asyncio
import json
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for candidate in (ROOT / "backend", ROOT):
    if (candidate / "app").exists():
        sys.path.insert(0, str(candidate))
        break
ART = Path(os.environ.get("SEED_ARTIFACTS_DIR", ROOT / "artifacts"))

TABLES = ["builds", "documents", "artifacts", "agents", "agent_versions", "eval_cases", "eval_runs", "case_results", "iterations", "stage_runs", "events", "llm_calls"]


def _ser(v):
    if isinstance(v, datetime):
        return {"__dt__": v.isoformat()}
    if isinstance(v, (bytes, memoryview)):
        return None
    return v


def _deser(v):
    if isinstance(v, dict) and "__dt__" in v:
        return datetime.fromisoformat(v["__dt__"])
    return v


async def dump(build_id: str, out: Path) -> None:
    from sqlalchemy import select

    from app.db import models as M
    from app.db.session import session_scope

    model_of = {m.__tablename__: m for m in [M.Build, M.Document, M.Artifact, M.Agent, M.AgentVersion, M.EvalCase, M.EvalRun, M.CaseResult, M.Iteration, M.StageRun, M.Event, M.LLMCall]}
    data: dict[str, list] = {}
    async with session_scope() as s:
        agent_ids = [a.id for a in (await s.scalars(select(M.Agent).where(M.Agent.build_id == build_id))).all()]
        run_ids = [r.id for r in (await s.scalars(select(M.EvalRun).where(M.EvalRun.build_id == build_id))).all()]
        for t in TABLES:
            m = model_of[t]
            if t == "builds":
                q = select(m).where(m.id == build_id)
            elif t == "agent_versions":
                q = select(m).where(m.agent_id.in_(agent_ids))
            elif t == "case_results":
                q = select(m).where(m.run_id.in_(run_ids))
            else:
                q = select(m).where(m.build_id == build_id)
            rows = (await s.scalars(q)).all()
            cols = [c.key for c in m.__table__.columns if c.key != "data" or t != "documents"]
            data[t] = [{c: _ser(getattr(r, c)) for c in cols} for r in rows]
    (out / "_seed").mkdir(parents=True, exist_ok=True)
    (out / "_seed" / "db.json").write_text(json.dumps(data, default=str))
    print(f"dumped {sum(len(v) for v in data.values())} rows to {out / '_seed' / 'db.json'}")


async def load(if_empty: bool) -> None:
    from sqlalchemy import func, select, text

    from app.db import models as M
    from app.db.session import get_engine, session_scope
    from app.ingestion.chunking import ChunkingConfig
    from app.ingestion.indexer import index_documents

    async with get_engine().begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(lambda c: M.Base.metadata.create_all(c, checkfirst=True))
    model_of = {m.__tablename__: m for m in [M.Build, M.Document, M.Artifact, M.Agent, M.AgentVersion, M.EvalCase, M.EvalRun, M.CaseResult, M.Iteration, M.StageRun, M.Event, M.LLMCall]}
    async with session_scope() as s:
        if if_empty and await s.scalar(select(func.count()).select_from(M.Build).where(M.Build.status == "completed")):
            print("completed builds already present; skipping seed")
            return
    for seed in sorted(ART.glob("*/_seed/db.json")):
        folder = seed.parent.parent
        data = json.loads(seed.read_text())
        build_id = data["builds"][0]["id"]
        async with session_scope() as s:
            if await s.get(M.Build, build_id):
                print(f"{folder.name}: already seeded")
                continue
            b = {k: _deser(v) for k, v in data["builds"][0].items()}
            taken = await s.scalar(select(M.Build.id).where(M.Build.serial == b["serial"]))
            if taken:
                n = await s.scalar(select(func.count()).select_from(M.Build))
                b["serial"] = f"WO-{n + 1:04d}"
            s.add(M.Build(**b))
            await s.flush()
            for row in data["documents"]:
                r = {k: _deser(v) for k, v in row.items()}
                r["data"] = (folder / "documents" / r["filename"]).read_bytes()
                s.add(M.Document(**r))
            await s.flush()
            for t in TABLES[2:]:
                for row in data.get(t, []):
                    r = {k: _deser(v) for k, v in row.items()}
                    if t in ("iterations", "stage_runs", "events", "llm_calls", "case_results", "agent_versions"):
                        r.pop("id", None)  # bigint serials: let the target sequence assign
                    s.add(model_of[t](**r))
                await s.flush()
        # Rebuild chunks for the default and the final chunking configs
        async with session_scope() as s:
            docs = list((await s.scalars(select(M.Document).where(M.Document.build_id == build_id))).all())
            await index_documents(s, build_id, docs, ChunkingConfig())
            final = json.loads((folder / "agent_definition.json").read_text())
            await index_documents(s, build_id, docs, ChunkingConfig(**final["knowledge"]["chunking"]))
        print(f"{folder.name}: seeded build {b['serial']}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="load", choices=["load", "dump"])
    ap.add_argument("build_id", nargs="?")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--if-empty", action="store_true")
    a = ap.parse_args()
    if a.cmd == "dump":
        asyncio.run(dump(a.build_id, Path(a.out)))
    else:
        asyncio.run(load(a.if_empty))
