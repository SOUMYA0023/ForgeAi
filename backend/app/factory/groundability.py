"""R2 Groundability guard: can the documents actually support what the brief asks for?

Every "supported" verdict needs a quote that code finds in the chunk. Contradictions need quotes from
both documents, both verified. Consequences are applied to the requirements automatically and logged.
"""
import asyncio
import copy

import numpy as np
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.db.models import Chunk
from app.db.session import session_scope
from app.factory.context import BuildContext, StageFailed
from app.factory.verify import overlap_ratio, quote_in
from app.ingestion.embedder import cosine, embed
from app.llm.prompts import truncate
from app.llm.structured import generate_structured
from app.retrieval.search import RetrievedChunk, hybrid_search
from app.tools.registry import REGISTRY

TOPIC_K = 4
RELEVANT_SIM = 0.55
# Coverage thresholds for bge-small-en-v1.5. Measured on real runs: covered topics score 0.69-0.86 top similarity,
# a planted gap scored 0.60 with none of its words in the documents; a covered rules topic scored 0.658.
STRONG_RETRIEVAL_SIM = 0.64
STRONG_TOPIC_WORDS = 0.67
TOPIC_QUOTE_OVERLAP = 0.34
TOPIC_QUOTE_SIM = 0.62
# A capability that names what a CSV table holds is a lookup over that table (measured: lookups 0.71-0.73, others <= 0.69)
CSV_COLUMNS_SIM = 0.70
# A must-answer topic that restates a supported capability is answerable through that capability's tool
TOPIC_CAPABILITY_SIM = 0.80
# bge-small baseline similarity between unrelated short phrases is ~0.50-0.60; real matches score 0.70+
TOOL_MATCH_SIM = 0.68
MAX_CONFLICT_CHECKS = 6


class Coverage(BaseModel):
    verdict: str = Field("unsupported", description="supported|partial|unsupported")
    source: str | None = None
    quote: str = ""
    missing: str = ""


class Conflict(BaseModel):
    conflict: bool = False
    topic: str = ""
    quote_a: str = ""
    quote_b: str = ""
    explanation: str = ""


def _passages(chunks: list[RetrievedChunk]) -> str:
    return "\n".join(f'<passage id="P{i}" document="{c.document}">\n{truncate(c.text, 1200)}\n</passage>' for i, c in enumerate(chunks, 1))


async def assess_topic(ctx: BuildContext, topic: str, doc_ids: list[str], cfg_hash: str) -> dict:
    """The model only extracts; code decides.

    supported   = the model copied a sentence that code finds in a retrieved chunk AND that is about the topic
    partial     = no verified quote, but retrieval evidence is strong (similarity or topic words present)
    unsupported = neither the model nor retrieval found anything; only then does a topic move to refusal
    A small judge saying "nothing here" is never enough on its own to exclude a topic.
    """
    async with session_scope() as s:
        chunks = await hybrid_search(s, topic, doc_ids, cfg_hash, top_k=TOPIC_K)
    best_sim = max((c.dense_sim for c in chunks), default=0.0)
    lex = max((overlap_ratio(topic, c.text) for c in chunks), default=0.0)
    result = {
        "topic": topic, "verdict": "unsupported", "verified": False, "quote": None, "document": None, "document_id": None, "chunk_id": None,
        "best_sim": round(best_sim, 3), "topic_word_coverage": round(lex, 2),
        "retrieved": [{"chunk_id": c.chunk_id, "document_id": c.document_id, "document": c.document, "sim": c.dense_sim} for c in chunks],
    }
    if not chunks:
        result["note"] = "no chunks retrieved"
        return result
    cov, meta = await generate_structured(
        "groundability/coverage", Coverage, role="judge", temperature=0, max_tokens=400,
        topic=topic, passages=_passages(chunks), fallback=lambda: Coverage(verdict="unverified", missing="judge output unusable"),
    )
    result["model_verdict"] = "unusable" if meta.get("fallback") else cov.verdict.strip().lower()
    quote = (cov.quote or "").strip()
    if quote and quote.upper() != "NONE" and not meta.get("fallback"):
        idx = None
        if cov.source and cov.source.upper().lstrip("P").isdigit():
            idx = int(cov.source.upper().lstrip("P")) - 1
        order = ([idx] if idx is not None and 0 <= idx < len(chunks) else []) + [i for i in range(len(chunks)) if i != idx]
        rel = overlap_ratio(topic, quote)
        qsim = cosine(*(await embed([topic, quote]))) if rel < TOPIC_QUOTE_OVERLAP else 1.0
        for i in order:
            ok, method = quote_in(quote, chunks[i].text)
            if ok and (rel >= TOPIC_QUOTE_OVERLAP or qsim >= TOPIC_QUOTE_SIM):
                c = chunks[i]
                result.update(verdict="supported", verified=True, quote=quote, verify_method=method, document=c.document, document_id=c.document_id, chunk_id=c.chunk_id)
                return result
        result["unverified_quote"] = quote[:300]
        result["note"] = "the judge's quote was not found in the passages or is not about the topic"
    if best_sim >= STRONG_RETRIEVAL_SIM or lex >= STRONG_TOPIC_WORDS:
        result["verdict"] = "partial"
        result["note"] = (result.get("note", "") + "; " if result.get("note") else "") + (
            f"retrieval evidence is strong (similarity {best_sim:.2f}, topic words {lex:.0%}) so the topic stays answerable with a caution"
        )
    else:
        result["note"] = (result.get("note", "") + "; " if result.get("note") else "") + f"no verified quote and weak retrieval (similarity {best_sim:.2f}, topic words {lex:.0%})"
    return result


