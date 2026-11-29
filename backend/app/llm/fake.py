"""FakeLLM: deterministic scripted responses for unit tests ONLY.

It is never selectable when APP_ENV=production (enforced in provider.get_client and at startup),
and artifacts produced with it are stamped llm_provider=fake in metadata so they can be rejected.
"""
import json
from typing import Callable

from app.llm.provider import LLMResult

Responder = Callable[[str, list[dict]], str]


class FakeClient:
    def __init__(self, role: str):
        self.role = role
        self.model = f"fake-{role}"
        self.calls: list[tuple[str, list[dict]]] = []

    async def chat(self, messages, *, prompt_name, temperature=0.2, max_tokens=800, json_mode=False) -> LLMResult:
        self.calls.append((prompt_name, messages))
        base = prompt_name.split(":")[0]
        responder = _responders.get(base) or _responders.get("*")
        if responder is None:
            text = json.dumps({})
        else:
            text = responder(prompt_name, messages)
        return LLMResult(text=text, tokens_in=10, tokens_out=10, latency_ms=1, model=self.model)


_responders: dict[str, Responder] = {}
_clients: dict[str, FakeClient] = {}


def set_responder(prompt_name: str, fn: Responder | str | dict) -> None:
    if isinstance(fn, (str, dict, list)):
        value = fn if isinstance(fn, str) else json.dumps(fn)
        _responders[prompt_name] = lambda _n, _m: value
    else:
        _responders[prompt_name] = fn


def reset() -> None:
    _responders.clear()
    _clients.clear()


def get_fake_client(role: str) -> FakeClient:
    if role not in _clients:
        _clients[role] = FakeClient(role)
    return _clients[role]
