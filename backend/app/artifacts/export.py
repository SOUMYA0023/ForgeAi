"""Export a build's artifacts to the committed folder layout (and zip)."""
import io
import json
import zipfile
from pathlib import Path

from sqlalchemy import select

from app.artifacts.store import latest_artifact
from app.db.models import Artifact, Build, Document
from app.db.session import session_scope

# folder path -> artifact kind
LAYOUT = {
    "intake.json": "intake",
    "requirements.json": "requirements",
    "requirements.md": "requirements_md",
    "groundability_report.json": "groundability_report",
    "groundability_report.md": "groundability_report_md",
    "agent_definition.json": "final_agent_definition",
    "initial_agent_definition.json": "agent_definition",
    "system_prompt.md": "final_system_prompt_md",
    "tool_config.json": "tool_config",
    "eval_set.json": "eval_set",
    "initial_evaluation.json": "initial_evaluation",
    "final_evaluation.json": "final_evaluation",
    "scorecard.json": "scorecard",
    "final_report.md": "final_report_md",
    "llm_usage.json": "llm_usage",
    "runtime_smoke.json": "runtime_smoke",
}


async def collect(build_id: str) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    async with session_scope() as s:
        build = await s.get(Build, build_id)
        if build is None:
            raise ValueError("unknown build")
        files["brief.md"] = build.brief.encode() + b"\n"
        for path, kind in LAYOUT.items():
            a = await latest_artifact(s, build_id, kind)
            if a is None:
                continue
            if a.content_text is not None:
                files[path] = a.content_text.encode()
            else:
                files[path] = json.dumps(a.content_json, indent=2, default=str).encode()
        iters = (await s.scalars(select(Artifact).where(Artifact.build_id == build_id, Artifact.kind.like("iteration_%")).order_by(Artifact.kind))).all()
        for a in iters:
            files[f"iterations/{a.kind}.json"] = json.dumps(a.content_json, indent=2, default=str).encode()
        docs = (await s.scalars(select(Document).where(Document.build_id == build_id))).all()
        for d in docs:
            files[f"documents/{d.filename}"] = d.data
        from app.db.models import Agent

        agent = await s.scalar(select(Agent).where(Agent.build_id == build_id))
        meta = {
            "build_id": build.id, "serial": build.serial, "status": build.status, "readiness": build.readiness, "final_score": build.final_score,
            "unattended": build.unattended, "models": build.model_config_snapshot, "budget": build.budget, "created_at": build.created_at.isoformat(),
            "started_at": build.started_at.isoformat() if build.started_at else None, "finished_at": build.finished_at.isoformat() if build.finished_at else None,
            "error": build.error, "notes": (build.meta or {}).get("notes", []), "budget_final": (build.meta or {}).get("budget_final"),
            "brief_sha": __import__("hashlib").sha256(build.brief.encode()).hexdigest()[:16],
            "documents": [{"id": d.id, "filename": d.filename, "sha256": d.sha256} for d in docs],
            "agent_id": agent.id if agent else None, "agent_current_version": agent.current_version if agent else None,
            "is_demo": build.is_demo,
        }
        files["metadata.json"] = json.dumps(meta, indent=2, default=str).encode()
    return files


async def export_folder(build_id: str, out: Path) -> list[str]:
    files = await collect(build_id)
    out.mkdir(parents=True, exist_ok=True)
    for rel, data in files.items():
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return sorted(files)


async def export_zip(build_id: str) -> bytes:
    files = await collect(build_id)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, data in sorted(files.items()):
            z.writestr(rel, data)
    return buf.getvalue()
