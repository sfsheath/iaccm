#!/usr/bin/env bash
# Download a Hugging Face model into the cluster's HF cache. Started in the background on the
# data-transfer node by `iaccm hpc models download <repo-id>`. Resumable: re-running continues
# an interrupted download. Writes a marker under hf/complete/ when finished, which
# `iaccm hpc models list` and `iaccm hpc submit` check.
set -euo pipefail
ROOT="${IACCM_HPC_ROOT:?IACCM_HPC_ROOT not set}"
MODEL="${1:?usage: download_model.sh <hf-repo-id>}"
export HF_HOME="$ROOT/hf"
key="models--${MODEL//\//--}"
mkdir -p "$HF_HOME/complete"
rm -f "$HF_HOME/complete/$key"

echo "downloading $MODEL → $HF_HOME/hub/$key"
"$ROOT/venv/bin/python" - "$MODEL" <<'EOF'
import sys
from huggingface_hub import snapshot_download

from pathlib import Path

path = Path(snapshot_download(sys.argv[1]))
print("snapshot:", path)
# Verify the weights really arrived: sizes through the symlinks, and no empty weight shard.
files = [p for p in path.iterdir() if p.is_file()]
weights = [p for p in files if p.suffix in (".safetensors", ".bin")]
empty = [p.name for p in weights if p.stat().st_size == 0]
total = sum(p.stat().st_size for p in files)
print(f"{len(files)} files, {len(weights)} weight shard(s), {total / 1e9:.1f} GB")
if not weights or empty:
    sys.exit(f"ERROR incomplete download: {len(weights)} weight shard(s); empty: {empty}")
print(f"VERIFIED {total / 1e9:.1f} GB")
EOF
date -u +%FT%TZ > "$HF_HOME/complete/$key"
echo "DONE $MODEL (verified)"