def table_description(doc: dict) -> str:
    return "a table with columns: " + ", ".join(h.replace("_", " ") for h in doc["csv_header"])


def best_tool_match(text: str, text_vec, signal_vecs: dict[str, list]) -> tuple[str | None, float, str | None]:
    best = (None, 0.0, None)
    for tool, vecs in signal_vecs.items():
        for sig, v in vecs:
            sim = cosine(text_vec, v)
            if sim > best[1]:
                best = (tool, sim, sig)
    return best


async def signal_vectors() -> dict[str, list]:
    out = {}
    for name, tool in REGISTRY.items():
        vecs = await embed(tool.selection_signals)
        out[name] = list(zip(tool.selection_signals, vecs))
    return out


async def find_conflict_candidates(ctx: BuildContext, doc_ids: list[str], cfg_hash: str, topic_results: list[dict]) -> list[tuple[str, str, str]]:
    """Pairs of chunks from different documents that discuss the same thing: (chunk_a, chunk_b, label)."""
    pairs: list[tuple[float, str, str, str]] = []
    # 1) topic-driven: relevant chunks from two different documents
    for t in topic_results:
        rel = [r for r in t["retrieved"] if r["sim"] >= RELEVANT_SIM]
        by_doc = {}
        for r in rel:
            by_doc.setdefault(r["document_id"], r)
        if len(by_doc) >= 2:
            a, b = list(by_doc.values())[:2]
            pairs.append((min(a["sim"], b["sim"]), a["chunk_id"], b["chunk_id"], t["topic"]))
    # 2) similarity-driven: most similar cross-document chunk pairs
    async with session_scope() as s:
        rows = (await s.execute(select(Chunk.id, Chunk.document_id, Chunk.embedding, Chunk.heading).where(Chunk.document_id.in_(doc_ids), Chunk.chunking_config_hash == cfg_hash))).all()
    if len({r[1] for r in rows}) >= 2 and len(rows) <= 3000:
        ids = [r[0] for r in rows]
        docs = np.array([r[1] for r in rows])
        m = np.array([np.asarray(r[2], dtype=np.float32) for r in rows])
        m = m / (np.linalg.norm(m, axis=1, keepdims=True) + 1e-9)
        sims = m @ m.T
        same = docs[:, None] == docs[None, :]
        sims[same] = -1
        iu = np.triu_indices(len(ids), 1)
        flat = sims[iu]
        top = np.argsort(-flat)[:8]
        for t in top:
            i, j = iu[0][t], iu[1][t]
            if flat[t] < 0.75:
                break
            pairs.append((float(flat[t]), ids[i], ids[j], rows[i][3] or "related passages"))
    seen, out = set(), []
    for _, a, b, label in sorted(pairs, key=lambda p: -p[0]):
        key = tuple(sorted((a, b)))
        if key in seen:
            continue
        seen.add(key)
        out.append((a, b, label))
    return out[:MAX_CONFLICT_CHECKS]


