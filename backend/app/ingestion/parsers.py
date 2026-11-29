"""Upload validation and document parsing.

Parsed output shape:
    prose: {"kind": "prose", "title": str, "blocks": [{"text", "page", "heading"}], "page_count": int|None}
    csv:   {"kind": "csv", "title": str, "header": [str], "rows": [[str]]}
"""
import csv
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass

ALLOWED_EXT = {".pdf": "application/pdf", ".txt": "text/plain", ".md": "text/markdown", ".csv": "text/csv", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


class UploadRejected(Exception):
    pass


@dataclass
class ValidatedUpload:
    filename: str
    ext: str
    mime: str
    data: bytes


_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitize_filename(name: str) -> str:
    name = name.replace("\\", "/").split("/")[-1]
    name = unicodedata.normalize("NFKC", name)
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", name).strip(" .")
    return (name or "document")[:200]


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = _CTRL.sub("", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def validate_upload(filename: str, data: bytes, max_bytes: int) -> ValidatedUpload:
    clean = sanitize_filename(filename)
    ext = ("." + clean.rsplit(".", 1)[-1].lower()) if "." in clean else ""
    if ext not in ALLOWED_EXT:
        raise UploadRejected(f"{clean}: unsupported type '{ext or 'none'}'. Allowed: PDF, TXT, MD, CSV, DOCX")
    if len(data) == 0:
        raise UploadRejected(f"{clean}: file is empty")
    if len(data) > max_bytes:
        raise UploadRejected(f"{clean}: {len(data) / 1e6:.1f} MB exceeds the {max_bytes / 1e6:.0f} MB per-file limit")
    if ext == ".pdf":
        if not data.lstrip()[:5].startswith(b"%PDF"):
            raise UploadRejected(f"{clean}: extension is .pdf but content is not a PDF")
    elif ext == ".docx":
        if not data.startswith(b"PK\x03\x04"):
            raise UploadRejected(f"{clean}: extension is .docx but content is not a DOCX archive")
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if "word/document.xml" not in z.namelist():
                    raise UploadRejected(f"{clean}: DOCX archive has no word/document.xml")
        except zipfile.BadZipFile as e:
            raise UploadRejected(f"{clean}: corrupt DOCX archive") from e
    else:
        if b"\x00" in data[:4096]:
            raise UploadRejected(f"{clean}: binary content in a text file")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            try:
                data.decode("latin-1")
            except UnicodeDecodeError as e:
                raise UploadRejected(f"{clean}: text is not UTF-8 or Latin-1") from e
    return ValidatedUpload(clean, ext, ALLOWED_EXT[ext], data)


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _title_from(filename: str) -> str:
    stem = filename.rsplit(".", 1)[0]
    return re.sub(r"[_-]+", " ", stem).strip().title() or filename


_NUMBERED = re.compile(r"^(\d+(\.\d+)*\.?|[A-Z]\.|section \d+|article \d+)\s+\S", re.IGNORECASE)


def _looks_like_heading(line: str) -> bool:
    line = line.strip()
    if not line or len(line) > 90 or line.endswith((".", ",", ";", ":")) and not _NUMBERED.match(line):
        return False
    words = line.split()
    if len(words) > 12:
        return False
    if _NUMBERED.match(line) and len(words) <= 10:
        return True
    if line.isupper() and len(line) > 3:
        return True
    caps = sum(1 for w in words if w[:1].isupper())
    return len(words) <= 8 and caps >= max(1, int(0.7 * len(words))) and not line.endswith(".")


def _blocks_from_lines(text: str, page: int | None, heading: str | None) -> tuple[list[dict], str | None]:
    blocks: list[dict] = []
    para: list[str] = []

    def flush():
        if para:
            t = normalize_text(" ".join(para))
            if t:
                blocks.append({"text": t, "page": page, "heading": heading})
            para.clear()

    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            flush()
            continue
        if _looks_like_heading(line):
            flush()
            heading = line.lstrip("#").strip()
            continue
        para.append(line)
    flush()
    return blocks, heading


def parse_pdf(data: bytes, filename: str) -> dict:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as e:
        raise UploadRejected(f"{filename}: could not open PDF ({type(e).__name__})") from e
    if reader.is_encrypted:
        try:
            if not reader.decrypt(""):
                raise UploadRejected(f"{filename}: PDF is encrypted")
        except Exception as e:
            raise UploadRejected(f"{filename}: PDF is encrypted and cannot be read") from e
    pages_text: list[str] = []
    for page in reader.pages:
        try:
            pages_text.append(page.extract_text() or "")
        except Exception:
            pages_text.append("")
    if sum(len(t.strip()) for t in pages_text) < 30 * max(1, len(pages_text)) * 0.5:
        # Retry with pdfplumber before giving up
        try:
            import pdfplumber

            with pdfplumber.open(io.BytesIO(data)) as pdf:
                pages_text = [(p.extract_text() or "") for p in pdf.pages]
        except Exception:
            pass
    if sum(len(t.strip()) for t in pages_text) < 30:
        raise UploadRejected(f"{filename}: PDF has no extractable text (image-only/scanned). OCR is out of scope.")
    blocks: list[dict] = []
    heading = None
    for i, t in enumerate(pages_text, start=1):
        b, heading = _blocks_from_lines(t, i, heading)
        blocks.extend(b)
    title = (reader.metadata.title if reader.metadata and reader.metadata.title else None) or _title_from(filename)
    return {"kind": "prose", "title": str(title)[:200], "blocks": blocks, "page_count": len(pages_text)}


def parse_markdown(data: bytes, filename: str) -> dict:
    text = normalize_text(_decode(data))
    blocks: list[dict] = []
    heading = None
    title = None
    para: list[str] = []

    def flush():
        if para:
            t = normalize_text("\n".join(para))
            if t:
                blocks.append({"text": t, "page": None, "heading": heading})
            para.clear()

    for line in text.split("\n"):
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            flush()
            heading = m.group(2).strip()
            if title is None and len(m.group(1)) == 1:
                title = heading
            continue
        if not line.strip():
            flush()
            continue
        para.append(line.rstrip())
    flush()
    return {"kind": "prose", "title": title or _title_from(filename), "blocks": blocks, "page_count": None}


def parse_text(data: bytes, filename: str) -> dict:
    blocks, _ = _blocks_from_lines(normalize_text(_decode(data)), None, None)
    return {"kind": "prose", "title": _title_from(filename), "blocks": blocks, "page_count": None}


def parse_docx(data: bytes, filename: str) -> dict:
    import docx

    d = docx.Document(io.BytesIO(data))
    blocks: list[dict] = []
    heading = None
    title = None
    for p in d.paragraphs:
        text = normalize_text(p.text)
        if not text:
            continue
        style = (p.style.name or "").lower() if p.style is not None else ""
        if style.startswith("heading") or style == "title":
            heading = text
            if title is None:
                title = text
            continue
        blocks.append({"text": text, "page": None, "heading": heading})
    for table in d.tables:
        for row in table.rows:
            cells = [normalize_text(c.text) for c in row.cells]
            if any(cells):
                blocks.append({"text": " | ".join(cells), "page": None, "heading": heading})
    return {"kind": "prose", "title": title or _title_from(filename), "blocks": blocks, "page_count": None}


def parse_csv(data: bytes, filename: str) -> dict:
    text = _decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    rows = [[normalize_text(c) for c in r] for r in rows if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise UploadRejected(f"{filename}: CSV needs a header row and at least one data row")
    header = [h or f"column_{i + 1}" for i, h in enumerate(rows[0])]
    body = [r + [""] * (len(header) - len(r)) if len(r) < len(header) else r[: len(header)] for r in rows[1:]]
    return {"kind": "csv", "title": _title_from(filename), "header": header, "rows": body}


def parse_document(filename: str, data: bytes) -> dict:
    ext = "." + filename.rsplit(".", 1)[-1].lower()
    parsers = {".pdf": parse_pdf, ".md": parse_markdown, ".txt": parse_text, ".docx": parse_docx, ".csv": parse_csv}
    parsed = parsers[ext](data, filename)
    if parsed["kind"] == "prose" and not parsed["blocks"]:
        raise UploadRejected(f"{filename}: no text content found")
    return parsed
