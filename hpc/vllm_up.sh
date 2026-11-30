#!/usr/bin/env bash
# Start a vLLM OpenAI-compatible server for $MODEL on this GPU node and wait until it is healthy.
# SOURCED (not run) by hpc/ingest.sbatch and hpc/eval.sbatch, so PORT, VLLM_PID and the EXIT trap
# that stops the server live in the calling job's shell.
# Needs: ROOT RUN_DIR MODEL MAX_MODEL_LEN [VLLM_ARGS] [MAX_NUM_SEQS].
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
