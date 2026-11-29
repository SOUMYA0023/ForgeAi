import logging

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Chunk, Document, Status, new_id
from app.ingestion.chunking import ChunkingConfig, chunk_document, embedding_text
from app.ingestion.embedder import embed
from app.ingestion.parsers import UploadRejected, parse_document

log = logging.getLogger("forge.ingest")


async def parse_and_store(session: AsyncSession, doc: Document) -> None:
    try:
        parsed = parse_document(doc.filename, doc.data)
    except UploadRejected as e:
        doc.status = Status.FAILED
        doc.error = str(e)
        return
    except Exception as e:  # parser crash on a malformed file
        doc.status = Status.FAILED
        doc.error = f"{doc.filename}: could not parse ({type(e).__name__})"
        return
    doc.parsed = parsed
    doc.title = parsed.get("title") or doc.filename
    doc.page_count = parsed.get("page_count")
    doc.status = Status.COMPLETED


async def index_documents(session: AsyncSession, build_id: str, docs: list[Document], cfg: ChunkingConfig) -> dict:
    """Chunk + embed + index documents under a chunking config. Idempotent per (document, config)."""
    h = cfg.hash()
    stats = {"config_hash": h, "documents": 0, "chunks": 0, "reused": 0}
    for doc in docs:
        if doc.status != Status.COMPLETED or not doc.parsed:
            continue
        existing = await session.scalar(
            select(Chunk.id).where(Chunk.document_id == doc.id, Chunk.chunking_config_hash == h).limit(1)
        )
        if existing:
            stats["reused"] += 1
            continue
        drafts = chunk_document(doc.parsed, cfg)
        if not drafts:
            continue
        texts = [embedding_text(doc.title or doc.filename, d.heading, d.text) for d in drafts]
        vectors = await embed(texts)
        rows = []
        for d, vec, etext in zip(drafts, vectors, texts):
            cid = new_id()
            rows.append(
                Chunk(
                    id=cid,
                    document_id=doc.id,
                    build_id=build_id,
                    ordinal=d.ordinal,
                    text=d.text,
                    page=d.page,
                    row_start=d.row_start,
                    row_end=d.row_end,
                    heading=(d.heading or None) and d.heading[:500],
                    embedding=vec,
                    chunking_config_hash=h,
                )
            )
        session.add_all(rows)
        await session.flush()
        # Full-text vector over title + heading + text so lexical search matches document names too
        await session.execute(
            text(
                "UPDATE chunks SET tsv = to_tsvector('english', coalesce(:title,'') || ' ' || coalesce(heading,'') || ' ' || text) "
                "WHERE document_id = :doc AND chunking_config_hash = :h"
            ),
            {"title": doc.title or doc.filename, "doc": doc.id, "h": h},
        )
        stats["documents"] += 1
        stats["chunks"] += len(rows)
    return stats
