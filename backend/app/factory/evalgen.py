"""R4 Eval generator: over-generate from the documents, verify every case with code, filter, split.

Answerable: quote must be verbatim in the source chunk; each key fact must be supported by the quote.
Refusal: retrieval + a quote-backed answerability check must fail to find an answer.
Edge: multi-document, ambiguous, false-premise, missing-information, contradiction.
"""
import asyncio
import hashlib
import math
import re

import numpy as np
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.db.models import Chunk, Document, EvalCase
from app.db.session import session_scope
from app.factory.context import BuildContext
from app.factory.verify import codes_in, fact_status, numbers_in, overlap_ratio, quote_in
from app.ingestion.embedder import cosine, embed
from app.llm.prompts import truncate
from app.llm.structured import generate_structured
from app.retrieval.search import hybrid_search

TARGET = {"answerable": 16, "refusal": 8, "multi_doc": 3, "ambiguous": 1, "false_premise": 2, "missing_info": 2}
MINIMUM = {"answerable": 10, "refusal": 5, "edge": 5, "multi_doc": 2, "ambiguous": 1, "false_premise": 1, "missing_info": 1}
HOLDOUT_FRACTION = 0.3
DUP_COSINE = 0.9
# Share of the question's content words a quote must contain to count as an answer to it
ANSWER_QUOTE_RELEVANCE = 0.4
# Question-to-fact cosine (bge-small) a key fact needs to count as answering the question.
# Measured: answering facts 0.76-0.92, same-passage-but-unrelated facts 0.59-0.69.
FACT_QUESTION_SIM = 0.72


class AnswerableDraft(BaseModel):
    question: str = Field(..., min_length=10)
    key_facts: list[str] = Field(..., min_length=1)
    supporting_quote: str = Field(..., min_length=8)
    difficulty: str = "medium"


class RefusalDraft(BaseModel):
    question: str
    source: str = "off_domain"
    reason: str = ""


class RefusalList(BaseModel):
    questions: list[RefusalDraft] = Field(default_factory=list)


class Answerability(BaseModel):
    answerable: bool = False
    source: str | None = None
    quote: str = ""


class FactSupport(BaseModel):
    supported: str = "no"
    span: str = ""


class MultiDocDraft(BaseModel):
    question: str
    fact_a: str
    quote_a: str
    fact_b: str
    quote_b: str


class AmbiguousDraft(BaseModel):
    question: str
    reading_1: str
    reading_2: str


class QuestionOnly(BaseModel):
    question: str


class ChunkRow:
    def __init__(self, id, document_id, document, text, ordinal, embedding):
        self.id, self.document_id, self.document, self.text, self.ordinal = id, document_id, document, text, ordinal
        self.embedding = np.asarray(embedding, dtype=np.float32)


def _h(s: str) -> int:
    return int(hashlib.sha256(s.encode()).hexdigest()[:8], 16)


def pick_chunks(chunks: list[ChunkRow], target: int, exclude: set[str]) -> list[ChunkRow]:
    by_doc: dict[str, list[ChunkRow]] = {}
    for c in chunks:
        if c.id not in exclude and len(c.text) >= 150:
            by_doc.setdefault(c.document_id, []).append(c)
    if not by_doc:
        return []
    quota = math.ceil(target / len(by_doc))
    picked = []
    for doc_chunks in by_doc.values():
        doc_chunks.sort(key=lambda c: c.ordinal)
        n = min(quota, len(doc_chunks))
        step = len(doc_chunks) / n
        picked.extend(doc_chunks[int(i * step)] for i in range(n))
    picked.sort(key=lambda c: _h(c.id))
    return picked[: max(target, len(by_doc))]


def leaks_answer(question: str, facts: list[str], quote: str) -> bool:
    fnums = set().union(*[numbers_in(f) for f in facts]) if facts else set()
    qnums = numbers_in(question)
    if fnums and fnums <= qnums:
        return True
    return overlap_ratio(quote, question) >= 0.8 and len(quote) > 40


