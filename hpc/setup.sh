#!/usr/bin/env bash
# Cluster-side setup for the IACCM HPC ingest option. Started by `iaccm hpc setup` from your
# machine — you don't run this by hand. Idempotent: safe to re-run.
#
#   setup.sh env        Python 3.13 venv with iaccm + huggingface_hub   (login node, quick)
#   setup.sh container  pull the vLLM container image to a .sif   (submitted as a Slurm CPU job)
#
# Needs IACCM_HPC_ROOT (the remote root, e.g. /scratch/<netid>/iaccm).
set -euo pipefail
ROOT="${IACCM_HPC_ROOT:?IACCM_HPC_ROOT not set}"
step="${1:-env}"

mkdir -p "$ROOT"/{corpus,hf/complete,containers,runs,logs,tmp}
chmod 700 "$ROOT"   # corpus PDFs and rendered pages stay readable by you only

case "$step" in
  env)
    export PATH="$HOME/.local/bin:$PATH"
    export UV_CACHE_DIR="$ROOT/tmp/uv-cache"   # keep caches out of the small home quota
    if ! command -v uv >/dev/null; then
      echo "installing uv → ~/.local/bin"
      curl -LsSf https://astral.sh/uv/install.sh | sh
    fi
    [ -x "$ROOT/venv/bin/python" ] || uv venv --python 3.13 "$ROOT/venv"
    uv pip install --python "$ROOT/venv/bin/python" -e "$ROOT/code" "huggingface_hub>=0.30"
    echo "python env ready: $ROOT/venv"
    ;;
  container)
    export PATH="$PATH:/share/apps/apptainer/bin"   # Torch's install location
APPT="$(command -v apptainer || command -v singularity || true)"
    if [ -z "$APPT" ]; then
      echo "ERROR: apptainer/singularity not found on $(hostname)"; exit 1
    fi
    # Unpack on node-local disk: scratch is NFSv4 with ACL xattrs (system.nfs4_dacl) that the
    # unprivileged unpacker cannot clear. Only the layer cache and the finished .sif live on scratch.
    unset SINGULARITY_CACHEDIR SINGULARITY_TMPDIR
    export APPTAINER_CACHEDIR="$ROOT/tmp/apptainer-cache"
    export APPTAINER_TMPDIR="${IACCM_LOCAL_TMP:-${SLURM_TMPDIR:-${TMPDIR:-/tmp}}}/iaccm-build-$USER"
    rm -rf "$APPTAINER_TMPDIR"; mkdir -p "$APPTAINER_TMPDIR"
    trap 'rm -rf "$APPTAINER_TMPDIR"' EXIT
    free_gb=$(df -Pk "$APPTAINER_TMPDIR" | awk 'NR==2 {print int($4/1048576)}')
    echo "local build space: ${free_gb} GB free in $APPTAINER_TMPDIR"
    if [ "$free_gb" -lt 30 ]; then
      echo "ERROR: need ~30 GB free on local disk to build; set IACCM_LOCAL_TMP to a bigger local dir"
      exit 1
    fi
    image="${VLLM_IMAGE:-docker://vllm/vllm-openai:latest}"
    echo "pulling $image (several GB; this takes a while) …"
    "$APPT" pull --force "$ROOT/containers/vllm.sif.part" "$image"
    mv -f "$ROOT/containers/vllm.sif.part" "$ROOT/containers/vllm.sif"
    echo "DONE container ready: $ROOT/containers/vllm.sif"
    ;;
  *)
    echo "usage: setup.sh env|container"; exit 2
    ;;
esac
