import asyncio
import threading

import numpy as np

from app.core.config import get_settings

_model = None
_lock = threading.Lock()


def _get_model():
    global _model
    if _model is None:
        with _lock:
            if _model is None:
                from fastembed import TextEmbedding

                _model = TextEmbedding(model_name=get_settings().embedding_model)
    return _model


def is_loaded() -> bool:
    return _model is not None


def embed_sync(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    vecs = list(_get_model().embed(texts, batch_size=32))
    return [np.asarray(v, dtype=np.float32).tolist() for v in vecs]


async def embed(texts: list[str]) -> list[list[float]]:
    return await asyncio.to_thread(embed_sync, texts)


async def warmup() -> None:
    await embed(["warmup"])


def cosine(a, b) -> float:
    a = np.asarray(a, dtype=np.float32)
    b = np.asarray(b, dtype=np.float32)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b)) or 1.0
    return float(np.dot(a, b) / denom)
