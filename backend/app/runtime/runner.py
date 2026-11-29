"""Generic agent runner: loads ANY valid AgentDefinition and runs conversational turns.

The eval engine, the CLI `forge chat` and the web playground all use this exact class,
so what is evaluated is what ships.
"""
import json
import logging
import re
import time
from dataclasses import dataclass, field

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.db.models import Document, Status
from app.db.session import session_scope
from app.ingestion.chunking import ChunkingConfig
from app.ingestion.indexer import index_documents
from app.llm.budget import BudgetExhausted
from app.llm.prompts import truncate
from app.llm.structured import StructuredOutputError, generate_structured
from app.retrieval.search import RetrievedChunk, hybrid_search
from app.runtime.definition import AgentDefinition, AgentResponse, Citation
from app.tools.base import CsvTable, ToolContext
from app.tools.registry import get_tool

log = logging.getLogger("forge.runtime")

MAX_TOOL_CALLS = 2


class _Rewrite(BaseModel):
    query: str = Field(..., min_length=2)


class _MultiQuery(BaseModel):
    queries: list[str] = Field(default_factory=list)


class _ToolDecision(BaseModel):
    tool: str = "none"
    arguments: dict = Field(default_factory=dict)


class _RawAnswer(BaseModel):
    answer: str = ""
    sources: list[str] = Field(default_factory=list)
    refused: bool = False
    refusal_reason: str | None = None
    needs_clarification: bool = False


@dataclass
class TurnResult:
    response: AgentResponse
    retrieved: list[RetrievedChunk]
    standalone_query: str
    latency_ms: int
    gated: bool = False
    dropped_citations: list[str] = field(default_factory=list)
    contract_repaired: bool = False
    contract_fallback: bool = False
    raw: str | None = None

    def to_dict(self) -> dict:
        return {
            "response": self.response.model_dump(),
            "retrieved": [c.to_dict() for c in self.retrieved],
            "standalone_query": self.standalone_query,
            "latency_ms": self.latency_ms,
            "gated": self.gated,
            "dropped_citations": self.dropped_citations,
            "contract_repaired": self.contract_repaired,
            "contract_fallback": self.contract_fallback,
        }


def render_sources(chunks: list[RetrievedChunk], max_chars: int = 1600) -> str:
    if not chunks:
        return "(no sources retrieved)"
    blocks = []
    for i, c in enumerate(chunks, start=1):
        loc = f" ({c.page_or_rows})" if c.page_or_rows else ""
        body = truncate(c.text, max_chars).replace("</source>", "</ source>")
        blocks.append(f'<source id="S{i}" document="{c.document}{loc}">\n{body}\n</source>')
    return "\n".join(blocks)


_REFUSAL_HINT = re.compile(
    r"\b(i (?:can(?:no|')t|am unable to|do not have|don't have)|not (?:covered|available|mentioned|specified|included) in|no information|outside (?:my|the) scope|unable to (?:find|answer))\b",
    re.IGNORECASE,
)


