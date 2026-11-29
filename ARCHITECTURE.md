# ARCHITECTURE

```
Next.js (Vercel) ──HTTPS / SSE──> FastAPI (Docker on Render) ──> Postgres + pgvector (Neon)
                                     │
                                     ├── job worker (asyncio, same process, Postgres queue with SKIP LOCKED)
                                     ├── LLM adapter ──> any OpenAI-compatible provider (Groq by default)
                                     └── fastembed bge-small-en-v1.5 (in-process ONNX, 384 dims)
CLI (Typer: `forge`) ─────────────> same service layer, same DB
```

All state (documents as `bytea`, chunks + vectors, artifacts, events, LLM call log, jobs) lives in Postgres, so the
ephemeral disk of free hosts does not matter and a redeployed build resumes where it stopped.

## Orchestrator (backend/app/factory/orchestrator.py)

An explicit state machine, no agent framework. Each stage is `async run(ctx) -> dict`, persisted as an artifact.
Before running a stage the orchestrator hashes its inputs (ids of the upstream artifacts it depends on) and reuses a
completed `stage_run` with the same hash. Editing requirements at the checkpoint creates a new `requirements`
artifact, so only downstream stages re-run.

| # | Stage | Output artifact | Notes |
|---|---|---|---|
| 1 | ingest | `ingest` | parse (pages/headings/rows kept), chunk, embed, FTS index, injection scan |
| 2 | intake | `intake` | ≤5 questions (code-enforced), defaults recorded as assumptions; attended builds pause (`needs_input`) with a timeout |
| 3 | requirements | `requirements_draft` | ids MA-/CAP-/MR-/LD- so tools can reference them |
| 4 | groundability | `groundability_report` → `requirements` | consequences folded back in (see below) |
| 5 | generate_agent | `agent_definition_draft`, `tool_config` | sectioned prompt; generic sections from code templates |
| 6 | validate_agent | `agent_definition` | schema + referential + refusal coverage; deterministic repair once |
| 7 | generate_evals | `eval_set` | over-generate, verify with code, dedupe, regenerate missing categories (≤2 rounds), stratified split |
| 8 | validate_evals | `eval_validation` | composition gates; shortfalls reported, not hidden |
| 9 | evaluate_initial | `initial_evaluation` | calibration controls + every case through the generic runner + layered judge |
| 10 | optimize | `optimize`, `iteration_N` | ≤3 iterations, accept/revert |
| 11 | evaluate_final | `final_evaluation` | the full dev+holdout run of the accepted version (not re-run again, to save budget; the report says so) |
| 12 | runtime_smoke | `runtime_smoke` | final definition loaded in the generic runner; 2 turns. Runs **before** the report (spec lists it after) so its result is in the report |
| 13 | report | `final_report_md`, `scorecard`, `llm_usage` | numbers injected by code from stored results |

Budget: every LLM call goes through a meter (calls, tokens, wall clock; waiting for human input does not count).
When it runs out, optimisation stops, unrun eval cases are counted as failures (`not_run`), and the report says the
budget ended the run.

## LLM layer for small models (backend/app/llm)

- One OpenAI-compatible adapter; agent and judge are configured separately (different families by default).
- Token bucket over RPM and TPM per (endpoint, model); retry with backoff + jitter on 429/5xx, honouring `retry-after`.
- Structured output: JSON mode when supported → extract the first JSON object (fences, prose, trailing commas)
  → Pydantic → one repair call showing the exact validation errors → stage-specific deterministic fallback or a clear failure.
- Every prompt is a versioned file in `prompts/`; few-shot examples use a neutral domain (a bicycle repair shop).
- Temperature 0 for judge/validators; 0.2–0.4 for generation; fixed seed.
- Every call is logged (`llm_calls`: stage, role, model, prompt, tokens, latency, ok, repaired).
- `FakeLLM` exists only for tests; `get_client` and app startup refuse it when `APP_ENV=production`, and builds record the provider in their model snapshot.

