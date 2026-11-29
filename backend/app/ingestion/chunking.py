import hashlib
import json
from dataclasses import dataclass

from pydantic import BaseModel, Field

CHARS_PER_TOKEN = 4


class ChunkingConfig(BaseModel):
    strategy: str = "heading_recursive"
    size: int = Field(default=500, ge=100, le=1500)  # tokens
    overlap: int = Field(default=80, ge=0, le=400)  # tokens
    csv_rows_per_chunk: int = Field(default=5, ge=1, le=50)

    def hash(self) -> str:
        return hashlib.sha256(json.dumps(self.model_dump(), sort_keys=True).encode()).hexdigest()[:16]


@dataclass
class ChunkDraft:
    ordinal: int
    text: str
    page: int | None = None
    heading: str | None = None
    row_start: int | None = None
    row_end: int | None = None


_SEPARATORS = ["\n\n", "\n", ". ", "; ", ", ", " "]


def _split_recursive(text: str, limit: int, seps: list[str] | None = None) -> list[str]:
    seps = _SEPARATORS if seps is None else seps
    if len(text) <= limit:
        return [text]
    if not seps:
        return [text[i : i + limit] for i in range(0, len(text), limit)]
    sep, rest = seps[0], seps[1:]
    parts = text.split(sep)
    if len(parts) == 1:
        return _split_recursive(text, limit, rest)
    out: list[str] = []
    buf = ""
    for i, p in enumerate(parts):
        piece = p + (sep if i < len(parts) - 1 and sep.strip() in {".", ";", ","} else "")
        joiner = "" if not buf or sep.strip() in {".", ";", ","} else sep
        candidate = buf + joiner + piece if buf else piece
        if len(candidate) <= limit:
            buf = candidate
        else:
            if buf:
                out.append(buf.strip())
            if len(piece) > limit:
                out.extend(_split_recursive(piece, limit, rest))
                buf = ""
            else:
                buf = piece
    if buf.strip():
        out.append(buf.strip())
    return [o for o in out if o]


def _tail(text: str, n_chars: int) -> str:
    if n_chars <= 0 or not text:
        return ""
    tail = text[-n_chars:]
    space = tail.find(" ")
    return tail[space + 1 :] if 0 <= space < len(tail) - 1 else tail


def chunk_prose(blocks: list[dict], cfg: ChunkingConfig) -> list[ChunkDraft]:
    limit = cfg.size * CHARS_PER_TOKEN
    overlap = cfg.overlap * CHARS_PER_TOKEN
    units: list[tuple[str, int | None, str | None]] = []
    for b in blocks:
        for piece in _split_recursive(b["text"], max(limit - overlap, 200)):
            units.append((piece, b.get("page"), b.get("heading")))

    chunks: list[ChunkDraft] = []
    buf: list[str] = []
    buf_page: int | None = None
    buf_heading: str | None = None

    def emit():
        nonlocal buf
        if buf:
            chunks.append(ChunkDraft(len(chunks), "\n".join(buf).strip(), buf_page, buf_heading))
        buf = []

    for text, page, heading in units:
        size_now = sum(len(x) + 1 for x in buf)
        if buf and (heading != buf_heading or size_now + len(text) > limit):
            prev_text = "\n".join(buf)
            same_section = heading == buf_heading
            emit()
            if same_section and overlap:
                carried = _tail(prev_text, overlap)
                if carried:
                    buf = [carried]
            buf_page = page
        if not buf:
            buf_page = page
        buf_heading = heading
        buf.append(text)
    emit()
    return chunks


def render_csv_rows(header: list[str], rows: list[list[str]], start_row: int) -> str:
    lines = [f"Columns: {', '.join(header)}"]
    for i, row in enumerate(rows):
        lines.append(f"Row {start_row + i}:")
        for col, val in zip(header, row):
            if val != "":
                lines.append(f"  {col}: {val}")
    return "\n".join(lines)


def chunk_csv(header: list[str], rows: list[list[str]], cfg: ChunkingConfig) -> list[ChunkDraft]:
    n = cfg.csv_rows_per_chunk
    out = []
    for i in range(0, len(rows), n):
        group = rows[i : i + n]
        # data rows are 1-based and exclude the header line
        out.append(ChunkDraft(len(out), render_csv_rows(header, group, i + 1), row_start=i + 1, row_end=i + len(group)))
    return out


def chunk_document(parsed: dict, cfg: ChunkingConfig) -> list[ChunkDraft]:
    if parsed["kind"] == "csv":
        return chunk_csv(parsed["header"], parsed["rows"], cfg)
    return chunk_prose(parsed["blocks"], cfg)


def embedding_text(title: str, heading: str | None, text: str) -> str:
    return f"Document: {title} | Section: {heading or 'General'}\n{text}"
