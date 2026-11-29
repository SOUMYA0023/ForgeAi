<p align="center">
  <img src="docs/banner.svg" alt="ForgeAI: the agent that builds agents" width="100%">
</p>

<p align="center">
  <a href="https://github.com/SOUMYA0023/ForgeAi/actions/workflows/ci.yml"><img src="https://github.com/SOUMYA0023/ForgeAi/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://forgeai-ten-henna.vercel.app"><img src="https://img.shields.io/badge/live_demo-forgeai-FF4F00?style=flat" alt="Live demo"></a>
  <img src="https://img.shields.io/badge/models-3B_open_weights,_local-15161A?style=flat" alt="3B open models, local">
  <img src="https://img.shields.io/badge/tests-47_passing-2E6B3F?style=flat" alt="tests">
  <img src="https://img.shields.io/badge/python-3.11-15161A?style=flat" alt="Python 3.11">
  <img src="https://img.shields.io/badge/next.js-15-15161A?style=flat" alt="Next.js 15">
</p>

<h3 align="center">One paragraph and a folder of documents in.<br>A grounded, tested agent and an honest report out. Unattended.</h3>

<p align="center">
  <a href="#-results-from-real-runs">Results</a> ·
  <a href="#-how-it-catches-itself-lying">How it catches itself lying</a> ·
  <a href="#-demo-documents">Demo documents</a> ·
  <a href="#-run-it-yourself-free-offline">Run it (free)</a> ·
  <a href="#-assignment-checklist">Assignment checklist</a> ·
  <a href="https://forgeai-ten-henna.vercel.app">Live site</a>
</p>

---

ForgeAI interviews the brief, checks whether the documents can actually support what was asked, generates a
declarative agent (sectioned system prompt, retrieval config, **only the tools the brief needs**, output contract),
**writes its own exam from the documents**, grades the agent with a judge that **has to quote its evidence**, patches
what fails (max 3 iterations, **kept only if the numbers improve without hurting the holdout set**), and ships a report
that says **what still fails and why**.

Every stage below ran on **two 3-billion-parameter open models on a laptop** (Llama 3.2 3B as the agent, Qwen 2.5 3B as
the judge, via Ollama). No paid API, no hand-written test cases, no tuning to the demos.

<p align="center">
  <img src="docs/screens/workorder.png" alt="A real work order: stamp, live assembly line, metrics and test tapes" width="100%">
  <br><sub>A real build on the live site: every number, cell and stamp comes from the run. Tapes show cases flipping between iterations.</sub>
</p>

## 📊 Results from real runs

<!-- RESULTS:START -->
| Run | Documents | Tools attached | Gaps → refusal | Contradictions | Eval cases | Initial → final | Holdout | Iterations | Readiness |
|---|---|---|---|---|---|---|---|---|---|
| [Staff policy assistant](artifacts/demo_hr/final_report.md) | 3 policy PDFs | none | salary bands for each job grade | 2 | 28 (12/7/9) | 15/28 → **15/28** | 7/9 | ↩ | `not_ready` |
| [Parts ordering assistant](artifacts/demo_procurement/final_report.md) | parts CSV + 2 terms PDFs + rules MD | `calculator`, `csv_lookup`, `current_datetime` | none | 1 | 24 (9/8/7) | 5/24 → **6/24** | 2/7 | ✓ · ↩ | `not_ready` |
| [IT helpdesk (unseen fixture)](artifacts/unseen_it_helpdesk/final_report.md) | 3 Markdown runbooks | none | none | 0 | 22 (10/5/7) | 10/22 → **14/22** | 3/7 | ✓ · ✓ · ↩ | `not_ready` |
<!-- RESULTS:END -->

<sub>Eval cases = answerable / refusal / edge. Iterations: ✓ accepted, ↩ reverted. Each row links to the full report; every
artifact (requirements, groundability report, agent definition, eval set, per-iteration logs with diffs, scorecards, LLM
usage) is committed in [`artifacts/`](artifacts).</sub>

