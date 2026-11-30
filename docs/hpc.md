# Ingest on the NYU HPC (Torch)

The ingest path (reading typology PDFs into the catalog): run an
open vision-language model (default `Qwen/Qwen3.5-122B-A10B`, BF16 on 2×B200) on a Torch GPU node.
Ingest uses open-weight models only (owner, 2026-11-30): `iaccm ingest` defaults to `vllm` with
Qwen 3.5-122B (`IACCM_MODEL_INGEST_*`). Claude's part in ingest is setup and review in chat.
Identification (`iaccm ui` / `iaccm id`) defaults to Claude, with Featherless open models as the
alternative; `iaccm hpc eval` measures open models on the eval cases.

Everything is started from your own machine. Under the hood each Slurm job starts a vLLM server and
runs the ordinary `iaccm ingest` live path against it (`--provider vllm`), writing to its own run
directory on scratch; `fetch` copies the results back and merges them into `bundle/catalog.jsonl`.
No git is involved — code and PDFs go over with rsync.

## One-time setup

1. **ssh** — in `~/.ssh/config` (PIN once per 12 h per host; Torch login nodes have varying host keys):

   ```
   Host torch
     HostName login.torch.hpc.nyu.edu
   Host torch-dtn
     HostName dtn.torch.hpc.nyu.edu
   Host torch torch-dtn
     User <netid>
     ControlMaster auto
     ControlPath ~/.ssh/cm-%C
     ControlPersist 12h
     StrictHostKeyChecking no
     UserKnownHostsFile /dev/null
     LogLevel ERROR
   ```

   Large transfers (PDFs, model weights) go through the data-transfer node, as NYU asks; code
   sync and job submission go through the login node.

2. **`.env`** — at least `IACCM_HPC_ACCOUNT=torch_pr_…` (from `my_slurm_accounts`). Other
   `IACCM_HPC_*` settings (GPU, time, model, …) are in `.env.example`.

3. Open both connections (`ssh torch`, `ssh torch-dtn` — PIN each), then:

   ```bash
   iaccm hpc setup              # code sync + Python env; starts the vLLM container pull (background)
   iaccm hpc sync-corpus        # PDFs → cluster
   iaccm hpc models download    # default model (or: iaccm hpc models download Qwen/Qwen3.5-122B-A10B)
   iaccm hpc status             # watch the container pull and the download finish
   ```

## Each run — one command

```bash
iaccm hpc run hayes-1972 --section "Late Roman C Ware"    # defaults: Qwen3.5-122B-A10B, 2×B200
```

Model/GPU notes: the 122B MoE in BF16 is ~244 GB of weights, so it needs two GPUs (2×B200 =
360 GB leaves ample KV cache; 2×H200 = 282 GB works but is tight — use `IACCM_HPC_CONSTRAINT=h200`).
Qwen3.5 is a hybrid (linear-attention) model: vLLM needs one cache block per concurrent sequence,
so the job caps `--max-num-seqs` at 64 (`MAX_NUM_SEQS`); ingest only sends `WORKERS` (8) at once.
`--model Qwen/Qwen3.6-27B --gpus 1` remains the small, fast option.

B200 access: Torch's B200s belong to stakeholder groups; other accounts reach them only through
the preemption partitions, so B200 jobs are submitted preemptible (`IACCM_HPC_PREEMPT=auto`). A
preempted job is requeued and resumes from its finished pages; preemption is possible after 30
minutes of runtime, so a long section may restart (and reload the model) more than once.

`run` syncs code, downloads the model if needed (and waits), submits, follows the jobs with a
progress line per minute, copies the results back and prints `iaccm hpc compare` against the
Claude records. It merges nothing unless you add `--merge`. Ctrl-C only stops watching; re-run the
same command to resume following (running jobs are not resubmitted).

## Each run — step by step

```bash
iaccm hpc submit hayes-1972                      # one GPU job per section
iaccm hpc submit hayes-1972 --section "Late Roman C Ware" --model Qwen/Qwen3.5-122B-A10B
iaccm hpc status
iaccm hpc log hayes-1972 -f                      # tail the job log (page progress); --vllm for the model server
iaccm hpc fetch hayes-1972                       # copy back + merge (idempotent)
iaccm hpc submit hayes-1972 --section "Late Roman C Ware" --model Qwen/Qwen3.5-122B-A10B --gpus 2
iaccm hpc fetch hayes-1972 --model Qwen/Qwen3.5-122B-A10B --dry-run   # results are kept per model
iaccm hpc fetch hayes-1972 --replace             # replace this book's records instead of unioning
iaccm hpc cancel hayes-1972
```

- **Sources** are `sources/<slug>/run.yaml` (page ranges, per-section ware; the PDF and profile
  are in the same folder). Adding one is a new folder (`docs/adding-a-typology.md`). Ranges marked "check" in those files were inferred, not verified.
- **Resume**: re-submitting a section skips pages already done (so a failed or timed-out job just
  gets re-submitted); `--redo` discards that section's earlier remote results first.
