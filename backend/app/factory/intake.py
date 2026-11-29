"""R1 Intake interviewer: at most 5 genuine clarifying questions, each with a default assumption."""
import json
import re
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.db.models import Build, Status
from app.db.session import session_scope
from app.factory.context import BuildContext, NeedsInput
from app.factory.verify import is_near_duplicate
from app.ingestion.embedder import cosine, embed
from app.llm.structured import generate_structured

MAX_QUESTIONS = 5


class Question(BaseModel):
    question: str = Field(..., min_length=8)
    why_it_matters: str = ""
    default_assumption: str = Field(..., min_length=3)
    topic: str = "other"
    answered_by_brief: bool = False


class QuestionList(BaseModel):
    questions: list[Question] = Field(default_factory=list)


def inventory_text(inventory: list[dict]) -> str:
    lines = []
    for d in inventory:
        line = f"- {d['title']} ({d['type']}, {d['bytes']} bytes"
        if d.get("pages"):
            line += f", {d['pages']} pages"
        line += ")"
        if d.get("csv_header"):
            line += f"\n  columns: {', '.join(d['csv_header'])}; {d['csv_rows']} rows; sample: {json.dumps(d['csv_sample'][:2])[:300]}"
        if d.get("outline"):
            line += f"\n  sections: {'; '.join(d['outline'][:10])}"
        lines.append(line)
    return "\n".join(lines)


async def filter_questions(questions: list[Question], brief: str) -> tuple[list[Question], list[dict]]:
    """Code-enforced: drop answered-by-brief, dedupe, cap at 5."""
    dropped: list[dict] = []
    kept: list[Question] = []
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", brief) if len(s.strip()) > 10]
    qvecs = await embed([q.question for q in questions]) if questions else []
    svecs = await embed(sentences) if sentences else []
    kept_vecs = []
    for q, qv in zip(questions, qvecs):
        if q.answered_by_brief:
            dropped.append({"question": q.question, "reason": "model marked it as answered by the brief"})
            continue
        best = max((cosine(qv, sv) for sv in svecs), default=0.0)
        if best >= 0.86:
            dropped.append({"question": q.question, "reason": f"brief already addresses it (similarity {best:.2f})"})
            continue
        if any(is_near_duplicate(q.question, k.question) or cosine(qv, kv) >= 0.9 for k, kv in zip(kept, kept_vecs)):
            dropped.append({"question": q.question, "reason": "duplicate of an earlier question"})
            continue
        kept.append(q)
        kept_vecs.append(qv)
    for q in kept[MAX_QUESTIONS:]:
        dropped.append({"question": q.question, "reason": f"over the {MAX_QUESTIONS}-question cap"})
    return kept[:MAX_QUESTIONS], dropped


def finalize(questions: list[dict], answers: dict[str, str | None]) -> dict:
    out = []
    for i, q in enumerate(questions):
        qid = q["id"]
        ans = (answers.get(qid) or "").strip() if answers else ""
        out.append({**q, "answer": ans or None, "assumed": not ans, "effective": ans or q["default_assumption"]})
    return {
        "questions": out,
        "assumptions": [f"{q['question']} -> assumed: {q['default_assumption']}" for q in out if q["assumed"]],
        "answered": sum(1 for q in out if not q["assumed"]),
    }


async def run(ctx: BuildContext) -> dict:
    ingest = await ctx.load("ingest")
    pending = await ctx.load("intake_questions", required=False)
    if pending is None:
        result, meta = await generate_structured(
            "intake/questions",
            QuestionList,
            temperature=0.3,
            max_tokens=1200,
            brief=ctx.brief,
            inventory=inventory_text(ingest["documents"]),
            fallback=lambda: QuestionList(questions=[]),
        )
        kept, dropped = await filter_questions(result.questions, ctx.brief)
        questions = [{"id": f"Q{i + 1}", **q.model_dump(exclude={"answered_by_brief"})} for i, q in enumerate(kept)]
        pending = {"questions": questions, "dropped": dropped, "proposed": len(result.questions), "generation": {k: meta[k] for k in ("repaired", "fallback")}}
        await ctx.save("intake_questions", pending)
        for d in dropped:
            await ctx.emit(f"Dropped question: {d['question'][:90]} ({d['reason']})")
        await ctx.emit(f"Intake: model proposed {len(result.questions)} question(s); {len(questions)} kept after code filters.", kind="intake")

    questions = pending["questions"]
    if not questions:
        out = finalize([], {})
        out.update({"mode": "unattended" if ctx.unattended else "attended", "dropped": pending.get("dropped", [])})
        await ctx.emit("No genuine ambiguities found; proceeding without questions.")
        return out

    answers_art = await ctx.load("intake_answers", required=False)
    if ctx.unattended:
        out = finalize(questions, {})
        out.update({"mode": "unattended", "dropped": pending.get("dropped", [])})
        await ctx.emit(f"Unattended: applied {len(questions)} default assumption(s).", kind="intake")
        return out

    timeout = get_settings().intake_timeout_seconds
    if answers_art is None:
        wait = False
        async with session_scope() as s:
            build = await s.get(Build, ctx.build_id)
            if build.intake_deadline is None:
                build.intake_deadline = datetime.now(timezone.utc) + timedelta(seconds=timeout if timeout > 0 else 10**8)
                wait = True
            elif datetime.now(timezone.utc) < build.intake_deadline:
                wait = True
            if wait:
                build.status = Status.NEEDS_INPUT
        if wait:
            await ctx.emit(f"Waiting for answers to {len(questions)} question(s). You can answer, skip, or proceed with assumptions.", kind="needs_input")
            raise NeedsInput("waiting for intake answers")
        answers_art = {"answers": {}, "proceed": True, "reason": "timeout"}
        await ctx.emit(f"Intake timed out after {timeout}s; proceeding with default assumptions.", level="warning")
    out = finalize(questions, answers_art.get("answers") or {})
    out.update({"mode": "attended", "dropped": pending.get("dropped", []), "proceed_reason": answers_art.get("reason", "user")})
    await ctx.emit(f"Intake complete: {out['answered']} answered, {len(out['assumptions'])} assumed.", kind="intake")
    return out
