# KNOWN_ISSUES

Honest list, updated at each phase gate.

## Open
- **No real-provider run yet.** Every stage has run end to end only with the scripted test LLM (`tests/integration/test_pipeline_fake.py`), which proves wiring and resume, not quality. Real runs are blocked on `LLM_API_KEY`.
- **Groq free-tier limits.** `llama-3.1-8b-instant` on the free tier allows ~30 requests and ~6k tokens per minute; a full build makes roughly 150–250 calls, so on the free tier a build can take much longer than 12 minutes and may end on the wall-clock budget. Set `LLM_RPM_LIMIT` / `LLM_TPM_LIMIT` to the real account limits; the token bucket then paces calls instead of failing.
- **Judge model id.** `JUDGE_MODEL` defaults to `qwen/qwen3-32b` (a different family from Llama). `forge doctor` and `/health/ready` check the provider's `/models` list; if it is not offered, set another non-Llama model.
- **Final evaluation is not a second run.** It reuses the accepted version's full dev+holdout run to save budget; run-to-run variance at temperature 0.2 is therefore not measured.
- **Groundedness and fact checks are strict.** Quote verification is verbatim/near-verbatim (≥0.9); correct paraphrases with no quotable span can be marked unsupported. This under-counts passes rather than over-counting.
- **Reading is public.** Any visitor can list builds, read artifacts and chat with completed agents (rate-limited). Uploaded documents of non-demo builds are therefore visible to anyone with the URL. Creating and steering builds requires `FORGE_ACCESS_CODE`.
- **Rate limits are per process and in memory** (one uvicorn worker by design); they reset on restart.
- **OCR is out of scope.** Image-only PDFs are rejected with a message.
- **Manual definition edits are not re-evaluated automatically.** The UI says so when a version is saved.
- **Free-host cold starts.** Render free instances sleep after ~15 minutes idle; the first request can take ~1 minute (model is baked into the image, so no download).

## Dependency audit
- Not run yet (`pip-audit`, `npm audit`); scheduled for T4.