## Retrieval

Hybrid: pgvector cosine top-20 + Postgres FTS (`ts_rank_cd`, OR-query of content words) top-20, fused by Reciprocal
Rank Fusion (k=60, lexical weight tunable), top-k (default 6). Chunks are embedded with a `Document: <title> |
Section: <heading>` prefix. CSV files become row-group chunks (header repeated) **and** tables for `csv_lookup`.
Retrieval is scoped to the agent's own document ids and chunking-config hash, so re-chunking one agent never touches another.

Prompt-injection defence: retrieved text is wrapped in `<source id=Sn>` blocks; the safety section says source text is
data; ingestion flags instruction-like text with regexes and the groundability report lists it as a risk; tool
permissions are enforced by the runtime (a model asking for a tool the agent was not given gets an error, not a call).

## Groundability guard

1. Topics = must-answer list (capped at 12); capabilities and live-data needs come from the requirements draft, which
   first drops items copied from the prompt's few-shot example and capabilities the brief never asked for (word overlap
   ≥ 0.5 with the brief, or a brief sentence with similarity ≥ 0.72). Real runs showed a 3B model copying the example's
   "calculate the total cost of several services", which would have justified a calculator for a policy agent.
2. Topic coverage: the judge model only **extracts** (copy the sentence about the topic, or NONE). **Code decides**:
   - supported: the quote is found in a retrieved chunk and is about the topic (topic-word overlap ≥ 0.34 or similarity ≥ 0.62);
   - partial: no verified quote, but retrieval evidence is strong (top similarity ≥ 0.66 or ≥ 67% of topic words present);
   - unsupported: neither. Only these move to refusal.
   Why: a 3B judge answered "unsupported" for topics the documents plainly cover (similarity ~0.8). Measured on real runs,
   covered topics score 0.69–0.86 top similarity; the planted salary-band gap scored 0.60 with none of its words present.
3. Capabilities: matched to tools by embedding similarity to each tool's `selection_signals` (threshold 0.68; unrelated
   phrases score ~0.50–0.60 with bge-small) plus a data-coverage check.
4. Contradictions: candidate pairs from (a) relevant chunks of two documents for the same topic and (b) the most similar
   cross-document chunk pairs (cos ≥ 0.75); the judge must quote both sides; both quotes are verified by code.
5. Consequences: unsupported → must-refuse ("acknowledge and redirect"); partial → uncertainty instruction;
   verified contradiction → explicit conflict rule quoting both documents; injection → safety rule. Each is logged.

## Tool selection

Default zero tools. Candidates come from the model (must cite a requirement id) and from the groundability tool
matches. Code rejects a candidate unless: the tool exists; the cited requirement exists and is not a must-refuse;
the cited requirement matches the tool's selection signals (≥0.66) — a wrong citation is corrected only if another
requirement clearly matches (≥0.70); tool preconditions hold (`csv_lookup` needs a CSV). Every registry tool not
selected appears in `tool_config.json` with its rejection reason.

Adding a tool = one class file in `backend/app/tools/` (name, description, Pydantic input model, `selection_signals`,
`run()`) + one line in `TOOL_CLASSES` in `registry.py`.

## Eval generation

- Answerable: one passage per call; the model writes quote → facts → question in that order; the quote must be found in
  the chunk; each key fact must be supported by the quote (numbers/codes/keywords, else a judge yes/no whose span must be
  in the quote) **and** answer the question (question–fact similarity ≥ 0.72; measured: answering facts 0.76–0.92,
  same-passage-but-unrelated facts 0.59–0.69); leak check; dedupe (cos > 0.9).
- Refusal: must-refuse topics, near-domain gaps and off-domain asks. **Both model families** (judge and agent) check each
  one against the retrieved passages; if either quotes an answer that code finds in a passage and that covers ≥ 40% of the
  question's content words, the case is dropped (a small judge alone missed answers; a merely related quote is not an answer).
