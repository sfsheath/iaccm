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

export PATH="$PATH:/share/apps/apptainer/bin"   # Torch's install location
APPT="$(command -v apptainer || command -v singularity)"
export HF_HOME="$ROOT/hf" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
# vLLM / Triton / FlashInfer JIT caches default to ~/.cache (Apptainer binds $HOME), and Torch's
# $HOME quota is 50 GB / 30k inodes — keep them on scratch with the weights.
export VLLM_CACHE_ROOT="$ROOT/cache/vllm" TRITON_CACHE_DIR="$ROOT/cache/triton" \
  XDG_CACHE_HOME="$ROOT/cache/xdg"
mkdir -p "$VLLM_CACHE_ROOT" "$TRITON_CACHE_DIR" "$XDG_CACHE_HOME"
NGPU="$(nvidia-smi -L | wc -l)"
# Ingest sends at most WORKERS (default 8) requests at once, so vLLM's default of 1024 concurrent
# sequences only wastes memory. On hybrid models (Qwen3.5: linear-attention/Mamba layers) it is
# fatal: each sequence needs a Mamba cache block, and 2×H200 holds ~815 for Qwen3.5-122B-A10B.
# VLLM_ARGS comes after, so `--max-num-seqs N` there overrides this.
PORT=$((20000 + SLURM_JOB_ID % 20000))   # distinct per job, in case two share a node

# shellcheck disable=SC2086  # VLLM_ARGS is intentionally word-split
"$APPT" exec --nv --bind "$ROOT" "$ROOT/containers/vllm.sif" \
  vllm serve "$MODEL" \
    --host 127.0.0.1 --port "$PORT" \
    --tensor-parallel-size "$NGPU" \
    --max-model-len "$MAX_MODEL_LEN" \
    --limit-mm-per-prompt '{"image": 12}' \
    --max-num-seqs "${MAX_NUM_SEQS:-64}" \
    ${VLLM_ARGS:-} \
  > "$RUN_DIR/vllm-${SLURM_JOB_ID}.log" 2>&1 &
VLLM_PID=$!
trap 'kill "$VLLM_PID" 2>/dev/null || true; wait "$VLLM_PID" 2>/dev/null || true' EXIT

echo "waiting for vLLM on :$PORT …"
for _ in $(seq 1 240); do   # up to 40 min (first load of large weights can be slow)
  if curl -sf "http://127.0.0.1:$PORT/health" >/dev/null; then break; fi
  if ! kill -0 "$VLLM_PID" 2>/dev/null; then
    echo "ERROR: vLLM exited during startup; last lines of its log:"
    tail -n 40 "$RUN_DIR/vllm-${SLURM_JOB_ID}.log"
    exit 1
  fi
  sleep 10
done
curl -sf "http://127.0.0.1:$PORT/health" >/dev/null || { echo "ERROR: vLLM never became healthy"; exit 1; }
echo "vLLM ready at $(date -u +%FT%TZ)"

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
