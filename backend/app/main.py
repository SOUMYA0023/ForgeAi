import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import agents, builds, demos, health
from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.logging import setup_logging

log = logging.getLogger("forge.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    s = get_settings()
    if s.app_env == "production" and s.llm_provider == "fake":
        raise RuntimeError("FakeLLM cannot be used in production")
    from app.ingestion.embedder import warmup

    warm = asyncio.create_task(warmup())
    stop = asyncio.Event()
    worker = None
    if s.worker_enabled:
        from app.factory.service import worker_loop

        worker = asyncio.create_task(worker_loop(stop))
    yield
    stop.set()
    if worker:
        await asyncio.wait([worker], timeout=5)
    warm.cancel()


app = FastAPI(title="ForgeAI", version="0.1.0", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
install_error_handlers(app)


@app.middleware("http")
async def request_id(request: Request, call_next):
    # Registered before CORS so it sits inside it: even crash responses get CORS headers.
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
    request.state.request_id = rid
    try:
        response = await call_next(request)
    except Exception:
        log.exception("unhandled error on %s", request.url.path)
        response = JSONResponse({"error": {"code": "internal_error", "message": "Something went wrong on our side.", "details": {}, "request_id": rid}}, status_code=500)
    response.headers["X-Request-ID"] = rid
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_origin_regex=r"https://forge[a-z0-9-]*\.vercel\.app",
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Forge-Access-Code", "Last-Event-ID"],
    expose_headers=["X-Request-ID"],
)


app.include_router(health.router)
app.include_router(builds.router, prefix="/api/v1")
app.include_router(agents.router, prefix="/api/v1")
app.include_router(demos.router, prefix="/api/v1")


@app.get("/")
async def root():
    return {"service": "forgeai", "docs": "/api/docs", "health": "/health", "ready": "/health/ready"}