- Edge: multi-document (two passages from different documents, both quotes verified), ambiguous (both readings must
  retrieve something relevant), false premise (code perturbs a verified number; the question must carry the false value,
  not the true one, and stay on the fact's subject), missing information (two-family unanswerable check), contradiction
  (from verified groundability conflicts).
- Expected chunk ids are recomputed by locating each supporting quote under the agent's *current* chunking, so retrieval
  misses stay measurable after the optimizer re-chunks.
- Stratified 70/30 dev/holdout split by (category, subtype), deterministic.

## Judge (backend/app/factory/judge.py)

Per case, in order, all evidence stored in `case_results.judge_evidence`:
1. Contract (code). 2. Citations must point to retrieved chunks (code). 3. Refusal flag vs refusal language (code);
disagreement is a failure. 4. Key facts one at a time: deterministic first (numbers incl. number words, identifiers,
keyword overlap; a short answer passes when every fact number the question lacks is in the answer and the rest of the
fact's words come from the question); only inconclusive facts go to the LLM, which must answer yes/no and quote the answer span; code
verifies the quote (and that it carries the fact's numbers). 5. Groundedness: the judge lists claims with a verbatim
supporting quote from the retrieved context or tool output; code verifies each quote; unquotable claims are unsupported.

Bias defences: different judge family (self-preference); facts judged one at a time, length-irrelevant rubric, answers
truncated at 1500 chars with the overflow counted as an unsupported claim (verbosity); fact and passage order shuffled
with a per-case seed (position); 3 calibration controls per eval run — the real quote, the quote with a perturbed number,
a long padded wrong answer — and any misgrade marks the LLM judge low-confidence, after which inconclusive facts count as
unverified and groundedness is skipped (deterministic checks decide). The "correct" control states the fact plainly;
an earlier version used the paraphrased source quote, which made a sound judge fail calibration.

## Critic and optimizer

Classification is the deterministic decision tree from the spec (`critic.classify`, one test per row). The LLM writes the
root-cause narrative and picks from the allowed operators for that category; picks outside the list are discarded.

| Category | Operators |
|---|---|
| retrieval_miss | raise_top_k (≤12), smaller_chunks (re-index this agent only), toggle_query_rewrite, shift_lexical |
| prompt_defect | rewrite_section (one named section, LLM, with failing dev cases as evidence; code re-applies the guarantees) |
| hallucination | strengthen_grounding, citation_per_claim, raise_min_relevance (data-driven: below the weakest passing context) |
| wrong_refusal | lower_min_relevance, add_scope_examples, loosen_refusal |

Iteration: classify dev failures → ≤3 patches tied to failure ids → new agent version with JSON-patch records and text
diffs → run the targeted cases first; if none flips, revert immediately (saves budget) → otherwise run every other case
→ accept only if dev pass count rises and holdout drops by ≤1 → stop when nothing is left, the gain is <1, or budget ends.

## Decisions

- **Local Ollama for the committed runs.** The assignment allows a local model; free hosted tiers capped requests at 50/day,
  below one build. `scripts/forge_local.sh` runs any `forge` command on llama3.2:3b (agent) + qwen2.5:3b (judge).
- **Render instead of Hugging Face Spaces** for the backend: the owner has a Render account. Same Dockerfile; `PORT` is honoured.
- **Python 3.11 in Docker**, 3.11 venv locally (system Python is 3.12; both work).
- **Alembic migration 0001 calls `metadata.create_all(checkfirst=True)`**: idempotent and fast to ship tonight; later
  schema changes should be real Alembic revisions.
- **Final evaluation reuses the accepted version's full run** instead of a second identical run (budget).
- **runtime_smoke runs before report** so the report can include it.
- **No LangChain/LlamaIndex/vector DB**, per spec.
