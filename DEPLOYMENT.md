# DEPLOYMENT

Target: **Neon** (Postgres + pgvector) · **Render** (backend Docker) · **Vercel** (frontend).
All state is in Postgres; host disks are ephemeral and that is fine.

## 1. Neon
1. Create a project and database. In the SQL editor run `CREATE EXTENSION IF NOT EXISTS vector;` (the migration also does this).
2. Copy the **pooled** connection string (`...-pooler...neon.tech/...?sslmode=require`). The backend converts it for asyncpg,
   enables TLS and disables prepared-statement caching (required by Neon's pooler).

## 2. Backend on Render
Either use the blueprint (`render.yaml`, "New → Blueprint") or create a Web Service manually:
- Runtime: Docker · Dockerfile path: `docker/backend.Dockerfile` · Docker context: repo root
- Health check path: `/health`
- Environment variables (secrets are entered in the dashboard, never committed):

| Variable | Value |
|---|---|
| `APP_ENV` | `production` |
| `DATABASE_URL` | Neon pooled URL |
| `LLM_BASE_URL` | `https://api.groq.com/openai/v1` |
| `LLM_API_KEY` | Groq key |
| `AGENT_MODEL` | `llama-3.1-8b-instant` |
| `JUDGE_MODEL` | a non-Llama model the provider offers (default `qwen/qwen3-32b`) |
| `JUDGE_BASE_URL`, `JUDGE_API_KEY` | optional; empty reuses the LLM values |
| `LLM_RPM_LIMIT`, `LLM_TPM_LIMIT` | your provider account limits |
| `CORS_ORIGINS` | the Vercel URL, e.g. `https://forgeai.vercel.app` |
| `FORGE_ACCESS_CODE` | a secret code reviewers type once to start builds |
| `MAX_CONCURRENT_BUILDS` | `1` on free tiers |
| `BUDGET_MAX_CALLS`, `BUDGET_MAX_TOKENS`, `BUDGET_MAX_MINUTES` | per-build defaults |
| `UPLOAD_MAX_MB`, `UPLOAD_MAX_BUILD_MB`, `UPLOAD_MAX_FILES` | upload limits |

On start the container runs `alembic upgrade head` (idempotent), seeds the committed demo builds if none exist
(`scripts/seed_demos.py --if-empty`), then starts one uvicorn worker (the job worker is in-process). Jobs left
`running` by a previous container are re-queued and resume by stage input hash.

## 3. Frontend on Vercel
- Root directory: `frontend` · Framework: Next.js
- `NEXT_PUBLIC_API_URL` = the Render URL (no trailing slash). SSE goes **directly** to the backend, not through a Next route.
- The backend also accepts `https://forge*.vercel.app` preview URLs via a CORS regex.

## 4. Seed demos
Automatic on container start. Manually: `DATABASE_URL=<neon> python scripts/seed_demos.py`.

## 5. Verify after every deploy
1. `GET <backend>/health/ready` → all checks `ok` (database, pgvector, embeddings, llm_agent, llm_judge).
2. Open the Vercel URL: header shows "line ready · <model>".
3. Start a work order with `backend/tests/fixtures/unseen/` (brief + 3 runbooks), unattended. Watch the line advance live.
4. Open Evaluation, a case dossier, the Report; download the zip; chat with the agent in the playground.

## Verification log
| When (UTC) | Backend | Frontend | Readiness | Unseen build | Notes |
|---|---|---|---|---|---|
| 2026-11-29 13:20 | https://forgeai-backend-40ar.onrender.com (Render, Docker, Singapore, free) | https://forgeai-ten-henna.vercel.app | `/health` ok; ready = false: database not configured, LLM key not configured; embedding model loads in-container; CORS preflight from Vercel 200 | not run (no DB / LLM) | first build failed (fastembed 0.5.1 capped pillow <11), fixed by fastembed 0.9.1 |

| 2026-11-29 13:45 | Render, env set via API: Neon pooled DB, OpenRouter, free models | same | **all checks ok**: database connected, pgvector 0.8.7, embeddings loaded, agent `google/gemma-4-26b-a4b-it:free`, judge `nvidia/nemotron-3.5-lightning:free` | not run: OpenRouter account has 0 credits, so free models are capped at 50 requests/day; a build needs ~150-250 | Neon project provisioned with `neon init`/`neon deploy`; only Postgres is used by the app |
| 2026-11-29 13:31-13:43 | live, Neon | live | ok | **WO-0001 failed** (free tier): ingest ok; first attempt 429 from the upstream Gemma host; resumed with ernie-5.5-flash (agent) + nemotron-3.5-lightning (judge); intake, requirements, groundability, generate, validate completed; budget (32 calls, set to fit the 50/day cap) ended in eval generation. Groundability verdicts in this run are invalid: the judge returned empty replies, which were treated as 'unsupported' (bug fixed right after; regression test added) | build kept and annotated, not re-scored |
| 2026-11-29 23:00 | live, Neon | live | ok | committed runs seeded from `artifacts/*/_seed` (built locally on Ollama); outdated WO-0001 (free-tier failure) and superseded WO-0005 removed from the live DB; live chat with the policy agent answered with citations | builds for the live site are produced locally and seeded, because the hosted free model allows 50 requests/day |

## Host limits
- **Render free**: sleeps after ~15 min idle; cold start ~30–60 s (the embedding model is baked into the image). Wake it
  before a demo by opening `/health/ready`. 512 MB RAM: fastembed bge-small fits comfortably; keep one concurrent build.
- **OpenRouter**: `:free` models allow 20 requests/min and 50 requests/day until the account has bought $10 of credits (then 1000/day). With credits, `meta-llama/llama-3.1-8b-instruct` costs about $0.05/M input tokens.
- **Neon free**: compute auto-suspends; the first query after idle adds ~1 s.

## Local
```bash
docker compose up --build
```
or without Docker: Postgres 14+ with pgvector, `cd backend && uv venv --python 3.11 && uv pip install -e ".[dev]"`,
`uvicorn app.main:app --port 8000`, and `cd frontend && npm install && npm run dev`.
