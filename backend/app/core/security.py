import hmac
import time
from collections import defaultdict

from fastapi import Header, Request

from app.core.config import get_settings
from app.core.errors import ApiError


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def require_access_code(x_forge_access_code: str | None = Header(default=None)) -> None:
    expected = get_settings().forge_access_code
    if not expected or not x_forge_access_code or not hmac.compare_digest(x_forge_access_code, expected):
        raise ApiError(401, "access_code_required", "A valid access code is required for this action.")


class SlidingWindowLimiter:
    def __init__(self):
        self.hits: dict[str, list[float]] = defaultdict(list)

    def check(self, key: str, limit: int, window_s: float) -> None:
        now = time.time()
        hits = [t for t in self.hits[key] if now - t < window_s]
        if len(hits) >= limit:
            retry = int(window_s - (now - hits[0])) + 1
            self.hits[key] = hits
            raise ApiError(429, "rate_limited", f"Too many requests. Try again in {retry}s.", {"retry_after": retry})
        hits.append(now)
        self.hits[key] = hits


limiter = SlidingWindowLimiter()
