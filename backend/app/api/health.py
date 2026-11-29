from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.health import readiness

router = APIRouter()


@router.get("/health")
async def health():
    return {"ok": True}


@router.get("/health/ready")
async def ready():
    r = await readiness()
    return JSONResponse(r, status_code=200 if r["checks"].get("database", {}).get("ok") else 503)


@router.get("/api/v1/health/ready")
async def ready_v1():
    return await ready()