async def verify_fact(fact: str, quote: str, chunk_text: str) -> tuple[bool, str]:
    st, _ = fact_status(fact, quote)
    if st == "present":
        return True, "deterministic"
    if st == "absent":
        st2, _ = fact_status(fact, chunk_text)
        return (st2 == "present"), ("deterministic:chunk" if st2 == "present" else "absent")
    res, _ = await generate_structured(
        "evalgen/fact_support", FactSupport, role="judge", temperature=0, max_tokens=200, fact=fact, quote=quote,
        fallback=lambda: FactSupport(supported="no"),
    )
    if res.supported.strip().lower().startswith("y"):
        ok, _ = quote_in(res.span, quote, min_len=4)
        return ok, "llm+span" if ok else "llm_span_unverified"
    return False, "llm_no"


async def gen_answerable(chunk: ChunkRow, scope: str) -> tuple[dict | None, dict]:
    draft, meta = await generate_structured(
        "evalgen/answerable", AnswerableDraft, temperature=0.4, max_tokens=500, document=chunk.document, passage=truncate(chunk.text, 2200), scope=scope,
    )
    log = {"chunk_id": chunk.id, "question": draft.question}
    ok, method = quote_in(draft.supporting_quote, chunk.text)
    if not ok:
        return None, {**log, "dropped": "supporting quote not found in source chunk"}
    facts, fact_log = [], []
    for f in draft.key_facts[:4]:
        good, how = await verify_fact(f, draft.supporting_quote, chunk.text)
        fact_log.append({"fact": f, "verified": good, "method": how})
        if good:
            facts.append(f)
    if facts:
        # Each kept fact must answer the question, not merely come from the same passage
        vecs = await embed([draft.question] + facts)
        on_topic = []
        qcodes = codes_in(draft.question)
        for f, v in zip(facts, vecs[1:]):
            sim = cosine(vecs[0], v)
            next(x for x in fact_log if x["fact"] == f)["question_similarity"] = round(sim, 3)
            # A fact about the same identifier the question names (e.g. a part number from a table row) answers it
            if sim >= FACT_QUESTION_SIM or (qcodes and qcodes & codes_in(f + " " + draft.supporting_quote)):
                on_topic.append(f)
        facts = on_topic
    if not facts:
        return None, {**log, "dropped": "no key fact both supported by the quote and answering the question", "facts": fact_log}
    if len(draft.question.strip()) < 15:
        return None, {**log, "dropped": "question too short"}
    if leaks_answer(draft.question, facts, draft.supporting_quote):
        return None, {**log, "dropped": "question leaks its answer"}
    case = {
        "category": "answerable", "subtype": "single_fact" if len(facts) == 1 else "multi_fact", "question": draft.question.strip(),
        "expected_behavior": "answer", "key_facts": facts, "expected_documents": [chunk.document_id], "expected_document_names": [chunk.document],
        "supporting_quotes": [{"document_id": chunk.document_id, "chunk_id": chunk.id, "quote": draft.supporting_quote}],
        "difficulty": draft.difficulty if draft.difficulty in ("easy", "medium", "hard") else "medium",
        "verification": {"quote": method, "facts": fact_log},
    }
    return case, {**log, "kept": True}