**No 100% here, on purpose.** These are 3B models; the reports explain every failure. The parts demo is the weakest: a 3B agent driving table lookups and arithmetic over 150 rows is at the edge of what that size can do, and its report breaks down exactly where. The weakest area is refusal
discipline (the small agent answers some questions it should decline), and the reports say so in their
*"What still fails and why"* tables. Earlier runs that exposed factory bugs are kept under `artifacts/*/_previous_runs/`
with notes in each `metadata.json`, so nothing was cherry-picked.

What the factory got right on its own:

<!-- HIGHLIGHTS:START -->
- **Policy demo:** attached **zero tools**, moved *salary bands for each job grade* to refusal, and surfaced **2 verified contradiction(s)** (the planted 5-vs-10-day carry-forward) with quotes from both PDFs.
- **Parts demo:** attached **`calculator`, `csv_lookup`, `current_datetime`** with justifications tied to requirement ids, and rejected `weather`. Final 6/24.
- **Unseen fixture:** the optimizer improved dev **7 → 10 → 11** over 2 accepted iteration(s), reverted the rest, and holdout held at 3/7; final 14/22.
<!-- HIGHLIGHTS:END -->

## 🔍 How it catches itself lying

The assignment's hardest line is *"distrust your own pipeline"*. Each guard below exists because a **real run with
small models showed the failure**:

| What a small model did in a real run | What the factory does now |
|---|---|
| Judge said "not covered" for topics the documents plainly cover | Model only **extracts** a quote; **code decides** coverage from the verified quote plus retrieval evidence |
| Requirements model **copied the prompt's few-shot example** ("calculate the total cost of several services") | Copied items are removed; capabilities must **trace to the brief** before they can justify a tool |
| Judge "answered" questions by quoting merely related text | A quote counts only if code finds it in a passage **and** it covers the question's subject |
| Generated test facts that don't answer their own question | Each key fact must be supported by the quote **and** answer the question (embedding gate) |
| Agent sent tool arguments in the wrong shape | Tool arguments are **normalised by code** before validation; permissions enforced by the runtime |
| A judge could pass anything | Before every eval run the judge grades **3 calibration controls** (correct / wrong number / padded); one miss → it is benched and deterministic checks decide |
| Answers can sound right and be wrong | Facts checked **one at a time** with deterministic number/identifier matching first; every LLM verdict must **quote the answer span**; every claim must quote the **retrieved context** |
| An empty model reply could look like "no" | Empty replies are **provider errors**, never verdicts; outages count as "not run", never as agent failures |
| Optimizer could overfit the eval set | It sees **dev failures only**; a patch is accepted only if dev improves **and holdout drops ≤ 1**; every change is a logged JSON patch with a redline |

Bias defences for LLM-as-judge: a different model family from the agent (self-preference), facts judged one at a time
with length ignored and over-long answers penalised (verbosity), shuffled fact and passage order (position).

<details>
<summary><b>See the groundability guard and an optimizer revision sheet</b></summary>
<br>
<img src="docs/screens/groundability.png" alt="Coverage matrix with exclusions box" width="100%">
<sub>Topic × document coverage. ■ = quote verified by code in that document. The uncovered topic sits in the Exclusions box and becomes a refusal rule.</sub>
<br><br>
<img src="docs/screens/optimisation.png" alt="Revision sheet with redline diff and ACCEPTED stamp" width="100%">
<sub>An optimizer iteration: the failures it targeted, the redline of the prompt section it rewrote, dev/holdout before and after, accepted or reverted.</sub>
</details>

## 🏭 What happens to a brief

```mermaid
flowchart LR
  A[Brief + docs] --> B[Ingest<br/>parse · chunk · embed]
  B --> C[Intake<br/>≤5 questions or<br/>default assumptions]
  C --> D[Requirements]
  D --> E{Groundability guard<br/>verified quotes}
  E -- gaps → refusal<br/>conflicts → rules --> F[Generate agent<br/>prompt · retrieval · tools]
  F --> G[Generate evals<br/>≥20, verified, dev/holdout]
  G --> H[Judge<br/>calibrated, quote-backed]
  H --> I{Critic<br/>classify failures}
  I -- targeted patch --> J[Re-evaluate<br/>accept or revert]
  J -- ≤3 iterations --> H
  J --> K[Honest report<br/>+ runnable agent]
```

