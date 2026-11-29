from sqlalchemy import func, select

from app.db.models import Chunk, Document, Status
from app.db.session import session_scope
from app.factory.context import BuildContext, StageFailed
from app.factory.verify import find_injection
from app.ingestion.indexer import index_documents, parse_and_store


def inventory_entry(doc: Document, chunk_count: int) -> dict:
    p = doc.parsed or {}
    entry = {
        "id": doc.id,
        "filename": doc.filename,
        "title": doc.title or doc.filename,
        "type": doc.filename.rsplit(".", 1)[-1].lower(),
        "bytes": doc.size,
        "pages": doc.page_count,
        "chunks": chunk_count,
    }
    if p.get("kind") == "csv":
        entry["csv_header"] = p["header"]
        entry["csv_rows"] = len(p["rows"])
        entry["csv_sample"] = p["rows"][:3]
    else:
        headings = []
        for b in p.get("blocks", []):
            h = b.get("heading")
            if h and h not in headings:
                headings.append(h)
        entry["outline"] = headings[:15]
        first = next((b["text"] for b in p.get("blocks", []) if b.get("text")), "")
        entry["opening"] = first[:300]
    return entry


async def run(ctx: BuildContext) -> dict:
    async with session_scope() as s:
        docs = list((await s.scalars(select(Document).where(Document.build_id == ctx.build_id).order_by(Document.filename))).all())
        if not docs:
            raise StageFailed("no documents uploaded")
        for d in docs:
            if d.status != Status.COMPLETED or not d.parsed:
                await parse_and_store(s, d)
        await s.flush()
        ok = [d for d in docs if d.status == Status.COMPLETED]
        failed = [{"filename": d.filename, "error": d.error} for d in docs if d.status == Status.FAILED]
        for f in failed:
            await ctx.emit(f"Rejected {f['filename']}: {f['error']}", level="warning")
        if not ok:
            raise StageFailed("no document could be parsed: " + "; ".join(f["error"] or "" for f in failed))
        await ctx.emit(f"Parsed {len(ok)} document(s); chunking with size {ctx.default_chunking.size} tokens, overlap {ctx.default_chunking.overlap}.")
        stats = await index_documents(s, ctx.build_id, ok, ctx.default_chunking)
        counts = dict(
            (await s.execute(
                select(Chunk.document_id, func.count()).where(Chunk.build_id == ctx.build_id, Chunk.chunking_config_hash == stats["config_hash"]).group_by(Chunk.document_id)
            )).all()
        )
        inventory = [inventory_entry(d, counts.get(d.id, 0)) for d in ok]
        chunks = (await s.execute(select(Chunk.id, Chunk.document_id, Chunk.text).where(Chunk.build_id == ctx.build_id, Chunk.chunking_config_hash == stats["config_hash"]))).all()

    injections = []
    names = {d["id"]: d["title"] for d in inventory}
    for cid, did, text in chunks:
        hits = find_injection(text)
        if hits:
            injections.append({"chunk_id": cid, "document_id": did, "document": names.get(did), "matches": hits[:3]})
    if injections:
        await ctx.emit(f"Found instruction-like text in {len(injections)} chunk(s); it will be treated as data and reported as a risk.", level="warning")
    total_chunks = sum(counts.values())
    await ctx.emit(
        f"Indexed {total_chunks} chunks across {len(ok)} document(s) (dense + full-text).",
        kind="ingest", payload={"documents": len(ok), "chunks": total_chunks, "failed": len(failed)},
    )
    return {
        "documents": inventory,
        "failed": failed,
        "chunking": ctx.default_chunking.model_dump(),
        "chunking_hash": stats["config_hash"],
        "total_chunks": total_chunks,
        "injection_flags": injections,
    }
