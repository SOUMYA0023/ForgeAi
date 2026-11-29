# ForgeAI: the agent that builds agents

Give ForgeAI a one-paragraph brief and a folder of documents. Unattended, it interviews (or assumes), writes
requirements, checks whether the documents can actually support them, generates a grounded agent with only the tools
it can justify, writes and verifies its own exam, grades the agent with a judge built to catch it lying, patches what
fails (at most 3 times, keeping only measured gains), and hands back a working agent plus an honest report.

Every stage is designed for a small, imperfect open model (8B class). Wherever a check can be code, it is code.

- **Live:** frontend https://forgeai-ten-henna.vercel.app · backend https://forgeai-backend-40ar.onrender.com (database and LLM key not configured yet, so builds cannot run; see `DEPLOYMENT.md`)
- **Stack:** FastAPI · Postgres + pgvector · fastembed · Next.js 15 · any OpenAI-compatible provider (Groq by default)
- **Design:** the UI is a work order on an assembly line: stamped status, a stage ruler, test tapes, redline revision sheets.

## Quickstart

```bash
cp .env.example .env            # add LLM_API_KEY (and a judge model of a different family)
docker compose up --build       # Postgres+pgvector, backend :8000, frontend :3000
```

CLI (same services, same DB):

```bash
cd backend && uv venv --python 3.11 && uv pip install -e ".[dev]"
.venv/bin/forge doctor
.venv/bin/forge build --brief tests/fixtures/unseen/brief.md --docs tests/fixtures/unseen/docs --unattended --export /tmp/unseen
.venv/bin/forge chat /tmp/unseen/agent_definition.json
.venv/bin/forge eval <agent_id> --split holdout
.venv/bin/forge export <build_id> --out ./out
```

`forge build` without `--unattended` asks the intake questions interactively; `--answers answers.yaml` supplies them.

## Requirement → evidence map

| # | Requirement | Code | Artifact | Test |
|---|---|---|---|---|
| R1 | Intake: ≤5 questions, defaults recorded when unattended, attended pause + timeout | `backend/app/factory/intake.py` | `intake.json` | `tests/integration/test_pipeline_fake.py` |
| R2 | Requirements + groundability guard (verified quotes, contradictions, consequences applied) | `factory/requirements.py`, `factory/groundability.py` | `requirements.json/.md`, `groundability_report.json/.md` | pipeline test asserts the unsupported topic moves to refusal |
| R3 | Agent definition: schema, sectioned prompt, justified tools | `runtime/definition.py`, `factory/generator.py`, `factory/validate.py`, `tools/` | `agent_definition.json`, `system_prompt.md`, `tool_config.json`, `schemas/agent_definition.schema.json` | `test_tools.py`; pipeline test asserts an unjustified tool is rejected |
| R4 | Eval generator: ≥20 verified cases, composition, dev/holdout | `factory/evalgen.py`, `prompts/evalgen/` | `eval_set.json`, `schemas/eval_set.schema.json` | `test_verify_and_chunking.py`, pipeline test |
| R5 | Layered judge, bias defences, calibration | `factory/judge.py`, `factory/evaluate.py` | `initial_evaluation.json`, `final_evaluation.json` (evidence per case) | `test_judge.py` (fabricated quotes rejected, calibration) |
| R6 | Critic decision tree + optimizer with accept/revert | `factory/critic.py`, `factory/optimizer.py` | `iterations/iteration_N.json` | `test_critic.py` (one row per tree branch), `test_report_and_optimizer.py` |
| R7 | Honest report from stored data | `factory/report.py` | `final_report.md`, `scorecard.json`, `llm_usage.json` | `test_report_and_optimizer.py`; pipeline test checks report numbers = scorecard |
| R8 | Generic runner (CLI, playground and evals use the same class) | `runtime/runner.py` | `runtime_smoke.json` | pipeline test (smoke stage) |
| R9 | Two demos produced by the factory | `scripts/synthesize_demo_docs.py`, `prompts/synthesis/` | `artifacts/demo_hr/`, `artifacts/demo_procurement/` | **pending: needs a real LLM run** |

## Demos (synthetic documents)

The demo documents are **synthetic and fictional**: rendered by `scripts/synthesize_demo_docs.py` from the facts in
`prompts/synthesis/demo_specs.yaml` (PDFs via reportlab so the PDF path is exercised; a 150-row parts table from a fixed seed).

- **Staff policy assistant** (`data/demos/hr/`): 3 PDFs. Planted test design: the brief asks for salary bands that no
  document covers (expected: flagged unsupported, moved to refusal), and the carry-forward limit is 5 days in one policy
  and 10 in another (expected: contradiction surfaced with both quotes). Expected tools: none.
- **Parts ordering assistant** (`data/demos/procurement/`): a parts CSV, two terms-of-supply PDFs, an ordering-rules
  Markdown file. Expected tools: `csv_lookup`, `calculator`, `current_datetime`; `weather` rejected.

Results: **not yet produced** (blocked on the LLM key). Whatever the runs score will be committed unchanged.

## How it keeps itself honest
- Quotes, not opinions: every "supported" verdict, contradiction, eval fact and groundedness claim must carry a quote that code finds in the source.
- Deterministic first: numbers, identifiers and keywords are matched in code; the LLM judge is consulted only when that is inconclusive.
- Calibration: before each eval run the judge grades a correct answer, the same answer with a wrong number, and a padded wrong answer. One miss and its verdicts stop counting.
- Holdout: 30% of cases are never shown to the optimizer; a patch that gains on dev but drops holdout by more than one case is reverted.
- Provider failures are never scored: they fail the stage or count as "not run".
- Generality: `scripts/check_generality.py` (in CI and the `.githooks/pre-commit` hook; enable with `git config core.hooksPath .githooks`) fails the build if demo domain words appear in application code.

More: `ARCHITECTURE.md` (design and decisions), `PROJECT_STATE.md` (status), `DEPLOYMENT.md`, `KNOWN_ISSUES.md`.