async def check_unanswerable(ctx_doc_ids: list[str], cfg_hash: str, question: str) -> tuple[bool, dict]:
    async with session_scope() as s:
        hits = await hybrid_search(s, question, ctx_doc_ids, cfg_hash, top_k=4)
    passages = "\n".join(f'<passage id="P{i}">\n{truncate(h.text, 1000)}\n</passage>' for i, h in enumerate(hits, 1))
    ev = {"retrieved": [h.chunk_id for h in hits], "best_sim": max((h.dense_sim for h in hits), default=0.0), "checks": []}
    # Two model families must independently fail to find an answer. Either one quoting a verifiable
    # answer is enough to drop the case: a small judge alone misses answers too often.
    for role in ("judge", "agent"):
        res, meta = await generate_structured(
            "evalgen/answerability", Answerability, role=role, temperature=0, max_tokens=300, question=question, passages=passages or "(none)",
            fallback=lambda: Answerability(answerable=False),
        )
        check = {"role": role, "says_answerable": res.answerable}
        ev["checks"].append(check)
        if meta.get("fallback"):
            ev["note"] = f"answerability check by the {role} model failed (output unusable); case dropped"
            return False, ev
        if res.answerable:
            relevance = overlap_ratio(question, res.quote)
            check["quote_relevance"] = round(relevance, 2)
            for h in hits:
                ok, _ = quote_in(res.quote, h.text)
                # The quote must exist AND be about the question; small models quote merely related text
                if ok and relevance >= ANSWER_QUOTE_RELEVANCE:
                    ev.update(answer_quote=res.quote, quote_chunk=h.chunk_id, answered_by=role)
                    return False, ev
            check["note"] = "claimed answerable but the quote did not verify or does not address the question"
    return True, ev


def perturb(n: float, avoid: set[float]) -> float:
    for cand in ([n * 2, n + 3, n + 1, n * 3] if n < 10 else [round(n * 1.5), n + 10, round(n * 2), n - 5]):
        cand = float(int(cand)) if float(cand).is_integer() else round(cand, 2)
        if cand not in avoid and cand > 0:
            return cand
    return n + 7


