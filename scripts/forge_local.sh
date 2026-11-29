#!/bin/sh
# Run any `forge` command against small open models served locally by Ollama (no API key, no cost).
#   ollama pull llama3.2:3b && ollama pull qwen2.5:3b
#   OLLAMA_CONTEXT_LENGTH=8192 OLLAMA_NUM_PARALLEL=2 OLLAMA_MAX_LOADED_MODELS=2 ollama serve
#   scripts/forge_local.sh build --brief path/brief.md --docs path/docs --unattended --export out/
# Override models with AGENT_MODEL / JUDGE_MODEL; the judge should be a different model family.
ROOT=$(cd "$(dirname "$0")/.." && pwd)
# Robust even if site-packages .pth files are skipped (macOS can flag them hidden)
export PYTHONPATH="$ROOT/backend${PYTHONPATH:+:$PYTHONPATH}"
export LLM_BASE_URL=http://localhost:11434/v1 LLM_API_KEY=ollama
export JUDGE_BASE_URL=http://localhost:11434/v1 JUDGE_API_KEY=ollama
export AGENT_MODEL=${AGENT_MODEL:-llama3.2:3b} JUDGE_MODEL=${JUDGE_MODEL:-qwen2.5:3b}
export LLM_RPM_LIMIT=${LLM_RPM_LIMIT:-600} LLM_TPM_LIMIT=${LLM_TPM_LIMIT:-2000000} EVAL_CONCURRENCY=${EVAL_CONCURRENCY:-2}
export LLM_TIMEOUT_SECONDS=${LLM_TIMEOUT_SECONDS:-240}
export BUDGET_MAX_CALLS=${BUDGET_MAX_CALLS:-600} BUDGET_MAX_MINUTES=${BUDGET_MAX_MINUTES:-180}
exec "$ROOT/backend/.venv/bin/forge" "$@"