class AgentRunner:
    def __init__(self, definition: AgentDefinition, csv_tables: list[CsvTable]):
        self.definition = definition
        self.cfg = ChunkingConfig(**definition.knowledge.chunking.model_dump())
        self.cfg_hash = self.cfg.hash()
        self.allowed_tools = [t.name for t in definition.tools if get_tool(t.name)]
        self.tool_ctx = ToolContext(csv_tables=csv_tables)
        self.system_prompt = definition.system_prompt.render()

    @classmethod
    async def load(cls, definition: dict | AgentDefinition) -> "AgentRunner":
        d = definition if isinstance(definition, AgentDefinition) else AgentDefinition.model_validate(definition)
        doc_ids = d.knowledge.document_ids
        async with session_scope() as s:
            docs = list((await s.scalars(select(Document).where(Document.id.in_(doc_ids)))).all()) if doc_ids else []
            found = {doc.id for doc in docs}
            missing = [i for i in doc_ids if i not in found]
            if missing:
                raise ValueError(f"definition references unknown documents: {missing}")
            # Bind documents: index under this agent's chunking config (no-op when already indexed)
            build_id = docs[0].build_id if docs else ""
            await index_documents(s, build_id, docs, ChunkingConfig(**d.knowledge.chunking.model_dump()))
            tables = [
                CsvTable(doc.id, doc.title or doc.filename, doc.filename, doc.parsed["header"], doc.parsed["rows"])
                for doc in docs
                if doc.status == Status.COMPLETED and doc.parsed and doc.parsed.get("kind") == "csv"
            ]
        return cls(d, tables)

    async def _standalone_query(self, message: str, history: list[dict]) -> str:
        if not history:
            return message
        convo = "\n".join(f"{m['role']}: {truncate(m['content'], 400)}" for m in history[-4:])
        try:
            r, _ = await generate_structured(
                "runtime/rewrite_query", _Rewrite, temperature=0, max_tokens=120, history=convo, message=message,
                fallback=lambda: _Rewrite(query=message),
            )
            return r.query
        except StructuredOutputError:
            return message

    async def _retrieve(self, query: str) -> list[RetrievedChunk]:
        r = self.definition.retrieval
        queries = [query]
        if r.query_rewrite:
            try:
                mq, _ = await generate_structured(
                    "runtime/multi_query", _MultiQuery, temperature=0.3, max_tokens=200, question=query,
                    fallback=lambda: _MultiQuery(queries=[]),
                )
                queries += [q for q in mq.queries[:2] if isinstance(q, str) and q.strip()]
            except StructuredOutputError:
                pass
        lexical_weight = {"hybrid": r.lexical_weight, "dense": 0.0, "lexical": 3.0}[r.mode]
        async with session_scope() as s:
            return await hybrid_search(
                s, queries, self.definition.knowledge.document_ids, self.cfg_hash, top_k=r.top_k, rrf_k=r.rrf_k,
                lexical_weight=max(lexical_weight, 0.0) or 1e-6,
            )

    def _tool_menu(self) -> str:
        lines = []
        for name in self.allowed_tools:
            t = get_tool(name)
            schema = t.input_model.model_json_schema()
            props = {k: v.get("description") or v.get("type") or "" for k, v in schema.get("properties", {}).items()}
            lines.append(f"- {name}: {t.description}\n  arguments: {json.dumps(props)}")
            if name == "csv_lookup":
                for tbl in self.tool_ctx.csv_tables:
                    lines.append(f"  table '{tbl.name}' columns: {tbl.header}")
        return "\n".join(lines)

    async def _tool_step(self, query: str, chunks: list[RetrievedChunk]) -> list[dict]:
        calls: list[dict] = []
        if not self.allowed_tools:
            return calls
        for _ in range(MAX_TOOL_CALLS):
            previous = json.dumps(calls, default=str)[:2000] if calls else "none"
            decision, _meta = await generate_structured(
                "runtime/tool_decision", _ToolDecision, temperature=0, max_tokens=300,
                tools=self._tool_menu(), question=query, previous_results=previous,
                context_preview=render_sources(chunks[:3], 400),
                fallback=lambda: _ToolDecision(tool="none"),
            )
            name = (decision.tool or "none").strip()
            if name.lower() in ("none", "null", ""):
                break
            if name not in self.allowed_tools:
                # Permission boundary enforced in code, not by the prompt
                calls.append({"tool": name, "ok": False, "input": decision.arguments, "output": None, "error": "tool not permitted for this agent", "ms": 0})
                break
            result = await get_tool(name).execute(decision.arguments, self.tool_ctx)
            calls.append(result.model_dump())
            if not result.ok and self.definition.error_handling.on_tool_error == "refuse":
                break
        return calls

    def _gate_response(self) -> AgentResponse:
        if self.definition.error_handling.on_no_context == "acknowledge_gap":
            return AgentResponse(
                answer="My documents do not contain information about this, so I cannot answer it reliably.",
                refused=True, refusal_reason="no sufficiently relevant source found",
            )
        return AgentResponse(
            answer=self.definition.scope.out_of_scope_response or "I cannot answer this from my documents.",
            refused=True, refusal_reason="no sufficiently relevant source found",
        )

    async def run_turn(self, message: str, history: list[dict] | None = None) -> TurnResult:
        start = time.monotonic()
        history = history or []
        query = await self._standalone_query(message, history)
        chunks = await self._retrieve(query)
        best = max((c.dense_sim for c in chunks), default=0.0)
        below_gate = best < self.definition.retrieval.min_relevance

        tool_calls: list[dict] = []
        if self.allowed_tools:
            tool_calls = await self._tool_step(query, chunks)
        if below_gate and not any(tc.get("ok") for tc in tool_calls):
            resp = self._gate_response()
            resp.tool_calls = tool_calls
            return TurnResult(resp, chunks, query, int((time.monotonic() - start) * 1000), gated=True)

        tool_text = "\n".join(
            f"[{tc['tool']}] input={json.dumps(tc['input'], default=str)} -> "
            + (json.dumps(tc["output"], default=str)[:2500] if tc.get("ok") else f"ERROR: {tc.get('error')}")
            for tc in tool_calls
        ) or "none"
        convo = "\n".join(f"{m['role']}: {truncate(m['content'], 300)}" for m in history[-4:]) or "none"

        def fallback():
            return _RawAnswer(answer="I could not produce a reliable answer to this question.", refused=True, refusal_reason="answer generation failed")

        raw, meta = await generate_structured(
            "runtime/answer",
            _RawAnswer,
            temperature=self.definition.model.temperature,
            max_tokens=self.definition.model.max_tokens,
            system_prompt=self.system_prompt,
            sources=render_sources(chunks),
            tool_results=tool_text,
            history=convo,
            question=message if not history else f"{message}\n(standalone form: {query})",
            fallback=fallback,
        )
        citations, dropped = [], []
        labels = {f"S{i}": c for i, c in enumerate(chunks, start=1)}
        for src in raw.sources:
            key = str(src).strip().strip("[]").upper()
            if not key.startswith("S"):
                key = "S" + key
            c = labels.get(key)
            if c is None:
                dropped.append(str(src))
                continue
            if any(x.chunk_id == c.chunk_id for x in citations):
                continue
            citations.append(Citation(document=c.document, chunk_id=c.chunk_id, page_or_rows=c.page_or_rows, source=key))
        if dropped:
            log.info("dropped %d citations to non-retrieved sources: %s", len(dropped), dropped)
        resp = AgentResponse(
            answer=raw.answer.strip(),
            citations=citations,
            refused=bool(raw.refused),
            refusal_reason=raw.refusal_reason if raw.refused else None,
            needs_clarification=bool(raw.needs_clarification),
            tool_calls=tool_calls,
        )
        return TurnResult(
            resp, chunks, query, int((time.monotonic() - start) * 1000), dropped_citations=dropped,
            contract_repaired=meta.get("repaired", False), contract_fallback=meta.get("fallback", False), raw=meta.get("raw"),
        )


__all__ = ["AgentRunner", "TurnResult", "render_sources", "BudgetExhausted"]
