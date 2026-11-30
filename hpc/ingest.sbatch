#!/usr/bin/env bash
#SBATCH --nodes=1
#SBATCH --ntasks=1
# One IACCM ingest section on a GPU node. Submitted by `iaccm hpc submit` (account, GPU, time,
# memory and job.env are set there) — you don't sbatch this by hand.
#
# 1. start a vLLM OpenAI-compatible server for $MODEL on this node (weights from $ROOT/hf, offline)
# 2. wait until it is healthy
# 3. run the ordinary `iaccm ingest` live path against it (--provider vllm), writing to $RUN_DIR
# 4. stop vLLM (also on failure/cancel) — nothing is left holding the GPU
set -euo pipefail
# shellcheck disable=SC1090
source "${JOB_ENV:?JOB_ENV not set}"   # ROOT RUN_DIR PDF PAGES SOURCE WARE MODEL WORKERS RESUME …

echo "job ${SLURM_JOB_ID} on $(hostname) at $(date -u +%FT%TZ)"
echo "  $SOURCE  $PDF  pp.$PAGES  ${WARE:+ware=$WARE}"
echo "  model $MODEL  workers $WORKERS  resume $RESUME"
mkdir -p "$RUN_DIR"
rm -f "$RUN_DIR/COMPLETE"

# shellcheck disable=SC1091
source "$ROOT/code/hpc/vllm_up.sh"   # sets PORT; stops vLLM on EXIT

# shellcheck disable=SC1091
source "$ROOT/venv/bin/activate"
cd "$ROOT/code"
export IACCM_ROOT="$ROOT/code" \
       IACCM_CORPUS_DIR="$ROOT/corpus" \
       IACCM_BUNDLE_DIR="$RUN_DIR/bundle" \
       IACCM_INDEX_DIR="$RUN_DIR/index" \
       IACCM_LOG_DIR="$RUN_DIR/index/logs" \
       IACCM_MODEL_BASE_URL="http://127.0.0.1:$PORT/v1"

args=(ingest "$ROOT/corpus/$PDF" --source "$SOURCE" --pages "$PAGES"
      --provider vllm --model "$MODEL" --workers "$WORKERS")
[ -n "${WARE:-}" ] && args+=(--ware "$WARE")
# a requeued (preempted) job always resumes, even if the first attempt was a --redo
[ "${RESUME:-1}" = "0" ] && [ "${SLURM_RESTART_COUNT:-0}" = "0" ] && args+=(--no-resume)
iaccm "${args[@]}"

date -u +%FT%TZ > "$RUN_DIR/COMPLETE"
echo "done at $(date -u +%FT%TZ)"
