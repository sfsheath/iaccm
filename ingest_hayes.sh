#!/usr/bin/env bash
# Re-ingest Hayes 1972 with Claude (Batch API), STAGED: each ware section is written to its own
# folder under index/hayes-reingest/, so bundle/catalog.jsonl is untouched until you swap it in.
#
#   bash ingest_hayes.sh            # ingest every section into the staging area (resumable:
#                                   # re-run after an interruption and finished pages are skipped)
#   bash ingest_hayes.sh --swap     # replace Hayes in bundle/catalog.jsonl with the staged records
#
# Late Roman C is NOT re-ingested: the new-prompt pilot (index/hpc/hayes-1972/claude-opus-4-8/
# late-roman-c-ware) already covers it and is included in the swap.
# Ranges are PDF pages (printed page + 26; the "hayes" source rule stores the printed number).
# Excludes the ARS decoration/stamp pages (printed 211-302) on purpose.

set -u
cd "$(dirname "$0")"   # run from the repo root so the relative paths resolve

PDF="sources/hayes-1972/Hayes_1972_Late Roman Pottery.pdf"
STAGE="index/hayes-reingest"
LRC_PILOT="index/hpc/hayes-1972/claude-opus-4-8/late-roman-c-ware/bundle/catalog.jsonl"

slug() { echo "$1" | iconv -f utf-8 -t ascii//TRANSLIT | tr 'A-Z' 'a-z' | sed -E 's/[^a-z0-9]+/-/g; s/^-|-$//g'; }

if [ "${1:-}" = "--swap" ]; then
  files=("$STAGE"/*/bundle/catalog.jsonl)
  [ -e "${files[0]}" ] || { echo "nothing staged in $STAGE"; exit 1; }
  [ -f "$LRC_PILOT" ] || { echo "missing Late Roman C pilot: $LRC_PILOT"; exit 1; }
  echo "staged sections:"; for f in "${files[@]}" "$LRC_PILOT"; do echo "  $f  ($(wc -l < "$f") records)"; done
  read -r -p "Replace every Hayes record in bundle/catalog.jsonl with these? [y/N] " ok
  [ "$ok" = "y" ] || { echo "nothing changed"; exit 0; }
  uv run iaccm forget-source "Hayes_1972_Late Roman Pottery.pdf" &&
  uv run iaccm merge-catalog "${files[@]}" "$LRC_PILOT" &&
  uv run iaccm apply-rules hayes-1972 &&
  echo "=== Hayes swapped in. Review with: git diff --stat bundle/catalog.jsonl ==="
  exit $?
fi

run() {  # run() "<ware>" "<pdf-pages>"
  local ware="$1" pages="$2" dir
  dir="$STAGE/$(slug "$ware")"
  echo
  echo "=================================================================="
  echo "=== $ware  (pp. $pages)  →  $dir ==="
  echo "=================================================================="
  IACCM_BUNDLE_DIR="$dir/bundle" IACCM_INDEX_DIR="$dir/index" \
    uv run iaccm ingest "$PDF" --source hayes-1972 --ware "$ware" --pages "$pages" --batch \
    || echo "  ! '$ware' exited non-zero — continuing; re-run this script later to finish it."
}

run "African Red Slip Ware"          39-236
run "Tripolitanian Red Slip Ware"    329-335
run "Çandarlı Ware"                  342-348
# Late Roman C Ware 349-396: covered by the pilot (see header)
run "Cypriot Red Slip Ware"          397-412
run "Egyptian Red Slip Ware"         413-425
run "Gaulish Terra Sigillata Grise"  426-430
run "Other Late Roman Wares"         431-446

echo
echo "=== Hayes staged in $STAGE. Check it, then: bash ingest_hayes.sh --swap ==="