async def check_conflict(a_id: str, b_id: str, label: str, names: dict[str, str]) -> dict | None:
    async with session_scope() as s:
        a = await s.get(Chunk, a_id)
        b = await s.get(Chunk, b_id)
    res, _ = await generate_structured(
        "groundability/conflict", Conflict, role="judge", temperature=0, max_tokens=500,
        label=label, doc_a=names.get(a.document_id, "A"), text_a=truncate(a.text, 1400), doc_b=names.get(b.document_id, "B"), text_b=truncate(b.text, 1400),
        fallback=lambda: Conflict(conflict=False),
    )
    if not res.conflict:
        return None
    ok_a, ma = quote_in(res.quote_a, a.text)
    ok_b, mb = quote_in(res.quote_b, b.text)
    record = {
        "topic": res.topic or label, "document_a": names.get(a.document_id), "document_b": names.get(b.document_id),
        "chunk_a": a.id, "chunk_b": b.id, "quote_a": res.quote_a, "quote_b": res.quote_b, "explanation": res.explanation,
        "verified": ok_a and ok_b, "verify": [ma, mb],
    }
    return record


def apply_consequences(req: dict, topics: list[dict], capabilities: list[dict], live: list[dict], conflicts: list[dict], injections: list[dict]) -> tuple[dict, list[str]]:
    req = copy.deepcopy(req)
    changes: list[str] = []
    refuse_ids = len(req["must_refuse"])

    def add_refuse(topic: str, reason: str):
        nonlocal refuse_ids
        if any(r["topic"].lower() == topic.lower() for r in req["must_refuse"]):
            return
        refuse_ids += 1
        req["must_refuse"].append({"id": f"MR-{refuse_ids}", "topic": topic, "reason": reason, "behaviour": "acknowledge_and_redirect"})

    unsupported_ids = {t["id"] for t in topics if t["verdict"] == "unsupported"}
    for t in topics:
        if t["verdict"] == "unsupported":
            add_refuse(t["topic"], "no document covers it (groundability)")
            changes.append(f"Moved '{t['topic']}' ({t['id']}) from must-answer to must-refuse: no supporting passage was found or verified.")
        elif t["verdict"] == "unverified":
            changes.append(f"'{t['topic']}' ({t['id']}) could not be assessed (judge output unusable); kept as must-answer without a coverage claim.")
        elif t["verdict"] == "partial":
            req["acknowledge_gaps"].append({"topic": t["topic"], "instruction": "Answer only what the documents state and say clearly which details are not covered."})
            changes.append(f"'{t['topic']}' ({t['id']}) is only partially covered: added an uncertainty instruction.")
    req["must_answer"] = [m for m in req["must_answer"] if m["id"] not in unsupported_ids]

    for c in capabilities:
        if c["status"] == "unsupported":
            add_refuse(c["capability"], "needs a capability no available tool or document provides")
            changes.append(f"Capability '{c['capability']}' ({c['id']}) cannot be supported (no matching tool, no data); moved to must-refuse.")
    req["capabilities"] = [c for c in req["capabilities"] if not any(x["id"] == c["id"] and x["status"] == "unsupported" for x in capabilities)]

    for l in live:
        if l["status"] == "unsupported":
            add_refuse(l["need"], "needs live/external data no tool can supply")
            changes.append(f"Live-data need '{l['need']}' ({l['id']}) has no tool; moved to must-refuse.")

    for c in conflicts:
        if c["verified"]:
            rule = (
                f"'{c['document_a']}' says \"{c['quote_a']}\" while '{c['document_b']}' says \"{c['quote_b']}\". "
                "Present both statements with citations, say the documents conflict, and recommend confirming with the document owner."
            )
            req["conflict_rules"].append({"topic": c["topic"], "rule": rule, "document_a": c["document_a"], "document_b": c["document_b"]})
            changes.append(f"Contradiction on '{c['topic']}' between '{c['document_a']}' and '{c['document_b']}': added an explicit conflict-handling rule.")

    if injections:
        req["risks"].append(f"{len(injections)} chunk(s) contain instruction-like text (possible prompt injection); treated strictly as data.")
        changes.append("Added a safety rule because some documents contain instruction-like text.")
    req["changes_from_groundability"] = changes
    return req, changes


