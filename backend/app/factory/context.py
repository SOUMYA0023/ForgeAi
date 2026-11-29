import json
import logging

from sqlalchemy import select

from app.artifacts.store import latest_artifact, save_artifact
from app.db.models import Build, Document, Event, Status
from app.db.session import session_scope
from app.ingestion.chunking import ChunkingConfig
from app.llm.budget import BudgetMeter

log = logging.getLogger("forge.factory")


class NeedsInput(Exception):
    """Raised by a stage that must pause for optional human input (attended mode only)."""


class StageFailed(Exception):
    pass


class BuildContext:
    def __init__(self, build: Build, budget: BudgetMeter):
        self.build_id = build.id
        self.serial = build.serial
        self.brief = build.brief
        self.unattended = build.unattended
        self.pause_for_requirements = build.pause_for_requirements
        self.budget = budget
        self.stage: str | None = None
        self.default_chunking = ChunkingConfig()

    async def emit(self, message: str, level: str = "info", kind: str = "log", payload: dict | None = None, stage: str | None = None):
        log.info(json.dumps({"build": self.serial, "stage": stage or self.stage, "msg": message}))
        async with session_scope() as s:
            s.add(Event(build_id=self.build_id, stage=stage or self.stage, level=level, kind=kind, message=message, payload=payload or {}))

    async def save(self, kind: str, content_json=None, content_text: str | None = None) -> str:
        async with session_scope() as s:
            a = await save_artifact(s, self.build_id, kind, content_json, content_text)
            return a.id

    async def load(self, kind: str, required: bool = True):
        async with session_scope() as s:
            a = await latest_artifact(s, self.build_id, kind)
        if a is None:
            if required:
                raise StageFailed(f"missing artifact '{kind}'")
            return None
        return a.content_json if a.content_json is not None else a.content_text

    async def artifact_id(self, kind: str) -> str | None:
        async with session_scope() as s:
            a = await latest_artifact(s, self.build_id, kind)
            return a.id if a else None

    async def documents(self, only_ok: bool = True) -> list[Document]:
        async with session_scope() as s:
            q = select(Document).where(Document.build_id == self.build_id).order_by(Document.created_at, Document.filename)
            docs = list((await s.scalars(q)).all())
        return [d for d in docs if d.status == Status.COMPLETED] if only_ok else docs

    async def build_row(self) -> Build:
        async with session_scope() as s:
            return await s.get(Build, self.build_id)
