from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Artifact


async def save_artifact(session: AsyncSession, build_id: str, kind: str, content_json=None, content_text: str | None = None) -> Artifact:
    current = await session.scalar(select(func.max(Artifact.version)).where(Artifact.build_id == build_id, Artifact.kind == kind))
    a = Artifact(build_id=build_id, kind=kind, version=(current or 0) + 1, content_json=content_json, content_text=content_text)
    session.add(a)
    await session.flush()
    return a


async def latest_artifact(session: AsyncSession, build_id: str, kind: str) -> Artifact | None:
    return await session.scalar(
        select(Artifact).where(Artifact.build_id == build_id, Artifact.kind == kind).order_by(Artifact.version.desc()).limit(1)
    )


async def list_artifacts(session: AsyncSession, build_id: str) -> list[Artifact]:
    """Latest version of every kind."""
    rows = (await session.scalars(select(Artifact).where(Artifact.build_id == build_id).order_by(Artifact.kind, Artifact.version.desc()))).all()
    seen, out = set(), []
    for a in rows:
        if a.kind not in seen:
            seen.add(a.kind)
            out.append(a)
    return out
