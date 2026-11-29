"""One OpenAI-compatible adapter for every provider (Groq, OpenRouter, Together, HF, Ollama)."""
import asyncio
import logging
import random
import re
import time
from dataclasses import dataclass

import httpx

from app.core.config import get_settings
from app.llm.budget import BudgetExhausted, current_budget, current_call_ctx

log = logging.getLogger("forge.llm")

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


class LLMError(Exception):
    pass


@dataclass
class LLMResult:
    text: str
    tokens_in: int
    tokens_out: int
    latency_ms: int
    model: str


class RateLimiter:
    """Token bucket over requests/minute and tokens/minute, shared per (endpoint, model)."""

    def __init__(self, rpm: int, tpm: int):
        self.rpm = max(rpm, 1)
        self.tpm = max(tpm, 1000)
        self.req_tokens = float(self.rpm)
        self.tok_tokens = float(self.tpm)
        self.updated = time.monotonic()
        self.lock = asyncio.Lock()

    def _refill(self) -> None:
        now = time.monotonic()
        dt = now - self.updated
        self.updated = now
        self.req_tokens = min(self.rpm, self.req_tokens + dt * self.rpm / 60)
        self.tok_tokens = min(self.tpm, self.tok_tokens + dt * self.tpm / 60)

    async def acquire(self, est_tokens: int) -> None:
        est_tokens = min(est_tokens, self.tpm)
        while True:
            async with self.lock:
                self._refill()
                if self.req_tokens >= 1 and self.tok_tokens >= est_tokens:
                    self.req_tokens -= 1
                    self.tok_tokens -= est_tokens
                    return
                wait = max(
                    (1 - self.req_tokens) * 60 / self.rpm if self.req_tokens < 1 else 0,
                    (est_tokens - self.tok_tokens) * 60 / self.tpm if self.tok_tokens < est_tokens else 0,
                )
            await asyncio.sleep(min(max(wait, 0.05), 10))


_limiters: dict[tuple[str, str], RateLimiter] = {}
_json_mode_unsupported: set[tuple[str, str]] = set()