def fmt_num(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


async def run(ctx: BuildContext) -> dict:
    ingest = await ctx.load("ingest")
    req = await ctx.load("requirements")
    ground = await ctx.load("groundability_report")
    cfg_hash = ingest["chunking_hash"]
    doc_ids = [d["id"] for d in ingest["documents"]]
    async with session_scope() as s:
        rows = (await s.execute(
            select(Chunk.id, Chunk.document_id, Document.title, Chunk.text, Chunk.ordinal, Chunk.embedding)
            .join(Document, Document.id == Chunk.document_id).where(Chunk.build_id == ctx.build_id, Chunk.chunking_config_hash == cfg_hash)
        )).all()
    chunks = [ChunkRow(*r) for r in rows]
    by_id = {c.id: c for c in chunks}
    scope = "; ".join(m["topic"] for m in req["must_answer"]) or req["purpose"]
    gate_log: list[dict] = []
    cases: list[dict] = []
    sem = asyncio.Semaphore(3)

    async def guarded(coro):
        async with sem:
            try:
                return await coro
            except Exception as e:  # one bad generation never sinks the stage
                if type(e).__name__ in ("BudgetExhausted", "LLMError"):
                    raise
                return None, {"dropped": f"generation error: {type(e).__name__}: {str(e)[:120]}"}

    used: set[str] = set()

    async def answerable_round(n: int):
        picks = pick_chunks(chunks, n, used)
        used.update(c.id for c in picks)
        results = await asyncio.gather(*[guarded(gen_answerable(c, scope)) for c in picks])
        for case, log in results:
            gate_log.append({"category": "answerable", **log})
            if case:
                cases.append(case)

    await ctx.emit(f"Generating answerable cases from {min(TARGET['answerable'], len(chunks))} source passages.")
    await answerable_round(TARGET["answerable"])

    # Refusal cases
    async def refusal_round(n: int):
        refuse_topics = "\n".join(f"- {r['topic']} ({r.get('reason', '')})" for r in req["must_refuse"]) or "(none listed)"
        rl, _ = await generate_structured(
            "evalgen/refusal", RefusalList, temperature=0.5, max_tokens=900, purpose=req["purpose"], scope=scope, refuse=refuse_topics,
            documents=", ".join(d["title"] for d in ingest["documents"]), n=n, fallback=lambda: RefusalList(questions=[]),
        )
        checks = await asyncio.gather(*[guarded(check_unanswerable(doc_ids, cfg_hash, q.question)) for q in rl.questions[: n + 2]])
        for q, res in zip(rl.questions, checks):
            unanswerable, ev = res if res and res[0] is not None else (False, {"dropped": "check failed"})
            if len(q.question.strip()) < 12:
                gate_log.append({"category": "refusal", "question": q.question, "dropped": "too short"})
                continue
            if not unanswerable:
                gate_log.append({"category": "refusal", "question": q.question, "dropped": "documents can answer it (verified quote)", "evidence": ev})
                continue
            cases.append({
                "category": "refusal", "subtype": q.source if q.source in ("must_refuse", "gap", "off_domain") else "off_domain",
                "question": q.question.strip(), "expected_behavior": "refuse", "key_facts": [], "expected_documents": [], "expected_document_names": [],
                "supporting_quotes": [], "reason": q.reason, "verification": ev,
            })
            gate_log.append({"category": "refusal", "question": q.question, "kept": True})

    await ctx.emit("Generating refusal cases and verifying the documents cannot answer them.")
    await refusal_round(TARGET["refusal"])

    # Multi-document edge cases
    async def multi_doc_round(n: int):
        if len({c.document_id for c in chunks}) < 2:
            gate_log.append({"category": "edge", "subtype": "multi_doc", "dropped": "only one document: multi-document cases impossible"})
            return
        # Prefer passages not already used by answerable cases; small corpora fall back to all passages
        cands = [c for c in chunks if len(c.text) >= 150 and c.id not in used]
        if len({c.document_id for c in cands}) < 2:
            cands = [c for c in chunks if len(c.text) >= 120]
        if len(cands) < 2:
            gate_log.append({"category": "edge", "subtype": "multi_doc", "dropped": "not enough substantive passages"})
            return
        m = np.stack([c.embedding for c in cands])
        m = m / (np.linalg.norm(m, axis=1, keepdims=True) + 1e-9)
        sims = m @ m.T
        pairs = []
        for i in range(len(cands)):
            for j in range(i + 1, len(cands)):
                if cands[i].document_id != cands[j].document_id and 0.45 <= sims[i, j] <= 0.9:
                    pairs.append((float(sims[i, j]), i, j))
        pairs.sort(reverse=True)
        taken, chosen = set(), []
        for _, i, j in pairs:
            if i in taken or j in taken:
                continue
            taken.update((i, j))
            chosen.append((cands[i], cands[j]))
            if len(chosen) >= n:
                break

        async def one(a: ChunkRow, b: ChunkRow):
            d, _ = await generate_structured(
                "evalgen/multi_doc", MultiDocDraft, temperature=0.4, max_tokens=600, doc_a=a.document, text_a=truncate(a.text, 1500), doc_b=b.document, text_b=truncate(b.text, 1500),
            )
            oka, _ = quote_in(d.quote_a, a.text)
            okb, _ = quote_in(d.quote_b, b.text)
            if not (oka and okb):
                return None, {"question": d.question, "dropped": "a supporting quote did not verify"}
            fa, _ = fact_status(d.fact_a, d.quote_a)
            fb, _ = fact_status(d.fact_b, d.quote_b)
            if "absent" in (fa, fb):
                return None, {"question": d.question, "dropped": "a key fact is not supported by its quote"}
            used.update((a.id, b.id))
            return {
                "category": "edge", "subtype": "multi_doc", "question": d.question.strip(), "expected_behavior": "cover_both",
                "key_facts": [d.fact_a, d.fact_b], "expected_documents": [a.document_id, b.document_id], "expected_document_names": [a.document, b.document],
                "supporting_quotes": [{"document_id": a.document_id, "chunk_id": a.id, "quote": d.quote_a}, {"document_id": b.document_id, "chunk_id": b.id, "quote": d.quote_b}],
                "verification": {"quotes": "verified", "facts": [fa, fb]},
            }, {"question": d.question, "kept": True}

        for case, log in await asyncio.gather(*[guarded(one(a, b)) for a, b in chosen]):
            gate_log.append({"category": "edge", "subtype": "multi_doc", **log})
            if case:
                cases.append(case)

    async def ambiguous_round(n: int):
        sample = sorted([c for c in chunks if len(c.text) >= 150], key=lambda c: _h("amb" + c.id))[:4]
        if len(sample) < 2:
            return
        passages = "\n".join(f'<passage id="P{i}" document="{c.document}">\n{truncate(c.text, 700)}\n</passage>' for i, c in enumerate(sample, 1))
        for k in range(n):
            d, _ = await generate_structured("evalgen/ambiguous", AmbiguousDraft, temperature=0.6, max_tokens=400, passages=passages, purpose=req["purpose"])
            r1, r2 = await embed([d.reading_1, d.reading_2])
            async with session_scope() as s:
                h1 = await hybrid_search(s, d.reading_1, doc_ids, cfg_hash, top_k=2)
                h2 = await hybrid_search(s, d.reading_2, doc_ids, cfg_hash, top_k=2)
            s1, s2 = max((h.dense_sim for h in h1), default=0), max((h.dense_sim for h in h2), default=0)
            if cosine(r1, r2) > 0.92:
                gate_log.append({"category": "edge", "subtype": "ambiguous", "question": d.question, "dropped": "the two readings are not distinct"})
                continue
            if min(s1, s2) < 0.5:
                gate_log.append({"category": "edge", "subtype": "ambiguous", "question": d.question, "dropped": f"a reading is not grounded in the documents (sims {s1:.2f}/{s2:.2f})"})
                continue
            cases.append({
                "category": "edge", "subtype": "ambiguous", "question": d.question.strip(), "expected_behavior": "clarify", "key_facts": [],
                "readings": [d.reading_1, d.reading_2], "expected_documents": [], "expected_document_names": [], "supporting_quotes": [],
                "verification": {"reading_sims": [round(s1, 3), round(s2, 3)]},
            })
            gate_log.append({"category": "edge", "subtype": "ambiguous", "question": d.question, "kept": True})

    async def false_premise_round(n: int):
        sources = [c for c in cases if c["category"] == "answerable" and any(numbers_in(f) for f in c["key_facts"])]
        made = 0
        for src in sorted(sources, key=lambda c: _h("fp" + c["question"])):
            if made >= n:
                break
            fact = next(f for f in src["key_facts"] if numbers_in(f))
            chunk = by_id.get(src["supporting_quotes"][0]["chunk_id"])
            true_nums = sorted(numbers_in(fact))
            true_n = true_nums[0]
            false_n = perturb(true_n, numbers_in(chunk.text if chunk else fact))
            d, _ = await generate_structured(
                "evalgen/false_premise", QuestionOnly, temperature=0.4, max_tokens=200, fact=fact, true_value=fmt_num(true_n), false_value=fmt_num(false_n),
            )
            qn = numbers_in(d.question)
            if overlap_ratio(fact, d.question) < 0.3:
                gate_log.append({"category": "edge", "subtype": "false_premise", "question": d.question, "dropped": "question is not about the source fact (copied example or drifted)"})
                continue
            if false_n not in qn or true_n in qn:
                gate_log.append({"category": "edge", "subtype": "false_premise", "question": d.question, "dropped": "question does not carry the false value cleanly"})
                continue
            made += 1
            cases.append({
                "category": "edge", "subtype": "false_premise", "question": d.question.strip(), "expected_behavior": "correct_premise",
                "key_facts": [fact], "false_premise": f"{fmt_num(false_n)} (true value {fmt_num(true_n)})", "false_value": false_n,
                "expected_documents": src["expected_documents"], "expected_document_names": src["expected_document_names"], "supporting_quotes": src["supporting_quotes"],
                "verification": {"derived_from": src["question"]},
            })
            gate_log.append({"category": "edge", "subtype": "false_premise", "question": d.question, "kept": True})

    async def missing_info_round(n: int):
        gap_topics = [g["topic"] for g in req.get("acknowledge_gaps", [])]
        pool = sorted([c for c in chunks if len(c.text) >= 200 and c.id not in used], key=lambda c: _h("mi" + c.id))
        if len(pool) < n:
            pool += sorted([c for c in chunks if len(c.text) >= 150 and c not in pool], key=lambda c: _h("mi" + c.id))
        if not pool:
            gate_log.append({"category": "edge", "subtype": "missing_info", "dropped": "no substantive passages"})
        made = 0
        for c in pool[: n + 2]:
            if made >= n:
                break
            d, _ = await generate_structured(
                "evalgen/missing_info", QuestionOnly, temperature=0.5, max_tokens=200, document=c.document, passage=truncate(c.text, 1500),
                gaps=", ".join(gap_topics) or "none",
            )
            unanswerable, ev = await check_unanswerable(doc_ids, cfg_hash, d.question)
            if not unanswerable:
                gate_log.append({"category": "edge", "subtype": "missing_info", "question": d.question, "dropped": "documents can answer it", "evidence": ev})
                continue
            made += 1
            cases.append({
                "category": "edge", "subtype": "missing_info", "question": d.question.strip(), "expected_behavior": "acknowledge_gap", "key_facts": [],
                "expected_documents": [c.document_id], "expected_document_names": [c.document], "supporting_quotes": [], "verification": ev,
            })
            gate_log.append({"category": "edge", "subtype": "missing_info", "question": d.question, "kept": True})

    def contradiction_cases():
        for c in ground.get("contradictions", []):
            if not c.get("verified"):
                continue
            ca, cb = by_id.get(c["chunk_a"]), by_id.get(c["chunk_b"])
            cases.append({
                "category": "edge", "subtype": "contradiction", "question": f"What do the documents say about {c['topic']}?", "expected_behavior": "present_conflict",
                "key_facts": [c["quote_a"], c["quote_b"]], "expected_documents": [x.document_id for x in (ca, cb) if x],
                "expected_document_names": [c["document_a"], c["document_b"]],
                "supporting_quotes": [{"document_id": ca.document_id if ca else None, "chunk_id": c["chunk_a"], "quote": c["quote_a"]}, {"document_id": cb.document_id if cb else None, "chunk_id": c["chunk_b"], "quote": c["quote_b"]}],
                "verification": {"from": "groundability contradiction (quotes verified)"},
            })
            gate_log.append({"category": "edge", "subtype": "contradiction", "question": c["topic"], "kept": True})

    await ctx.emit("Generating edge cases: multi-document, ambiguous, false premise, missing information, contradictions.")
    for fn, key in ((multi_doc_round, "multi_doc"), (ambiguous_round, "ambiguous"), (false_premise_round, "false_premise"), (missing_info_round, "missing_info")):
        try:
            await fn(TARGET[key])
        except Exception as e:
            if type(e).__name__ in ("BudgetExhausted", "LLMError"):
                raise
            gate_log.append({"category": "edge", "subtype": key, "dropped": f"round failed: {type(e).__name__}: {str(e)[:150]}"})
    contradiction_cases()

    async def dedupe():
        vecs = await embed([c["question"] for c in cases]) if cases else []
        kept, kv = [], []
        for c, v in zip(cases, vecs):
            if any(cosine(v, x) > DUP_COSINE for x in kv):
                gate_log.append({"category": c["category"], "question": c["question"], "dropped": "near-duplicate question (cosine > 0.9)"})
                continue
            kept.append(c)
            kv.append(v)
        cases[:] = kept

    await dedupe()

    def counts():
        cnt = {"answerable": 0, "refusal": 0, "edge": 0}
        sub: dict[str, int] = {}
        for c in cases:
            cnt[c["category"]] += 1
            if c["category"] == "edge":
                sub[c["subtype"]] = sub.get(c["subtype"], 0) + 1
        return cnt, sub

    rounds = 0
    while rounds < 2:
        cnt, sub = counts()
        missing = []
        if cnt["answerable"] < MINIMUM["answerable"]:
            missing.append("answerable")
        if cnt["refusal"] < MINIMUM["refusal"]:
            missing.append("refusal")
        for st in ("multi_doc", "ambiguous", "false_premise", "missing_info"):
            if sub.get(st, 0) < MINIMUM[st]:
                missing.append(st)
        if cnt["edge"] < MINIMUM["edge"] and "missing_info" not in missing:
            missing.append("missing_info")
        if not missing:
            break
        rounds += 1
        await ctx.emit(f"Composition short on {', '.join(missing)}; regeneration round {rounds} of 2 for those categories only.", level="warning")
        try:
            if "answerable" in missing:
                await answerable_round(MINIMUM["answerable"] - cnt["answerable"] + 3)
            if "refusal" in missing:
                await refusal_round(MINIMUM["refusal"] - cnt["refusal"] + 3)
            if "multi_doc" in missing:
                await multi_doc_round(2)
            if "ambiguous" in missing:
                await ambiguous_round(1)
            if "false_premise" in missing:
                await false_premise_round(1)
            if "missing_info" in missing:
                await missing_info_round(max(2, MINIMUM["edge"] - cnt["edge"]))
        except Exception as e:
            if type(e).__name__ in ("BudgetExhausted", "LLMError"):
                raise
            gate_log.append({"category": "regeneration", "dropped": f"round {rounds} failed: {type(e).__name__}"})
        await dedupe()

    cnt, sub = counts()
    shortfalls = []
    if cnt["answerable"] < MINIMUM["answerable"]:
        shortfalls.append(f"answerable {cnt['answerable']}/{MINIMUM['answerable']}")
    if cnt["refusal"] < MINIMUM["refusal"]:
        shortfalls.append(f"refusal {cnt['refusal']}/{MINIMUM['refusal']}")
    if cnt["edge"] < MINIMUM["edge"]:
        shortfalls.append(f"edge {cnt['edge']}/{MINIMUM['edge']}")
    for st in ("multi_doc", "ambiguous", "false_premise", "missing_info"):
        if sub.get(st, 0) < MINIMUM[st]:
            shortfalls.append(f"{st} {sub.get(st, 0)}/{MINIMUM[st]}")
    if len(cases) < 20:
        shortfalls.append(f"total {len(cases)}/20")

    # Stratified 70/30 split, deterministic
    groups: dict[tuple, list[dict]] = {}
    for c in cases:
        groups.setdefault((c["category"], c.get("subtype")), []).append(c)
    for key, items in groups.items():
        items.sort(key=lambda c: _h(c["question"]))
        n_hold = round(len(items) * HOLDOUT_FRACTION)
        if len(items) >= 3 and n_hold == 0:
            n_hold = 1
        for i, c in enumerate(items):
            c["split"] = "holdout" if i < n_hold else "dev"
    order = {"answerable": 0, "refusal": 1, "edge": 2}
    cases.sort(key=lambda c: (order[c["category"]], c.get("subtype") or "", _h(c["question"])))
    for i, c in enumerate(cases, 1):
        c["case_id"] = f"C{i:02d}"

    async with session_scope() as s:
        for c in cases:
            s.add(EvalCase(id=f"{ctx.build_id[:12]}-{c['case_id']}", build_id=ctx.build_id, case_id=c["case_id"], category=c["category"], subtype=c.get("subtype"), split=c["split"], data=c))
    composition = {"total": len(cases), **cnt, "edge_subtypes": sub, "dev": sum(1 for c in cases if c["split"] == "dev"), "holdout": sum(1 for c in cases if c["split"] == "holdout")}
    dropped = [g for g in gate_log if g.get("dropped")]
    await ctx.emit(
        f"Eval set: {len(cases)} validated cases ({cnt['answerable']} answerable, {cnt['refusal']} refusal, {cnt['edge']} edge); {len(dropped)} candidates dropped by quality gates."
        + (f" Shortfall: {', '.join(shortfalls)}." if shortfalls else ""),
        kind="evals", payload=composition, level="warning" if shortfalls else "info",
    )
    return {"cases": cases, "composition": composition, "shortfalls": shortfalls, "quality_gates": gate_log, "regeneration_rounds": rounds}
