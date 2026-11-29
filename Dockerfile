# ForgeAI backend: FastAPI + in-process job worker + fastembed (ONNX, CPU)
FROM python:3.11-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    HF_HOME=/opt/models FASTEMBED_CACHE_PATH=/opt/models/fastembed
WORKDIR /app

COPY backend/pyproject.toml ./pyproject.toml
COPY backend/app ./app
RUN pip install --upgrade pip && pip install .

# Pre-download the embedding model at build time so cold starts never fetch it
RUN python -c "from fastembed import TextEmbedding; TextEmbedding(model_name='BAAI/bge-small-en-v1.5', cache_dir='/opt/models/fastembed'); print('embedding model cached')"

COPY backend/alembic ./alembic
COPY backend/alembic.ini ./alembic.ini
COPY prompts ./prompts
COPY data/demos ./data/demos
COPY artifacts ./artifacts
COPY scripts/seed_demos.py ./scripts/seed_demos.py

RUN useradd --create-home --uid 1000 forge && chown -R forge /app /opt/models
USER forge

ENV PORT=7860 APP_ENV=production
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"7860\")}/health', timeout=4)"
# Migrations are idempotent; one uvicorn worker because the job worker runs in-process
CMD ["sh", "-c", "alembic upgrade head && python scripts/seed_demos.py --if-empty || true; exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
