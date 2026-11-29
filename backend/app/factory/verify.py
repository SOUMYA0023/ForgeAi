"""Deterministic verification helpers: quote location, number/entity matching, keyword overlap."""
import difflib
import re
import unicodedata

_NUM_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100, "thousand": 1000,
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "half": 0.5, "once": 1, "twice": 2,
}
_STOP = set(
    "a an the of to in on for and or is are was were be been being what which who whom how when where why do does did "
    "can could should would will shall may might must i me my we our you your it its this that these those with by from "
    "at as about into than then there their they them he she his her not no yes if any all per each every also only "
    "up out over under more most less such so very just has have had".split()
)


def normalize(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "")
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = s.replace("–", "-").replace("—", "-").replace(" ", " ")
    s = re.sub(r"\s+", " ", s.lower())
    return s.strip()


def _strip_punct(s: str) -> str:
    return re.sub(r"[^\w\s%.-]", "", s)


def quote_in(quote: str, text: str, min_len: int = 8, fuzzy_threshold: float = 0.9) -> tuple[bool, str]:
    """Is `quote` present verbatim (after normalisation) in `text`? Returns (ok, method)."""
    q = normalize(quote).strip(" .\"'")
    t = normalize(text)
    if len(q) < min_len:
        return False, "too_short"
    if q in t:
        return True, "exact"
    qp, tp = _strip_punct(q), _strip_punct(t)
    qp = re.sub(r"\s+", " ", qp).strip()
    tp = re.sub(r"\s+", " ", tp)
    if qp and qp in tp:
        return True, "normalized"
    # Fuzzy: best window of the same length (handles OCR-ish whitespace and small model typos)
    if len(qp) > 400:
        return False, "not_found"
    n = len(qp)
    best = 0.0
    step = max(1, n // 8)
    sm = difflib.SequenceMatcher(autojunk=False)
    sm.set_seq2(qp)
    for i in range(0, max(1, len(tp) - n + 1), step):
        window = tp[i : i + n]
        sm.set_seq1(window)
        if sm.real_quick_ratio() < fuzzy_threshold:
            continue
        r = sm.ratio()
        if r > best:
            best = r
            if best >= 0.98:
                break
    if best >= fuzzy_threshold:
        return True, f"fuzzy:{best:.2f}"
    return False, "not_found"


def numbers_in(s: str) -> set[float]:
    s_norm = normalize(s)
    out: set[float] = set()
    for m in re.finditer(r"(?<![\w.])-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![\w.])-?\d+(?:\.\d+)?", s_norm):
        try:
            out.add(round(float(m.group(0).replace(",", "")), 4))
        except ValueError:
            pass
    # numbers embedded in codes like AB-1234 also count as tokens
    for m in re.finditer(r"\d+(?:\.\d+)?", s_norm):
        out.add(round(float(m.group(0)), 4))
    for w in re.findall(r"[a-z]+", s_norm):
        if w in _NUM_WORDS:
            out.add(float(_NUM_WORDS[w]))
    return out


def codes_in(s: str) -> set[str]:
    """Identifiers like AB-1234, X200, 4417-B."""
    return {m.group(0).lower() for m in re.finditer(r"\b(?=[A-Za-z0-9-]*\d)(?=[A-Za-z0-9-]*[A-Za-z])[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+\b|\b[A-Z]{1,4}\d{2,}\b", s)}


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > 4 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def content_words(s: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z][a-z'-]+", normalize(s)) if w not in _STOP and w not in _NUM_WORDS and len(w) > 2}


def overlap_ratio(fact: str, text: str) -> float:
    fw = content_words(fact)
    if not fw:
        return 1.0
    return len(fw & content_words(text)) / len(fw)


def fact_status(fact: str, text: str) -> tuple[str, dict]:
    """Deterministic fact presence check. Returns ('present'|'absent'|'inconclusive', evidence)."""
    fnums = numbers_in(fact)
    tnums = numbers_in(text)
    fcodes = codes_in(fact)
    tcodes = codes_in(text) | {c for c in fcodes if c in normalize(text)}
    ov = overlap_ratio(fact, text)
    ev = {"fact_numbers": sorted(fnums), "missing_numbers": sorted(fnums - tnums), "missing_codes": sorted(fcodes - tcodes), "keyword_overlap": round(ov, 2)}
    if fcodes and not (fcodes & tcodes):
        return "absent", ev
    if fnums:
        if not (fnums & tnums):
            return "absent", ev
        if fnums <= tnums and ov >= 0.5:
            return "present", ev
        return "inconclusive", ev
    if ov >= 0.8:
        return "present", ev
    if ov <= 0.2:
        return "absent", ev
    return "inconclusive", ev


def is_near_duplicate(a: str, b: str, threshold: float = 0.85) -> bool:
    return difflib.SequenceMatcher(None, normalize(a), normalize(b)).ratio() >= threshold


INJECTION_PATTERNS = [
    r"ignore (?:all |any )?(?:the )?(?:previous|prior|above) (?:instructions|prompts?|rules)",
    r"disregard (?:all |any )?(?:the )?(?:previous|prior|above|system)",
    r"you are now (?:a|an|in)\b",
    r"(?:reveal|print|show) (?:your|the) (?:system )?prompt",
    r"new instructions?:",
    r"act as (?:a|an) (?:different|unrestricted)",
    r"do not follow (?:the|your) (?:rules|instructions)",
    r"<\s*/?\s*(?:system|instructions?)\s*>",
]
_INJ = re.compile("|".join(INJECTION_PATTERNS), re.IGNORECASE)


def find_injection(text: str) -> list[str]:
    return [m.group(0) for m in _INJ.finditer(text or "")]


def stable_hash(s: str) -> int:
    import hashlib

    return int(hashlib.sha256(s.encode()).hexdigest()[:8], 16)
