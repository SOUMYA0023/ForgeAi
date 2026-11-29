"""Hybrid retrieval: pgvector cosine + Postgres FTS, fused with Reciprocal Rank Fusion."""
import re
from dataclasses import asdict, dataclass

from sqlalchemy import bindparam, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Chunk, Document
from app.ingestion.embedder import embed

_STOP = set(
    "a an the of to in on for and or is are was were be been what which who whom how when where why do does did can could "
    "should would will i me my we our you your it its this that these those with by from at as about into than then there "
    "their they them please tell any all much many".split()
)


@dataclass
class RetrievedChunk:
    chunk_id: str
    document_id: str
    document: str
    filename: str
    page: int | None
    row_start: int | None
    row_end: int | None
    heading: str | None
    text: str
    dense_sim: float
    lexical_rank: float
    score: float

    @property
    def page_or_rows(self) -> str | None:
        if self.row_start is not None:
            return f"rows {self.row_start}-{self.row_end}"
        if self.page is not None:
            return f"p. {self.page}"
        return None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["page_or_rows"] = self.page_or_rows
        return d


def fts_query(query: str) -> str | None:
    words = [w.lower() for w in re.findall(r"[A-Za-z0-9]+", query)]
    words = [w for w in words if w not in _STOP and len(w) > 1]
    if not words:
        return None
    return " | ".join(dict.fromkeys(words))


def rrf_fuse(rankings: list[tuple[list[str], float]], k: int = 60) -> dict[str, float]:
    """rankings: list of (ordered ids, weight). Returns id -> fused score."""
    scores: dict[str, float] = {}
    for ids, weight in rankings:
        for rank, cid in enumerate(ids, start=1):
            scores[cid] = scores.get(cid, 0.0) + weight / (k + rank)
    return scores


async def _dense(session: AsyncSession, qvec, document_ids, cfg_hash, n):
    rows = await session.execute(
        text(
            "SELECT id, 1 - (embedding <=> CAST(:q AS vector)) AS sim FROM chunks "
            "WHERE document_id IN :docs AND chunking_config_hash = :h "
            "ORDER BY embedding <=> CAST(:q AS vector) LIMIT :n"
        ).bindparams(bindparam("docs", expanding=True)),
        {"q": str(list(qvec)), "docs": list(document_ids), "h": cfg_hash, "n": n},
    )
    return [(r[0], float(r[1])) for r in rows]


async def _lexical(session: AsyncSession, query, document_ids, cfg_hash, n):
    q = fts_query(query)
    if not q:
        return []
    rows = await session.execute(
        text(
            "SELECT id, ts_rank_cd(tsv, to_tsquery('english', :q)) AS r FROM chunks "
            "WHERE document_id IN :docs AND chunking_config_hash = :h AND tsv @@ to_tsquery('english', :q) "
            "ORDER BY r DESC LIMIT :n"
        ).bindparams(bindparam("docs", expanding=True)),
        {"q": q, "docs": list(document_ids), "h": cfg_hash, "n": n},
    )
    return [(r[0], float(r[1])) for r in rows]


async def hybrid_search(
    session: AsyncSession,
    queries: list[str] | str,
    document_ids: list[str],
    cfg_hash: str,
    top_k: int = 6,
    rrf_k: int = 60,
    lexical_weight: float = 1.0,
    candidates: int = 20,
) -> list[RetrievedChunk]:
    if isinstance(queries, str):
        queries = [queries]
    if not document_ids or not queries:
        return []
    vecs = await embed(queries)
    rankings: list[tuple[list[str], float]] = []
    dense_sims: dict[str, float] = {}
    lex_scores: dict[str, float] = {}
    for q, v in zip(queries, vecs):
        dense = await _dense(session, v, document_ids, cfg_hash, candidates)
        lex = await _lexical(session, q, document_ids, cfg_hash, candidates)
        rankings.append(([cid for cid, _ in dense], 1.0))
        rankings.append(([cid for cid, _ in lex], lexical_weight))
        for cid, s in dense:
            dense_sims[cid] = max(dense_sims.get(cid, -1.0), s)
        for cid, s in lex:
            lex_scores[cid] = max(lex_scores.get(cid, 0.0), s)
    fused = rrf_fuse(rankings, rrf_k)
    top = sorted(fused.items(), key=lambda kv: kv[1], reverse=True)[:top_k]
    if not top:
        return []
    ids = [cid for cid, _ in top]
    rows = (
        await session.execute(
            select(Chunk, Document.title, Document.filename).join(Document, Document.id == Chunk.document_id).where(Chunk.id.in_(ids))
        )
    ).all()
    by_id = {c.id: (c, title, fn) for c, title, fn in rows}
    missing_dense = [cid for cid in ids if cid not in dense_sims]
    if missing_dense:
        # Lexical-only hits: compute their cosine so relevance gating is consistent
        qv = vecs[0]
        for cid in missing_dense:
            c = by_id[cid][0]
            from app.ingestion.embedder import cosine

            dense_sims[cid] = cosine(qv, list(c.embedding))
    out = []
    for cid, score in top:
        c, title, fn = by_id[cid]
        out.append(
            RetrievedChunk(
                chunk_id=c.id,
                document_id=c.document_id,
                document=title or fn,
                filename=fn,
                page=c.page,
                row_start=c.row_start,
                row_end=c.row_end,
                heading=c.heading,
                text=c.text,
                dense_sim=round(dense_sims.get(cid, 0.0), 4),
                lexical_rank=round(lex_scores.get(cid, 0.0), 4),
                score=round(score, 5),
            )
        )
    return out