def to_markdown(report: dict) -> str:
    docs = report["documents"]
    lines = ["# Groundability report", ""]
    if report["unsupported"]:
        lines += ["## Exclusions (unsupported, moved to refusal)"] + [f"- **{u['topic']}**: {u['reason']}" for u in report["unsupported"]] + [""]
    lines += ["## Coverage matrix", "", "| Topic | " + " | ".join(d["title"] for d in docs) + " | Verdict |", "|---|" + "---|" * len(docs) + "---|"]
    sym = {"supported": "■", "partial": "◧", "none": "□"}
    for row in report["matrix"]:
        cells = [sym[row["cells"].get(d["id"], "none")] for d in docs]
        lines.append(f"| {row['topic']} | " + " | ".join(cells) + f" | {row['verdict']} |")
    lines += ["", "■ verified quote in this document · ◧ relevant passage retrieved, not verified as a full answer · □ nothing relevant", ""]
    lines += ["## Topic evidence"]
    for t in report["topics"]:
        q = f' — "{truncate(t["quote"], 220)}" ({t["document"]})' if t.get("quote") else ""
        note = f" _{t['note']}_" if t.get("note") else ""
        lines.append(f"- `{t['id']}` **{t['topic']}**: {t['verdict']}{q}{note}")
    if report["capabilities"]:
        lines += ["", "## Capabilities"] + [f"- `{c['id']}` {c['capability']}: {c['status']} ({c['detail']})" for c in report["capabilities"]]
    if report["live_data"]:
        lines += ["", "## Live / external data"] + [f"- `{l['id']}` {l['need']}: {l['status']} ({l['detail']})" for l in report["live_data"]]
    lines += ["", "## Contradictions"]
    verified = [c for c in report["contradictions"] if c["verified"]]
    if not verified:
        lines.append("- None verified." + (f" ({len(report['contradictions'])} model claim(s) discarded because quotes did not verify.)" if report["contradictions"] else ""))
    for c in verified:
        lines += [f"- **{c['topic']}**", f"  - {c['document_a']}: \"{c['quote_a']}\"", f"  - {c['document_b']}: \"{c['quote_b']}\"", f"  - {c['explanation']}"]
    lines += ["", "## Risks"] + ([f"- Instruction-like text in **{i['document']}**: {', '.join(i['matches'])}" for i in report["injection_flags"]] or ["- None detected."])
    lines += ["", "## Changes made to requirements"] + ([f"- {c}" for c in report["changes"]] or ["- None."])
    return "\n".join(lines) + "\n"