def _limiter(base_url: str, model: str) -> RateLimiter:
    key = (base_url, model)
    if key not in _limiters:
        s = get_settings()
        _limiters[key] = RateLimiter(s.llm_rpm_limit, s.llm_tpm_limit)
    return _limiters[key]


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class OpenAICompatibleClient:
    def __init__(self, base_url: str, api_key: str, model: str, role: str):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.role = role

    async def chat(
        self,
        messages: list[dict],
        *,
        prompt_name: str,
        temperature: float = 0.2,
        max_tokens: int = 800,
        json_mode: bool = False,
    ) -> LLMResult:
        budget = current_budget.get()
        if budget is not None:
            budget.check()
        if not self.api_key and "localhost" not in self.base_url and "127.0.0.1" not in self.base_url:
            raise LLMError("LLM_API_KEY is not configured")

        payload: dict = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "seed": 7,
        }
        if "openrouter.ai" in self.base_url:
            # Reasoning models spend hidden tokens before answering; keep effort low and add token headroom
            payload["reasoning"] = {"effort": "low"}
            payload["max_tokens"] = max_tokens + 800
        key = (self.base_url, self.model)
        if json_mode and key not in _json_mode_unsupported:
            payload["response_format"] = {"type": "json_object"}

        est = sum(estimate_tokens(m["content"]) for m in messages) + max_tokens
        limiter = _limiter(self.base_url, self.model)
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        timeout = get_settings().llm_timeout_seconds

        last_err = "unknown error"
        start = time.monotonic()
        rate_limited = 0
        empty_replies = 0
        for attempt in range(6):
            await limiter.acquire(est)
            try:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.post(f"{self.base_url}/chat/completions", json=payload, headers=headers)
            except httpx.HTTPError as e:
                last_err = f"network error: {type(e).__name__}"
                await asyncio.sleep(min(2**attempt, 20) + random.random())
                continue

            if resp.status_code == 400 and "response_format" in payload and "json" in resp.text.lower():
                # Provider/model does not support JSON mode: remember and retry without it.
                _json_mode_unsupported.add(key)
                payload.pop("response_format", None)
                continue
            if resp.status_code == 429:
                rate_limited += 1
                if rate_limited >= 3:
                    # Every retry counts against daily provider quotas; give up and let the stage report it
                    last_err = "HTTP 429 (rate limited after 3 attempts)"
                    break
            if resp.status_code == 429 or resp.status_code >= 500:
                retry_after = resp.headers.get("retry-after")
                try:
                    wait = float(retry_after) if retry_after else min(2**attempt, 30)
                except ValueError:
                    wait = min(2**attempt, 30)
                last_err = f"HTTP {resp.status_code}"
                log.warning("llm %s %s on %s, retrying in %.1fs", self.model, resp.status_code, prompt_name, wait)
                await asyncio.sleep(min(wait, 60) + random.random())
                continue
            if resp.status_code >= 400:
                last_err = f"HTTP {resp.status_code}: {resp.text[:300]}"
                break

            data = resp.json()
            text = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
            text = _THINK.sub("", text).strip()
            if not text:
                # No content (e.g. a reasoning model used its whole budget thinking). That is a provider
                # failure, not an answer: retry once, then fail loudly instead of letting a fallback decide.
                empty_replies += 1
                last_err = "empty response (no content returned)"
                if empty_replies >= 2:
                    break
                continue
            usage = data.get("usage") or {}
            result = LLMResult(
                text=text,
                tokens_in=int(usage.get("prompt_tokens") or est - max_tokens),
                tokens_out=int(usage.get("completion_tokens") or estimate_tokens(text)),
                latency_ms=int((time.monotonic() - start) * 1000),
                model=self.model,
            )
            if budget is not None:
                budget.record(result.tokens_in + result.tokens_out)
            await log_call(self.role, self.model, prompt_name, result, ok=True, repaired=prompt_name.endswith(":repair"))
            return result

        failed = LLMResult("", 0, 0, int((time.monotonic() - start) * 1000), self.model)
        if budget is not None:
            budget.record(0)
        await log_call(self.role, self.model, prompt_name, failed, ok=False, error=last_err)
        raise LLMError(f"{self.model} failed for {prompt_name}: {last_err}")


async def log_call(role: str, model: str, prompt_name: str, r: LLMResult, ok: bool, repaired: bool = False, error: str | None = None):
    from app.db.models import LLMCall
    from app.db.session import session_scope

    ctx = current_call_ctx.get()
    try:
        async with session_scope() as s:
            s.add(
                LLMCall(
                    build_id=ctx.build_id,
                    stage=ctx.stage,
                    role=role,
                    model=model,
                    prompt_name=prompt_name,
                    tokens_in=r.tokens_in,
                    tokens_out=r.tokens_out,
                    latency_ms=r.latency_ms,
                    ok=ok,
                    repaired=repaired,
                    error=error,
                )
            )
    except Exception as e:  # logging must never break a build
        log.warning("failed to log llm call: %s", e)


def get_client(role: str = "agent"):
    """role: 'agent' (agent + factory stages) or 'judge'."""
    s = get_settings()
    if s.llm_provider == "fake":
        from app.llm.fake import get_fake_client

        if s.app_env == "production":
            raise RuntimeError("FakeLLM is not allowed in production")
        return get_fake_client(role)
    if role == "judge":
        return OpenAICompatibleClient(s.judge_url, s.judge_key, s.judge_model, "judge")
    return OpenAICompatibleClient(s.llm_base_url, s.llm_api_key, s.agent_model, "agent")


__all__ = ["get_client", "LLMError", "LLMResult", "BudgetExhausted", "estimate_tokens"]