Failures are classified by a **deterministic decision tree** into the four categories the brief names (retrieval miss,
prompt defect, hallucination, wrong refusal); the LLM only writes the diagnosis and picks from operators allowed for that
category (e.g. raise `top_k`, re-chunk, rewrite one prompt section, raise or lower the relevance gate).

## 📁 Demo documents

All demo documents are **synthetic and fictional** (allowed by the brief), rendered by
[`scripts/synthesize_demo_docs.py`](scripts/synthesize_demo_docs.py) from the facts in
[`prompts/synthesis/demo_specs.yaml`](prompts/synthesis/demo_specs.yaml). PDFs are real PDFs (reportlab) so the PDF
path is exercised.

| Demo | Brief | Documents | Planted on purpose |
|---|---|---|---|
| Staff policy assistant | [`brief.md`](data/demos/hr/brief.md) | [Leave & holidays](data/demos/hr/docs/leave_and_holidays_policy.pdf) · [Travel & expenses](data/demos/hr/docs/travel_and_expense_policy.pdf) · [Working hours & conduct](data/demos/hr/docs/working_hours_and_conduct_policy.pdf) | Brief asks for **salary bands** no document covers · **5 vs 10 days** leave carry-forward contradiction |
| Parts ordering assistant | [`brief.md`](data/demos/procurement/brief.md) | [Parts list CSV, 150 rows](data/demos/procurement/docs/spare_parts_list.csv) · [Nordic Marine terms](data/demos/procurement/docs/nordic_marine_supply_terms.pdf) · [Hellas Spares terms](data/demos/procurement/docs/hellas_spares_terms.pdf) · [Ordering rules](data/demos/procurement/docs/procurement_rules.md) | Needs table lookups, totals and dates → expects `csv_lookup`, `calculator`, `current_datetime`, **not** `weather` · exchange rate referenced but never given |
| IT helpdesk (unseen fixture) | [`brief.md`](backend/tests/fixtures/unseen/brief.md) | [3 runbooks](backend/tests/fixtures/unseen/docs) | Different domain and format (Markdown), used to prove generality |

A CI check fails the build if demo words (`HR`, `leave`, `procurement`, `supplier`, …) appear anywhere in application code.

## 🚀 Run it yourself (free, offline)

```bash
brew install ollama && ollama pull llama3.2:3b && ollama pull qwen2.5:3b
OLLAMA_CONTEXT_LENGTH=8192 OLLAMA_NUM_PARALLEL=2 OLLAMA_MAX_LOADED_MODELS=2 ollama serve   # separate terminal
cd backend && uv venv --python 3.11 && uv pip install -e ".[dev]" && cd ..                  # needs Postgres + pgvector
scripts/forge_local.sh build --brief path/to/brief.md --docs path/to/docs --unattended --export out/
```

Then `scripts/forge_local.sh chat out/agent_definition.json` to talk to the generated agent (citations, tool calls and
refusals shown), or `scripts/forge_local.sh doctor` to check every dependency. Without `--unattended` the intake
questions are asked in the terminal; `--answers answers.yaml` supplies them. A full build takes ~25–40 minutes on an
M2 laptop; larger models are two environment variables away (`AGENT_MODEL`, `JUDGE_MODEL`, any OpenAI-compatible endpoint).

