# KNOWN_ISSUES

Honest list, updated after the real runs on 2026-11-29.

## Model-quality limits (3B local models)
- **The committed runs use 3B models** (llama3.2:3b agent, qwen2.5:3b judge) because they run free on an 8 GB laptop.
  The pipeline was designed for 7–9B models; with 3B models the agent's refusal discipline is the weakest area
  (it answers some questions it should refuse). Larger models only change two env vars.
- **3B judges are not trusted on their own.** Several defences exist because real runs showed specific failures:
  a 3B judge called plainly covered topics "unsupported"; another quoted merely related text as an "answer";
  the requirements model copied the prompt's few-shot example. Each is now caught by code (see ARCHITECTURE.md).
- **Optimizer patches can overfit.** A section rewrite can encode a wrong example (seen in the policy demo:
  a rewritten refusal rule listed an answerable question as unanswerable). The holdout split and the
  "holdout may drop by at most one case" rule limit this; the redline in the report makes it visible.
- **Contradiction false positives.** The judge can pair two real quotes that do not actually conflict
  (seen in the parts demo: a rules sentence naming a preferred supplier vs. table rows listing other suppliers).
  Both quotes are verified, but "conflict" is still the model's judgement.
- **Strict grounding checks** can mark correct paraphrases unverified; they under-count rather than over-count.

## Process
- **Re-runs are labelled.** Unseen fixture runs 1–2 and parts-demo run 1 exposed factory bugs; they are kept under
  `artifacts/*/_previous_runs/` and every committed run's `metadata.json` says why it exists.
- **Final evaluation is not a second run.** It reuses the accepted version's full dev+holdout run to save budget,
  so run-to-run variance is not measured.

## Hosting
- **Live site LLM quota.** The hosted backend uses OpenRouter free models: 50 requests/day for accounts that have
  bought less than $10 of credits. Chatting with the seeded demo agents works within that; starting a full new build
  on the live site will stop when the daily quota ends. Full builds run locally with `scripts/forge_local.sh`.
- **Render free tier** sleeps after ~15 minutes idle; the first request takes ~30–60 s.
- **Reading is public.** Anyone can browse builds and chat with completed agents (rate-limited). Starting or steering
  builds needs `FORGE_ACCESS_CODE`.
- **Rate limits are in-memory** (one worker by design) and reset on restart.

## Scope
- OCR is out of scope; scanned PDFs are rejected with a message.
- Manual definition edits create a new version but are not re-evaluated automatically.
- Stretch goals not built: prompt tournament, factory-vs-human baseline, regression mode.

## Dependency audit (2026-11-29)
- `pip-audit`: no known vulnerabilities.
- `npm audit --omit=dev`: one advisory in the PostCSS copy bundled inside Next.js (build-time only, no untrusted CSS).
