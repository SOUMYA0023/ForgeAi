import json
import mimetypes

from fastapi import APIRouter
from fastapi.responses import Response

from app.core.config import DEMOS_DIR
from app.core.errors import ApiError

router = APIRouter(tags=["demos"])


def _demo_dirs():
    if not DEMOS_DIR.exists():
        return []
    return sorted(p for p in DEMOS_DIR.iterdir() if p.is_dir() and (p / "brief.md").exists() and (p / "docs").is_dir())


@router.get("/demos")
async def list_demos():
    out = []
    for d in _demo_dirs():
        meta = json.loads((d / "meta.json").read_text()) if (d / "meta.json").exists() else {}
        out.append({
            "name": d.name,
            "title": meta.get("title", d.name),
            "brief": (d / "brief.md").read_text().strip(),
            "files": sorted(f.name for f in (d / "docs").iterdir() if f.is_file() and not f.name.startswith(".")),
        })
    return out


@router.get("/demos/{name}/files/{filename}")
async def demo_file(name: str, filename: str):
    dirs = {d.name: d for d in _demo_dirs()}
    if name not in dirs:
        raise ApiError(404, "not_found", "Demo not found.")
    allowed = {f.name: f for f in (dirs[name] / "docs").iterdir() if f.is_file()}
    if filename not in allowed:  # whitelist lookup, no path joins on user input
        raise ApiError(404, "not_found", "File not found.")
    f = allowed[filename]
    return Response(f.read_bytes(), media_type=mimetypes.guess_type(f.name)[0] or "application/octet-stream")