- **Models**: `iaccm hpc models list | download <id> | remove <id>`. Weights live in scratch
  (`hf/`); jobs load them offline.
- **Provenance**: every record carries `extracted_by` (`vllm:<model>` / `anthropic:<model>`), so
  Claude- and Qwen-read records stay distinguishable after merging.

## Quality gate

Open models are generally weaker than Claude at plate reading. Before relying on a model, run one
section, `fetch --dry-run`, and compare against Claude's records (`iaccm show <id>`), then the
ingest-quality checks (`pytest -m ingest`) and `iaccm eval`.

## Notes

- Torch deletes scratch files after 60 days of inactivity (not backed up). That covers model
  weights, the container, and run results not yet fetched: `fetch` promptly — `index/hpc/` and
  `bundle/catalog.jsonl` on your machine are the durable copies. After a long gap, re-run
  `iaccm hpc setup` / `iaccm hpc models download` (both resume or skip what is still there).
- Nothing large goes to `$HOME` (50 GB / 30k-inode quota): weights (`HF_HOME`), the vLLM /
  Triton / FlashInfer compile caches, and the uv and Apptainer caches all live under the scratch
  root.
- Source PDFs on the cluster sit in a directory readable only by you (`chmod 700`).
- `--workers` (default 8, `IACCM_HPC_WORKERS`) is the number of concurrent pages per job; vLLM
  batches them on the GPU. The same flag also works for local live ingest.

## Identification evals on Torch

```bash
iaccm hpc eval ars_hayes_67            # one case; omit ids for every case in eval/cases/
iaccm hpc eval --model Qwen/Qwen3.6-27B --gpus 1
```

One GPU job (`hpc/eval.sbatch`): starts vLLM (shared startup in `hpc/vllm_up.sh`), runs
`iaccm eval --provider vllm` on the same node against the catalogue and fixtures synced with the
code, then copies `results.jsonl` back — appended to the local `index/eval/results.jsonl`, so HPC
and earlier runs sit side by side — and prints the PASS/FAIL report. Context window 65536
(`IACCM_HPC_EVAL_MAX_MODEL_LEN`): an identification sends the sherd photo, up to 10 drawings and
the candidate text. Time limit 1 h (`IACCM_HPC_EVAL_TIME`). Run dir:
`/scratch/<netid>/iaccm/evals/<model>/<timestamp>/`.

## Observed run times (for estimates)

Informal log: add a row after each run. Times are wall clock from `iaccm hpc run` / `status`;
"load" = job start → first page done (mostly reading the weights), "pages" = after that.
"pp/min" is the steady rate once pages flow. All rows: workers 8, `max_num_seqs` 64.

| Date | Book / section | Pages | Model | GPUs (node) | Queue | Load | Pages | pp/min | Notes |
|---|---|---|---|---|---|---|---|---|---|
| 2026-11-23 | Hayes / LRC | 48 | Qwen3.5-122B-A10B | 2×H200 | — | ~16 min to crash | — | — | vLLM failed at startup (`max_num_seqs` 1024 > Mamba blocks); fixed |
| 2026-11-23 | Hayes / LRC | 48 | Qwen3.5-122B-A10B | 2×B200 (gb004) | ~8 min | ~14 min | ~3 min | ~16 | 1 image/page; weights read at ~330 MB/s (19 s per 6 GB shard) |
| 2026-11-23 | Keay / Pilot | 16 spreads | Qwen3.5-122B-A10B | 2×B200 | ~1 min | ~11 min | ~1–2 min | — | 2 images/page (previous-page context) |
| 2026-11-23 | Keay / Typology | 163 spreads | Qwen3.5-122B-A10B | 2×B200 (gb004) | ~9 min (Resources) | ~2 min | ~5 min | ~33 | 2 images/page; 16 min submit→done; fast load probably because gb004 still had the weights in its OS file cache from earlier runs |
| 2026-11-30 | Hayes / ARS (redo) | 198 | Qwen3.5-122B-A10B | 2×B200 (gb003) | ~12 min | ~28 min | ~5 min | ~40 | 3 images/page (previous + next); slow load: 40–60 s per shard |
| 2026-11-30 | DICOCER / African wares | 23 | Qwen3.5-122B-A10B | 2×B200 | ~10 min | ~25 min | ~2 min | — | 1 image/page; p.196 failed on bbox format (fixed, redone later) |
| 2026-11-30 | DICOCER / Remaining | 477 | Qwen3.5-122B-A10B | 2×B200 | ~6 min | ~4 min | ~24 min | ~20 | 2 images/page (next-page context); 34 min submit→done; ran alongside the 1-page redo |

Rules of thumb so far (2×B200, Qwen3.5-122B-A10B):
- **Load** dominates small runs: ~11–14 min on a node that has not seen the weights, ~2–3 min on
  one that has (not controllable through Slurm). Preemption repeats it.
- **Pages** are cheap: ~15–35 pages (or spreads) per minute, so a 150-page section is ~5–10 min.
- So batch work into fewer, longer jobs (several sections per job) rather than many short ones.
