# Session handoff — resume here

_Last updated: 2026-11-23 (evening). Replaces the June 2026 handoff (Hayes re-ingest — since done
on HPC)._

## State

- **Uncommitted work in the tree** (a long session; review with `git status` / `git diff`, then
  commit). Highlights below. Last full `pytest` on the Mac: 128 passed (before the Keay work);
  since then only checked in a sandbox where the remaining failures are environmental.
- **Catalogue**: `bundle/catalog.jsonl` = 1433 records. **Keay 1984 merged** today (244). Backup of
  the pre-Keay catalogue: `index/catalog.before-keay.jsonl`.
- **HPC**: default ingest model Qwen/Qwen3.5-122B-A10B on 2×B200 (`b200`, preemptible
  automatically). Commands: `iaccm hpc run|status|log|fetch|compare`. Timing log: `docs/hpc.md` →
  Observed run times.

## ▶ Next actions (in order)

1. **Commit** the session's work (see list below).
2. **Concordance ("the mapper")** — plan in `docs/plans/concordance.md` (DICOCER ids as keys).
   Build the proposer + checker first, review A-AFR (Africana I–IV, Tripolitana, Keay-numbered
   Late African types). Open decisions listed at the end of that plan.
3. **Hayes LRC**: re-run with page context to confirm the specimen fix, then `fetch --replace`:
   `caffeinate -i uv run iaccm hpc run hayes-1972 --section "Late Roman C Ware" --redo`.
4. **~10 new typologies** this week, each through the 5-stage process in
   `docs/adding-a-typology.md` (survey in chat → encode → pilot → full run → eval), one dossier per
   book in `sources/<slug>/`. Bartoloni 1988 was surveyed in chat (not encoded): text pages with
   "Tipo B 7" headings, plates PDF 66–84 labelled "B 7".
5. **Before the big rerun of everything**: several sections per HPC job (amortize the model
   load), `iaccm audit <typology>` (flag specimen runs, header-less ids, text-only / drawing-only
   records), DICOCER ware codes for Peacock / Sciallano, multiple drawings per record.
6. **Identification evals on open models**: interactive 2×B200 session (OOD or `srun`), `vllm
   serve` + `iaccm eval --provider vllm` on the same node. Qwen3.6-27B failed `ars_hayes_67`;
   122B untested for identification.

## What changed this session (uncommitted)

- Retrieval: tie-break by the archaeologist's own words + ware interleave; no ware fills >75% of
  the 120 visible candidates; ≤7 of 10 drawing slots per ware; Keay citation canonicalization.
- Model client: context-length retry; Qwen thinking off for vllm/featherless.
- Ingest: `prev_page_context`, `id_with_ware`, `default_ware`, `rules` (per-book deterministic
  clean-up, `ingest/source_rules.py`); Hayes prompt (sub-types, specimens, stamps); Keay profile.
- HPC: 122B/B200 defaults, preemption, `max_num_seqs` 64, caches on scratch, `hpc log`,
  `hpc compare` prefix-only matches, rules applied at fetch/compare.
- `iaccm survey`; docs: five-stage process, patterns and traps, dossiers (`sources/<slug>/README.md`),
  timing log, concordance plan.
- Claude baseline LRC: `Type C`–`H` renamed `Form 3C`–`3H`.
- Eval cases: `ars_hayes_67.yaml` is still a STUB (FILL IN lines); Dn9.11 founding case still
  to add.
