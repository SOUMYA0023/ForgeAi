"""Build creation and job queue, shared by the API and the CLI."""
import asyncio
import hashlib
import logging
from datetime import datetime, timezone

from sqlalchemy import func, select, text, update

from app.core.config import get_settings
from app.db.models import Build, Document, Job, Status
from app.db.session import session_scope
from app.ingestion.parsers import UploadRejected, parse_document, validate_upload

log = logging.getLogger("forge.worker")


class BuildRejected(Exception):
    pass


async def next_serial(session) -> str:
    n = await session.scalar(select(func.count()).select_from(Build))
    while True:
        n += 1
        serial = f"WO-{n:04d}"
        if not await session.scalar(select(Build.id).where(Build.serial == serial)):
            return serial


async def create_build(brief: str, files: list[tuple[str, bytes]], *, unattended: bool = True, budget: dict | None = None, pause_for_requirements: bool = False, is_demo: bool = False, enqueue: bool = True) -> Build:
    s = get_settings()
    brief = (brief or "").strip()
    if len(brief) < 20:
        raise BuildRejected("brief must be at least 20 characters")
    if len(brief) > 6000:
        raise BuildRejected("brief must be at most 6000 characters")
    if not files:
        raise BuildRejected("at least one document is required")
    if len(files) > s.upload_max_files:
        raise BuildRejected(f"at most {s.upload_max_files} files per build")
    total = sum(len(b) for _, b in files)
    if total > s.upload_max_build_mb * 1024 * 1024:
        raise BuildRejected(f"total upload {total / 1e6:.1f} MB exceeds {s.upload_max_build_mb} MB")
    validated, rejected = [], []
    for name, data in files:
        try:
            v = validate_upload(name, data, s.upload_max_mb * 1024 * 1024)
            parsed = parse_document(v.filename, v.data)  # reject unreadable files up front, before queueing
            validated.append((v, parsed))
        except UploadRejected as e:
            rejected.append(str(e))
    if not validated:
        raise BuildRejected("no valid documents: " + "; ".join(rejected))
    names = [v.filename for v, _ in validated]
    if len(set(names)) != len(names):
        raise BuildRejected("duplicate filenames")
    async with session_scope() as sess:
        build = Build(
            serial=await next_serial(sess), brief=brief, unattended=unattended, pause_for_requirements=pause_for_requirements, budget=budget or {}, is_demo=is_demo,
            model_config_snapshot={"agent_model": s.agent_model, "judge_model": s.judge_model, "llm_base_url": s.llm_base_url, "judge_base_url": s.judge_url, "llm_provider": s.llm_provider},
            meta={"rejected_uploads": rejected},
        )
        sess.add(build)
        await sess.flush()
        for v, parsed in validated:
            sess.add(Document(
                build_id=build.id, filename=v.filename, mime=v.mime, data=v.data, size=len(v.data), sha256=hashlib.sha256(v.data).hexdigest(),
                status=Status.COMPLETED, parsed=parsed, title=parsed.get("title") or v.filename, page_count=parsed.get("page_count"),
            ))
        if enqueue:
            sess.add(Job(build_id=build.id))
        await sess.flush()
        return build


async def enqueue_build(build_id: str) -> None:
    async with session_scope() as s:
        existing = await s.scalar(select(Job.id).where(Job.build_id == build_id, Job.status.in_([Status.QUEUED, Status.RUNNING])))
        if not existing:
            s.add(Job(build_id=build_id))
        b = await s.get(Build, build_id)
        if b.status in (Status.NEEDS_INPUT, Status.FAILED):
            b.status = Status.QUEUED


async def requeue_stale_jobs() -> int:
    """Jobs left 'running' by a crashed process go back to the queue; the build resumes by input hash."""
    async with session_scope() as s:
        res = await s.execute(update(Job).where(Job.status == Status.RUNNING).values(status=Status.QUEUED, error="requeued after restart"))
        await s.execute(update(Build).where(Build.status == Status.RUNNING).values(status=Status.QUEUED))
        return res.rowcount or 0


async def claim_job() -> Job | None:
    async with session_scope() as s:
        row = (await s.execute(text(
            "SELECT id FROM jobs WHERE status = 'queued' ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1"
        ))).first()
        if not row:
            return None
        job = await s.get(Job, row[0])
        job.status = Status.RUNNING
        job.attempts += 1
        job.started_at = datetime.now(timezone.utc)
        return job


async def finish_job(job_id: int, status: str, error: str | None = None) -> None:
    async with session_scope() as s:
        j = await s.get(Job, job_id)
        j.status, j.finished_at, j.error = status, datetime.now(timezone.utc), error


async def expire_intake_deadlines() -> None:
    async with session_scope() as s:
        due = (await s.scalars(select(Build.id).where(Build.status == Status.NEEDS_INPUT, Build.intake_deadline.is_not(None), Build.intake_deadline < datetime.now(timezone.utc)))).all()
    for bid in due:
        await enqueue_build(bid)


async def worker_loop(stop: asyncio.Event) -> None:
    from app.factory.orchestrator import run_build

    n = await requeue_stale_jobs()
    if n:
        log.info("requeued %d stale job(s)", n)
    running: set[asyncio.Task] = set()
    max_conc = get_settings().max_concurrent_builds
    while not stop.is_set():
        try:
            running = {t for t in running if not t.done()}
            await expire_intake_deadlines()
            while len(running) < max_conc:
                job = await claim_job()
                if job is None:
                    break

                async def go(j=job):
                    try:
                        status = await run_build(j.build_id)
                        await finish_job(j.id, Status.COMPLETED if status != Status.FAILED else Status.FAILED)
                    except Exception as e:
                        log.exception("build %s crashed", j.build_id)
                        await finish_job(j.id, Status.FAILED, str(e)[:1000])

                running.add(asyncio.create_task(go()))
        except Exception:
            log.exception("worker loop error")
        try:
            await asyncio.wait_for(stop.wait(), timeout=2.0)
        except asyncio.TimeoutError:
            pass
    for t in running:
        t.cancel()


async def queue_position(build_id: str) -> int | None:
    async with session_scope() as s:
        job = await s.scalar(select(Job).where(Job.build_id == build_id, Job.status == Status.QUEUED).order_by(Job.id.desc()).limit(1))
        if not job:
            return None
        return int(await s.scalar(select(func.count()).select_from(Job).where(Job.status == Status.QUEUED, Job.id < job.id))) + 1
