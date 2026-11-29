"""Prompt templates live in /prompts as versioned markdown files.

Format:
    <!-- version: N -->
    ## SYSTEM
    ...system text with {{placeholders}}...
    ## USER
    ...user text...
"""
import re
from functools import lru_cache

from app.core.config import PROMPTS_DIR

_PLACEHOLDER = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")


class PromptTemplate:
    def __init__(self, name: str, raw: str):
        self.name = name
        m = re.search(r"<!--\s*version:\s*(\d+)\s*-->", raw)
        self.version = int(m.group(1)) if m else 1
        parts = re.split(r"^##\s+(SYSTEM|USER)\s*$", raw, flags=re.MULTILINE)
        self.system = ""
        self.user = ""
        for i in range(1, len(parts) - 1, 2):
            if parts[i] == "SYSTEM":
                self.system = parts[i + 1].strip()
            else:
                self.user = parts[i + 1].strip()
        if not self.user:
            raise ValueError(f"prompt {name} has no USER section")

    def placeholders(self) -> set[str]:
        return set(_PLACEHOLDER.findall(self.system)) | set(_PLACEHOLDER.findall(self.user))

    def render(self, **values) -> list[dict]:
        missing = self.placeholders() - set(values)
        if missing:
            raise KeyError(f"prompt {self.name} missing values: {sorted(missing)}")

        def sub(text: str) -> str:
            return _PLACEHOLDER.sub(lambda m: str(values[m.group(1)]), text)

        messages = []
        if self.system:
            messages.append({"role": "system", "content": sub(self.system)})
        messages.append({"role": "user", "content": sub(self.user)})
        return messages


@lru_cache(maxsize=256)
def load_prompt(name: str) -> PromptTemplate:
    path = PROMPTS_DIR / f"{name}.md"
    if not path.exists():
        raise FileNotFoundError(f"prompt template not found: {path}")
    return PromptTemplate(name, path.read_text(encoding="utf-8"))


def truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + f"\n[...truncated {len(text) - max_chars} chars...]"
