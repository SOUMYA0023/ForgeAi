import time
from contextvars import ContextVar
from dataclasses import dataclass, field


class BudgetExhausted(Exception):
    pass


@dataclass
class BudgetMeter:
    max_calls: int
    max_tokens: int
    max_minutes: float
    calls: int = 0
    tokens: int = 0
    started: float = field(default_factory=time.monotonic)
    exhausted_reason: str | None = None

    def elapsed_minutes(self) -> float:
        return (time.monotonic() - self.started) / 60

    def check(self) -> None:
        if self.calls >= self.max_calls:
            self.exhausted_reason = f"max LLM calls reached ({self.calls}/{self.max_calls})"
        elif self.tokens >= self.max_tokens:
            self.exhausted_reason = f"max tokens reached ({self.tokens}/{self.max_tokens})"
        elif self.elapsed_minutes() >= self.max_minutes:
            self.exhausted_reason = f"wall-clock limit reached ({self.elapsed_minutes():.1f}/{self.max_minutes} min)"
        if self.exhausted_reason:
            raise BudgetExhausted(self.exhausted_reason)

    def remaining_fraction(self) -> float:
        return min(
            1 - self.calls / max(self.max_calls, 1),
            1 - self.tokens / max(self.max_tokens, 1),
            1 - self.elapsed_minutes() / max(self.max_minutes, 0.01),
        )

    def record(self, tokens: int) -> None:
        self.calls += 1
        self.tokens += tokens

    def snapshot(self) -> dict:
        return {
            "calls": self.calls,
            "max_calls": self.max_calls,
            "tokens": self.tokens,
            "max_tokens": self.max_tokens,
            "minutes": round(self.elapsed_minutes(), 2),
            "max_minutes": self.max_minutes,
            "exhausted_reason": self.exhausted_reason,
        }


@dataclass
class CallContext:
    build_id: str | None = None
    stage: str | None = None


current_budget: ContextVar[BudgetMeter | None] = ContextVar("current_budget", default=None)
current_call_ctx: ContextVar[CallContext] = ContextVar("current_call_ctx", default=CallContext())