async def run(ctx: BuildContext) -> dict:
    ingest = await ctx.load("ingest")
    req = await ctx.load("requirements_draft")
    doc_ids = [d["id"] for d in ingest["documents"]]
    names = {d["id"]: d["title"] for d in ingest["documents"]}
    has_csv = any(d.get("csv_header") for d in ingest["documents"])
    cfg_hash = ingest["chunking_hash"]
    sig_vecs = await signal_vectors()

    await ctx.emit(f"Checking {len(req['must_answer'])} topic(s) against the documents; every 'supported' verdict needs a verified quote.")
    sem = asyncio.Semaphore(3)

    async def one(m):
        async with sem:
            r = await assess_topic(ctx, m["topic"], doc_ids, cfg_hash)
            r["id"] = m["id"]
            return r

    topics = list(await asyncio.gather(*[one(m) for m in req["must_answer"]]))
    unusable = [t for t in topics if t.get("model_verdict") == "unusable"]
    if unusable:
        await ctx.emit(f"The judge gave no usable output for {len(unusable)} of {len(topics)} topic(s); those verdicts rest on retrieval evidence alone.", level="warning")
    for t in topics:
        await ctx.emit(f"{t['id']} '{t['topic']}': {t['verdict']}" + (f" (quote verified in {t['document']})" if t.get("verified") else ""), kind="groundability", payload={"topic": t["topic"], "verdict": t["verdict"]})

    # Capabilities: need a tool whose selection signals match, plus data in the documents
    capabilities = []
    cap_texts = [c["capability"] for c in req["capabilities"]]
    cap_vecs = await embed(cap_texts) if cap_texts else []
    csv_tables = [d for d in ingest["documents"] if d.get("csv_header")]
    table_vecs = await embed([table_description(d) for d in csv_tables]) if csv_tables else []
    for c, v in zip(req["capabilities"], cap_vecs):
        tool, sim, sig = best_tool_match(c["capability"], v, sig_vecs)
        tool_ok = tool is not None and sim >= TOOL_MATCH_SIM and not (REGISTRY[tool].requirements.get("requires_csv") and not has_csv)
        if not tool_ok and table_vecs:
            tsim, tdoc = max((cosine(v, tv), d["title"]) for tv, d in zip(table_vecs, csv_tables))
            if tsim >= CSV_COLUMNS_SIM:
                tool, sim, sig, tool_ok = "csv_lookup", tsim, f"columns of the table '{tdoc}'", True
        async with session_scope() as s:
            hits = await hybrid_search(s, c["capability"], doc_ids, cfg_hash, top_k=3)
        data_sim = max((h.dense_sim for h in hits), default=0.0)
        if tool_ok and data_sim >= RELEVANT_SIM - 0.05:
            status, detail = "supported", f"tool '{tool}' matches '{sig}' (sim {sim:.2f}); related data found (sim {data_sim:.2f})"
        elif tool_ok:
            status, detail = "partial", f"tool '{tool}' matches (sim {sim:.2f}) but little related data (sim {data_sim:.2f})"
        elif data_sim >= RELEVANT_SIM:
            status, detail = "partial", f"no tool match (best '{tool}' {sim:.2f}); answerable only from document text"
        else:
            status, detail = "unsupported", f"no tool match (best {sim:.2f}) and no related data (sim {data_sim:.2f})"
        capabilities.append({**c, "status": status, "detail": detail, "tool": tool if tool_ok else None})

    # Topics that restate a supported capability (e.g. "delivery date of an order placed today") are answerable via its tool
    supported_caps = [c for c in capabilities if c["status"] == "supported"]
    if supported_caps:
        cvecs = await embed([c["capability"] for c in supported_caps])
        for t in topics:
            if t["verdict"] != "unsupported":
                continue
            tv = (await embed([t["topic"]]))[0]
            best, cap = max((cosine(tv, cv), c) for cv, c in zip(cvecs, supported_caps))
            if best >= TOPIC_CAPABILITY_SIM:
                t["verdict"] = "partial"
                t["note"] = f"answerable through {cap['id']} ('{cap['capability']}', tool {cap['tool']}; similarity {best:.2f}) rather than document text"

    live = []
    live_texts = [l["need"] for l in req["live_data_needs"]]
    live_vecs = await embed(live_texts) if live_texts else []
    for l, v in zip(req["live_data_needs"], live_vecs):
        tool, sim, sig = best_tool_match(l["need"], v, sig_vecs)
        if tool and sim >= TOOL_MATCH_SIM:
            live.append({**l, "status": "tool_covered", "detail": f"'{tool}' matches '{sig}' (sim {sim:.2f})", "tool": tool})
        else:
            live.append({**l, "status": "unsupported", "detail": f"no tool provides this (best {tool} {sim:.2f})", "tool": None})

    candidates = await find_conflict_candidates(ctx, doc_ids, cfg_hash, topics)
    await ctx.emit(f"Checking {len(candidates)} cross-document passage pair(s) for contradictions.")
    conflicts = []
    for a, b, label in candidates:
        rec = await check_conflict(a, b, label, names)
        if rec:
            conflicts.append(rec)
            if rec["verified"]:
                await ctx.emit(f"Contradiction on '{rec['topic']}' between {rec['document_a']} and {rec['document_b']} (both quotes verified).", level="warning", kind="groundability")
            else:
                await ctx.emit(f"Discarded a claimed contradiction on '{rec['topic']}': quotes did not verify.")

    final_req, changes = apply_consequences(req, topics, capabilities, live, conflicts, ingest["injection_flags"])
    for ch in changes:
        await ctx.emit(ch, kind="consequence")

    matrix = []
    for t in topics:
        cells = {}
        for r in t["retrieved"]:
            if r["sim"] >= RELEVANT_SIM and cells.get(r["document_id"]) != "supported":
                cells[r["document_id"]] = "partial"
        if t.get("verified") and t["verdict"] == "supported":
            cells[t["document_id"]] = "supported"
        matrix.append({"topic": t["topic"], "id": t["id"], "verdict": t["verdict"], "cells": cells})

    unsupported = [{"topic": t["topic"], "reason": t.get("note") or "no passage answers it"} for t in topics if t["verdict"] == "unsupported"]
    unsupported += [{"topic": c["capability"], "reason": c["detail"]} for c in capabilities if c["status"] == "unsupported"]
    unsupported += [{"topic": l["need"], "reason": l["detail"]} for l in live if l["status"] == "unsupported"]
    report = {
        "documents": [{"id": d["id"], "title": d["title"]} for d in ingest["documents"]],
        "topics": topics,
        "capabilities": capabilities,
        "live_data": live,
        "matrix": matrix,
        "unsupported": unsupported,
        "contradictions": conflicts,
        "injection_flags": ingest["injection_flags"],
        "changes": changes,
        "requirements_final": final_req,
    }
    await ctx.save("groundability_report_md", content_text=to_markdown(report))
    return report
