"""Readiness checks: every value comes from a real probe."""
import time

import httpx
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import get_engine
from app.ingestion import embedder

_cache: dict = {"ts": 0.0, "value": None}


async def _llm_check(base_url: str, key: str, model: str) -> dict:
    if not key and "localhost" not in base_url:
        return {"ok": False, "detail": "API key not configured"}
    try:
        async with httpx.AsyncClient(timeout=6) as c:
            r = await c.get(f"{base_url.rstrip('/')}/models", headers={"Authorization": f"Bearer {key}"})
        if r.status_code != 200:
            return {"ok": False, "detail": f"provider returned HTTP {r.status_code}"}
        ids = {m.get("id") for m in r.json().get("data", [])}
        if ids and model not in ids:
            return {"ok": False, "detail": f"model '{model}' not offered by provider"}
        return {"ok": True, "detail": f"{model} available"}
    except httpx.HTTPError as e:
        return {"ok": False, "detail": f"unreachable ({type(e).__name__})"}


async def readiness(deep: bool = False) -> dict:
    now = time.monotonic()
    if not deep and _cache["value"] and now - _cache["ts"] < 20:
        return _cache["value"]
    s = get_settings()
    checks: dict = {}
    try:
        async with get_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
            checks["database"] = {"ok": True, "detail": "connected"}
            v = (await conn.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'"))).scalar()
            checks["pgvector"] = {"ok": bool(v), "detail": f"vector {v}" if v else "extension missing"}
    except Exception as e:
        checks["database"] = {"ok": False, "detail": f"{type(e).__name__}"}
        checks["pgvector"] = {"ok": False, "detail": "database unavailable"}
    if deep and not embedder.is_loaded():
        try:
            await embedder.warmup()
        except Exception as e:
            checks["embeddings"] = {"ok": False, "detail": f"failed to load: {type(e).__name__}"}
    checks.setdefault("embeddings", {"ok": embedder.is_loaded(), "detail": s.embedding_model + (" loaded" if embedder.is_loaded() else " not loaded yet")})
    if s.llm_provider == "fake":
        checks["llm_agent"] = {"ok": False, "detail": "FakeLLM (tests only)"}
        checks["llm_judge"] = {"ok": False, "detail": "FakeLLM (tests only)"}
    else:
        checks["llm_agent"] = await _llm_check(s.llm_base_url, s.llm_api_key, s.agent_model)
        checks["llm_judge"] = await _llm_check(s.judge_url, s.judge_key, s.judge_model)
    if deep:
        from app.tools.base import ToolContext
        from app.tools.registry import REGISTRY

        r = await REGISTRY["calculator"].execute({"expression": "2*(3+4)"}, ToolContext())
        checks["tools"] = {"ok": r.ok and r.output["result"] == 14, "detail": f"{len(REGISTRY)} registered; calculator self-test {'ok' if r.ok else r.error}"}
    value = {
        "ok": all(c["ok"] for c in checks.values()),
        "checks": checks,
        "models": {"agent": s.agent_model, "judge": s.judge_model, "provider": s.llm_base_url.split("//")[-1].split("/")[0]},
    }
    _cache.update(ts=now, value=value)
    return value
