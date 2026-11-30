#!/usr/bin/env bash
#SBATCH --nodes=1
#SBATCH --ntasks=1
# IACCM identification evals on a GPU node. Submitted by `iaccm hpc eval` (account, GPU, time,
# memory and job.env are set there) — you don't sbatch this by hand.
#
# 1. start vLLM for $MODEL on this node (hpc/vllm_up.sh)
# 2. run `iaccm eval $CASES --provider vllm` against it: the same live identification path, the
#    synced catalogue (code/bundle) and fixtures (code/eval), source PDFs from $ROOT/corpus
# 3. results.jsonl + this log land in $RUN_DIR; `iaccm hpc eval` copies them back
set -euo pipefail
# shellcheck disable=SC1090
source "${JOB_ENV:?JOB_ENV not set}"   # ROOT RUN_DIR MODEL CASES MAX_MODEL_LEN [VLLM_ARGS]

echo "job ${SLURM_JOB_ID} on $(hostname) at $(date -u +%FT%TZ)"
echo "  eval  model $MODEL  cases ${CASES:-all}"
mkdir -p "$RUN_DIR"
rm -f "$RUN_DIR/COMPLETE" "$RUN_DIR/EXIT"

# shellcheck disable=SC1091
source "$ROOT/code/hpc/vllm_up.sh"   # sets PORT; stops vLLM on EXIT

# shellcheck disable=SC1091
source "$ROOT/venv/bin/activate"
cd "$ROOT/code"
export IACCM_ROOT="$ROOT/code" \
       IACCM_CORPUS_DIR="$ROOT/corpus" \
       IACCM_INDEX_DIR="$RUN_DIR/index" \
       IACCM_LOG_DIR="$RUN_DIR/index/logs" \
       IACCM_MODEL_BASE_URL="http://127.0.0.1:$PORT/v1"

# shellcheck disable=SC2086  # CASES is a space-separated id list (empty = every case)
set +e
iaccm eval ${CASES:-} --provider vllm --model "$MODEL"
rc=$?
set -e
echo "$rc" > "$RUN_DIR/EXIT"
date -u +%FT%TZ > "$RUN_DIR/COMPLETE"
echo "eval exit $rc; done at $(date -u +%FT%TZ)"