**Web app:** [forgeai-ten-henna.vercel.app](https://forgeai-ten-henna.vercel.app) shows the committed runs and lets you
chat with the demo agents. It runs on free hosting (Render + Neon + Vercel) and a free hosted model capped at 50
requests per day, so heavy use or full new builds belong on the local setup above. Locally: `docker compose up --build`.

## ✅ Assignment checklist

| # | Requirement | Where it lives | Evidence |
|---|---|---|---|
| 1 | Intake interviewer: ≤5 questions, CLI dialogue, structured requirements | [`factory/intake.py`](backend/app/factory/intake.py), [`requirements.py`](backend/app/factory/requirements.py) | `intake.json`, `requirements.md` in each run |
| 2 | Groundability guard at the requirements stage | [`factory/groundability.py`](backend/app/factory/groundability.py) | `groundability_report.md` (coverage matrix, exclusions, contradictions with quotes) |
| 3 | Declarative agent: prompt, chunking/retrieval, justified tools, output contract | [`factory/generator.py`](backend/app/factory/generator.py), [`schemas/agent_definition.schema.json`](schemas/agent_definition.schema.json) | `agent_definition.json`, `system_prompt.md`, `tool_config.json` (incl. rejected tools) |
| 4 | Generated eval set ≥20 with grounding; generation prompts committed | [`factory/evalgen.py`](backend/app/factory/evalgen.py), [`prompts/evalgen/`](prompts/evalgen) | `eval_set.json` (source doc, key facts, verified quote, dev/holdout split, quality-gate log) |
| 5 | Judge with bias defences + deterministic checks | [`factory/judge.py`](backend/app/factory/judge.py) | per-case evidence in `final_evaluation.json`; calibration result in each report |
| 6 | Critic-optimizer: 4 failure categories, targeted fixes, ≤3 iterations, every change logged | [`factory/critic.py`](backend/app/factory/critic.py), [`optimizer.py`](backend/app/factory/optimizer.py) | `iterations/iteration_N.json` (diagnosis, JSON patch + diff, targets, before/after, accepted/reverted) |
| 7 | Honest report: what still fails and why | [`factory/report.py`](backend/app/factory/report.py) | `final_report.md`, `scorecard.json` (numbers injected from stored results only) |
| 8 | Generic runner that loads any definition (CLI or UI) | [`runtime/runner.py`](backend/app/runtime/runner.py) | `forge chat <definition.json>`, the web playground, and the eval engine all use it |
| 9 | Two full demonstrations, committed in full | [`artifacts/demo_hr`](artifacts/demo_hr), [`artifacts/demo_procurement`](artifacts/demo_procurement) | plus the unseen fixture run in [`artifacts/unseen_it_helpdesk`](artifacts/unseen_it_helpdesk) |

**Stretch goals:** ✅ human checkpoint (pause after groundability to edit and approve requirements, API + UI) ·
✅ budget enforcement with early stopping (calls / tokens / minutes; an iteration that flips none of its targets is reverted
without a full re-run) · ✅ web UI and free-tier hosting · ⬜ prompt tournament · ⬜ factory-vs-human baseline · ⬜ regression mode.

## 🧰 Under the hood

**Backend:** Python 3.11, FastAPI, Postgres + pgvector (hybrid dense + full-text search with reciprocal rank fusion),
fastembed `bge-small-en-v1.5`, a Postgres-backed job queue, resumable stages (a crashed build restarts where it stopped),
one OpenAI-compatible adapter for any provider, JSON repair for small-model output. No LangChain or agent framework: the
orchestrator is a small explicit state machine. **Frontend:** Next.js 15, a "work order" design (stamps, an assembly
line driven by live build events in 3D, test tapes, redline revision sheets), live progress over SSE.
**Tools:** CSV lookup (DuckDB, parameterised), calculator (AST, no `eval`), Open-Meteo weather, current date.

More: [ARCHITECTURE.md](ARCHITECTURE.md) (design, thresholds and why) · [KNOWN_ISSUES.md](KNOWN_ISSUES.md) (honest limits) ·
[DEPLOYMENT.md](DEPLOYMENT.md) · [PROJECT_STATE.md](PROJECT_STATE.md).

## ⚠️ Known limits

- 3B models are the floor, not the target: refusal discipline and edge cases (ambiguity, false premises) are where they
  fail most. The factory reports this; it does not hide it.
- Run-to-run variance is real at this size (the policy demo scored 17/28 in one run and 15/28 in the next; both are committed).
- The judge can flag two real quotes as a contradiction when they don't actually conflict (seen in the parts demo).
- Scanned PDFs are rejected (OCR is out of scope).
