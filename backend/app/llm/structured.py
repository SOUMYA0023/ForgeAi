"""Structured output for small models: extract JSON, validate, repair once, then fall back."""
import json
import logging
import re
from typing import Callable, TypeVar

from pydantic import BaseModel, ValidationError

from app.llm.budget import BudgetExhausted
from app.llm.prompts import load_prompt
from app.llm.provider import LLMError, get_client

log = logging.getLogger("forge.llm")
T = TypeVar("T", bound=BaseModel)


class StructuredOutputError(Exception):
    pass


def extract_json(text: str):
    """Return the first JSON object/array in text, tolerating prose, code fences and trailing commas."""
    if not text:
        raise ValueError("empty response")
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    candidates = [fenced.group(1)] if fenced else []
    candidates.append(text)
    for cand in candidates:
        for opener, closer in (("{", "}"), ("[", "]")):
            start = cand.find(opener)
            while start != -1:
                depth = 0
                in_str = False
                esc = False
                for i in range(start, len(cand)):
                    ch = cand[i]
                    if in_str:
                        if esc:
                            esc = False
                        elif ch == "\\":
                            esc = True
                        elif ch == '"':
                            in_str = False
                        continue
                    if ch == '"':
                        in_str = True
                    elif ch == opener:
                        depth += 1
                    elif ch == closer:
                        depth -= 1
                        if depth == 0:
                            snippet = cand[start : i + 1]
                            try:
                                return json.loads(snippet)
                            except json.JSONDecodeError:
                                cleaned = re.sub(r",\s*([}\]])", r"\1", snippet)
                                try:
                                    return json.loads(cleaned)
                                except json.JSONDecodeError:
                                    break
                start = cand.find(opener, start + 1)
    raise ValueError("no parseable JSON object found")


def _validate(model_cls: type[T], text: str) -> T:
    data = extract_json(text)
    # Small models sometimes wrap the object in a list or a single key
    if isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict):
        data = data[0]
    try:
        return model_cls.model_validate(data)
    except ValidationError:
        if isinstance(data, dict) and len(data) == 1:
            inner = next(iter(data.values()))
            if isinstance(inner, dict):
                return model_cls.model_validate(inner)
        raise


async def generate_structured(
    prompt_name: str,
    model_cls: type[T],
    *,
    role: str = "agent",
    temperature: float = 0.2,
    max_tokens: int = 900,
    fallback: Callable[[], T] | None = None,
    **values,
) -> tuple[T, dict]:
    """Returns (object, meta). meta: {repaired, fallback, raw}."""
    template = load_prompt(prompt_name)
    messages = template.render(**values)
    client = get_client(role)
    meta = {"repaired": False, "fallback": False, "prompt": prompt_name, "prompt_version": template.version}
    try:
        first = await client.chat(messages, prompt_name=prompt_name, temperature=temperature, max_tokens=max_tokens, json_mode=True)
    except BudgetExhausted:
        raise
    except LLMError as e:
        if fallback:
            meta["fallback"] = True
            meta["error"] = str(e)
            return fallback(), meta
        raise StructuredOutputError(str(e)) from e

    meta["raw"] = first.text[:4000]
    try:
        return _validate(model_cls, first.text), meta
    except (ValueError, ValidationError) as err:
        error_text = str(err)[:1500]

    repair_messages = messages + [
        {"role": "assistant", "content": first.text[:4000]},
        {
            "role": "user",
            "content": (
                "Your previous reply was not valid. Errors:\n"
                f"{error_text}\n\nReturn ONLY one corrected JSON object that matches this JSON schema, with no prose:\n"
                f"{json.dumps(model_cls.model_json_schema())[:3000]}"
            ),
        },
    ]
    meta["repaired"] = True
    try:
        second = await client.chat(repair_messages, prompt_name=prompt_name + ":repair", temperature=0, max_tokens=max_tokens, json_mode=True)
        obj = _validate(model_cls, second.text)
        return obj, meta
    except BudgetExhausted:
        raise
    except (ValueError, ValidationError, LLMError) as err2:
        if fallback:
            meta["fallback"] = True
            meta["error"] = str(err2)[:500]
            log.warning("structured output for %s fell back to default: %s", prompt_name, str(err2)[:200])
            return fallback(), meta
        raise StructuredOutputError(f"{prompt_name}: invalid output after repair: {str(err2)[:500]}") from err2


async def generate_text(prompt_name: str, *, role: str = "agent", temperature: float = 0.3, max_tokens: int = 800, **values) -> str:
    template = load_prompt(prompt_name)
    client = get_client(role)
    r = await client.chat(template.render(**values), prompt_name=prompt_name, temperature=temperature, max_tokens=max_tokens)
    return r.text
