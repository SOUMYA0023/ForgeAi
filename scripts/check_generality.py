"""Rule 6: demo domain words must not appear in application code (tests/, data/, artifacts/ and the
demo synthesis inputs are exempt). Exit 1 on any hit."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN = ["backend/app", "frontend/app", "frontend/components", "frontend/lib", "prompts"]
EXEMPT = ["prompts/synthesis"]
WORDS_CI = ["leave", "leaves", "procurement", "spares", "supplier", "suppliers", "catalogue", "catalog"]
WORDS_CS = ["HR"]
pattern_ci = re.compile(r"\b(" + "|".join(WORDS_CI) + r")\b", re.IGNORECASE)
pattern_cs = re.compile(r"\b(" + "|".join(WORDS_CS) + r")\b")

hits = []
for base in SCAN:
    for p in (ROOT / base).rglob("*"):
        rel = p.relative_to(ROOT).as_posix()
        if not p.is_file() or any(rel.startswith(e) for e in EXEMPT) or p.suffix not in {".py", ".ts", ".tsx", ".md", ".css", ".json", ".yaml"}:
            continue
        for i, line in enumerate(p.read_text(errors="ignore").splitlines(), 1):
            for m in list(pattern_ci.finditer(line)) + list(pattern_cs.finditer(line)):
                hits.append(f"{rel}:{i}: '{m.group(0)}'")
if hits:
    print("Generality guard FAILED: demo domain words in application code:")
    print("\n".join(hits))
    sys.exit(1)
print(f"Generality guard passed: no demo domain words in {', '.join(SCAN)} (exempt: {', '.join(EXEMPT)}).")
