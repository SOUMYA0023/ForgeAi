# PROJECT_STATE

**Current tier:** T0 (in progress)
**Last updated:** 2026-11-29

## Tier plan
| Tier | Status | Notes |
|---|---|---|
| T0 Deploy skeleton | in progress | Local Postgres 14 + pgvector 0.8.0 working. Deploy target: Render (backend) + Neon (DB) + Vercel (frontend) |
| T1 Core factory (CLI) | not started | |
| T2 Demos | not started | |
| T3 Web app | not started | |
| T4 Hardening | not started | |
| T5 Stretch | not started | |

## Requirement → module → test map
| # | Requirement | Module | Test |
|---|---|---|---|
| R1 | Intake interviewer (≤5 questions, unattended defaults) | `backend/app/factory/intake.py` | `tests/unit/test_intake.py` |
| R2 | Requirements + groundability guard | `factory/requirements.py`, `factory/groundability.py` | `tests/unit/test_groundability.py` |
| R3 | Agent generator + tool selection | `factory/generator.py`, `tools/registry.py` | `tests/unit/test_generator.py` |
| R4 | Eval generator (≥20 validated, split) | `factory/evalgen.py` | `tests/unit/test_evalgen.py` |
| R5 | Layered judge + bias defences | `factory/judge.py` | `tests/unit/test_judge.py` |
| R6 | Critic + optimizer loop | `factory/critic.py`, `factory/optimizer.py` | `tests/unit/test_critic.py`, `test_optimizer.py` |
| R7 | Honest report | `factory/report.py` | `tests/unit/test_report.py` |
| R8 | Generic runnable agent | `runtime/runner.py` | `tests/integration/test_runtime.py` |
| R9 | Two demos | `scripts/`, `artifacts/demo_*` | phase-gate runs |

## Done
- (none yet)

## Not done / blockers
- PDF brief (`OCEANAI.pdf`) could not be read: macOS denies access to WhatsApp's container. The master prompt is used as the spec.
- Needs from owner: `LLM_API_KEY` (Groq) in `.env`; Neon `DATABASE_URL`; Render account; `npx vercel login`.

## Test results
- (none yet)

## Next action
- Backend skeleton + health/readiness, frontend shell.
