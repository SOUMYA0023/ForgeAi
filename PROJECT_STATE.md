# PROJECT_STATE

**Current tier:** T1-T3 done on real models; final runs committed; T4 partly done
**Last updated:** 2026-11-29

## Tier plan
| Tier | Status | Evidence |
|---|---|---|
| T0 Deploy skeleton | Done | Render backend, Neon Postgres + pgvector, Vercel frontend; live readiness checks green |
| T1 Core factory | Done, verified on real models | Full unattended runs on llama3.2:3b (agent) + qwen2.5:3b (judge) via Ollama; all 13 stages, resume, budgets |
| T2 Demos | Done | `artifacts/demo_hr` (15/28), `artifacts/demo_procurement` (5/24 -> 6/24, one accepted iteration), `artifacts/unseen_it_helpdesk` (10/22 -> 14/22, two accepted iterations); earlier runs kept under `_previous_runs` |
| T3 Web app | Done | Live work-order pages, test tapes, dossiers, revision sheets, report, playground (live chat answered with citations) |
| T4 Hardening | Partly | Access code, rate limits, upload checks, error envelope, retries, resumable jobs, audits clean except a build-time PostCSS advisory |
| T5 Stretch | Partly | Human checkpoint, budget early stopping, UI + hosting done; tournament, human baseline, regression mode not built |

## Test results (2026-11-29)
- `pytest`: **47 passed** (46 unit + 1 full-pipeline integration with FakeLLM). Unit coverage: tools (valid/invalid/timeout/injection), calculator safety, chunking, parsers/upload validation, RRF, JSON extraction, quote verification, judge deterministic checks, fabricated-quote rejection, calibration controls, critic decision tree (one test per branch), score computation, readiness rule.
- Generality guard: **pass**.
- Frontend: `tsc`, `next lint`, `next build`: **pass**.
- Real-provider end-to-end: **not run** (no key).

## First real-provider run (2026-11-29, OpenRouter free tier)
- WO-0001 on the unseen fixture, unattended, against the live Neon DB. Reached generate_evals; ended by the call budget (32) chosen to fit the 50 requests/day free cap.
- Exposed two real defects, both fixed: (1) empty replies from a reasoning judge were treated as 'unsupported' and moved every topic to refusal; empty replies are now provider errors and unusable judge verdicts are 'unverified'; (2) repeated 429 retries burned the daily quota; now capped at 3.
- Full build still not completed on a real model: needs a provider without the 50/day cap.

## Defects found and fixed during the phase gate
- Unjustified tool (weather) passed the signal check: bge-small scores unrelated phrases ~0.55; threshold recalibrated to 0.66/0.68 with measured similarities.
- Edge-case generation produced no multi-document/missing-info cases on small corpora (all passages already used); now falls back to reuse.
- Readiness could say `ready` with an eval composition shortfall; rule now requires composition met.
- If the provider was down, stage fallbacks would have produced output silently; provider errors now fail the stage, and in evals count as `not_run`, never as judged failures.
- Crash responses lacked CORS headers (browser showed CORS errors); error middleware now sits inside CORS.

## Remaining
- Stretch goals: prompt tournament, factory-vs-human baseline, regression mode.
- Live site uses a free hosted model capped at 50 requests/day; full builds run locally (`scripts/forge_local.sh`).
