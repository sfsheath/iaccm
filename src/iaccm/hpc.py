"""``iaccm hpc …`` — the optional NYU HPC (Torch) ingest backend, driven from your own machine.

Everything here is orchestration: it syncs code/corpus with rsync, starts work over ssh, and merges
results back. The extraction itself is the ordinary ``iaccm ingest`` live path, run inside a Slurm
job against a vLLM server (``--provider vllm``) — the same code that runs locally against Claude.
See docs/hpc.md for the workflow.

Hosts are ``~/.ssh/config`` aliases (``IACCM_HPC_HOST`` / ``IACCM_HPC_DTN_HOST``); with a
ControlMaster connection open, nothing here prompts. Without one, ssh asks for the device PIN in
this terminal. Nothing in this module uses git.

Remote layout (``<root>`` = ``IACCM_HPC_REMOTE_ROOT``; default
``${SCRATCH:-/scratch/$USER}/iaccm``)::

    <root>/code/          rsync mirror of this working tree (no .git, .env, PDFs, caches)
    <root>/corpus/        your source PDFs (flat; from sources/*/ locally)
    <root>/venv/          Python 3.13 env with iaccm + huggingface_hub
    <root>/containers/    vllm.sif
    <root>/hf/            HF_HOME — downloaded model weights
    <root>/runs/<typology>/<model>/<section>/   one job's output: bundle/catalog.jsonl, index/, logs
    <root>/logs/          background tasks (container pull, model downloads)
"""

from __future__ import annotations

import re
import shlex
import subprocess
import time
import unicodedata
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

import typer
import yaml
from pydantic import BaseModel, Field

from .config import get_settings

if TYPE_CHECKING:
    from .catalog.models import FormRecord

app = typer.Typer(help="Run ingest on the NYU HPC (Torch) with an open model — see docs/hpc.md.")
models_app = typer.Typer(help="Model weights on the cluster: list, download, remove.")
app.add_typer(models_app, name="models")

# Never sent to the cluster: secrets, VCS, local envs/caches, and the corpus (synced separately).
_CODE_EXCLUDES = [
    ".git", ".env", ".env.*", ".venv", ".cache", "index", "tmp", "corpus", ".gradio",
    "__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache", ".DS_Store", "*.plate.png",
    "*.pdf",  # source PDFs live in sources/<slug>/ too; they go via sync-corpus
]


# --- run specs ---------------------------------------------------------------------------------

class Section(BaseModel):
    name: str
    pages: str  # page spec as `iaccm ingest --pages` takes it
    ware: str | None = None  # forced onto every form (`--ware`), for section-organized books


class RunSpec(BaseModel):
    """``sources/<slug>/run.yaml``: what to ingest for one source. Adding a source to the HPC path
    is a new spec file, not code."""

    slug: str = ""
    source: str = ""  # ingest profile slug; defaults to the spec's slug
    pdf: str = ""  # PDF file name; defaults to the profile's `pdf`
    pages: str | None = None  # whole-book range when there are no sections
    sections: list[Section] = Field(default_factory=list)

    def all_sections(self) -> list[Section]:
        if self.sections:
            return self.sections
        if self.pages:
            return [Section(name="all", pages=self.pages)]
        raise ValueError(f"run spec {self.slug!r} has neither `pages` nor `sections`")


_NO_DECOMPOSE = str.maketrans({"ı": "i", "ø": "o", "ß": "ss", "æ": "ae", "œ": "oe", "ł": "l"})


def slugify(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.translate(_NO_DECOMPOSE))
    ascii_ = folded.encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_.lower()).strip("-") or "section"


def spec_paths() -> dict[str, Path]:
    """Every run spec: ``sources/<slug>/run.yaml``, keyed by source slug."""
    sources = get_settings().sources_path
    return {p.parent.name: p for p in sorted(sources.glob("*/run.yaml"))}


def load_spec(slug: str) -> RunSpec:
    path = get_settings().sources_path / slug / "run.yaml"
    if not path.exists():
        known = ", ".join(spec_paths()) or "(none)"
        raise typer.BadParameter(f"no run spec sources/{slug}/run.yaml; known: {known}")
    spec = RunSpec.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    spec.slug = slug
    spec.source = spec.source or slug
    if not spec.pdf:
        from .ingest.profiles import get_profile

        spec.pdf = get_profile(spec.source).pdf or ""
    if not spec.pdf:
        raise typer.BadParameter(f"{slug}: no `pdf` in run.yaml or profile.yaml")
    spec.all_sections()  # validate early
    return spec


def pick_sections(spec: RunSpec, wanted: list[str] | None) -> list[Section]:
    secs = spec.all_sections()
    if not wanted:
        return secs
    out: list[Section] = []
    for w in wanted:
        hit = [s for s in secs if w.lower() in (s.name.lower(), slugify(s.name))]
        if not hit:
            names = "; ".join(s.name for s in secs)
            raise typer.BadParameter(f"no section {w!r} in {spec.slug}; sections: {names}")
        out.extend(h for h in hit if h not in out)
    return out


def page_count(pages: str) -> int:
    from .cli import _parse_pages

    return len(_parse_pages(pages))


# --- ssh / rsync plumbing ----------------------------------------------------------------------

def _hosts() -> tuple[str, str]:
    h = get_settings().hpc
    return h.host, h.dtn_host


def _check_master(host: str) -> None:
    """Note (don't fail) when no shared ssh connection is open — ssh will then ask for the PIN."""
    r = subprocess.run(["ssh", "-O", "check", host], capture_output=True, text=True)
    if r.returncode != 0:
        typer.echo(f"note: no open shared connection to {host!r}; ssh may ask for the device PIN.")


def remote(host: str, script: str, *, check: bool = True, capture: bool = False,
           stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    """Run a bash script on ``host`` (login shell, so $SCRATCH etc. are set)."""
    cmd = ["ssh", host, "bash -lc " + shlex.quote(script)]
    r = subprocess.run(cmd, text=True, input=stdin, capture_output=capture)
    if check and r.returncode != 0:
        if capture and r.stderr:
            typer.echo(r.stderr.rstrip(), err=True)
        typer.echo(f"error: remote command on {host!r} failed (exit {r.returncode}).", err=True)
        raise typer.Exit(1)
    return r


@cache
def remote_root() -> str:
    configured = get_settings().hpc.remote_root
    if configured:
        return configured.rstrip("/")
    host, _ = _hosts()
    r = remote(host, 'echo "${SCRATCH:-/scratch/$USER}/iaccm"', capture=True)
    root = r.stdout.strip().splitlines()[-1]
    if not root.startswith("/"):
        typer.echo(f"error: could not resolve the remote root (got {root!r}).", err=True)
        raise typer.Exit(1)
    return root


def rsync(src: str, dst: str, *extra: str) -> None:
    cmd = ["rsync", "-az", *extra, src, dst]
    r = subprocess.run(cmd)
    if r.returncode != 0:
        typer.echo(f"error: rsync failed (exit {r.returncode}): {' '.join(cmd)}", err=True)
        raise typer.Exit(1)


def sync_code() -> None:
    host, _ = _hosts()
    root = remote_root()
    remote(host, f"mkdir -p {shlex.quote(root)}/code && chmod 700 {shlex.quote(root)}")
    excludes = [a for e in _CODE_EXCLUDES for a in ("--exclude", e)]
    rsync(f"{get_settings().root}/", f"{host}:{root}/code/", "--delete", *excludes)
    typer.echo(f"code synced → {host}:{root}/code")
    _migrate_legacy_runs()


def _migrate_legacy_runs() -> None:
    """Older runs lived at runs/<typology>/<section>/; move them under the model that produced
    them (read from their job.env) so results of different models sit side by side."""
    host, _ = _hosts()
    r = shlex.quote(remote_root())
    remote(host, f"""
for d in {r}/runs/*/*/; do
  [ -f "$d/job.env" ] || continue
  m=$( . "$d/job.env"; echo "$MODEL" | tr 'A-Z' 'a-z' | sed -E 's/[^a-z0-9]+/-/g; s/^-//; s/-$//')
  [ -n "$m" ] || continue
  typ=$(basename "$(dirname "$d")"); sec=$(basename "$d")
  mkdir -p {r}/runs/"$typ"/"$m" && mv "$d" {r}/runs/"$typ"/"$m"/"$sec" &&
    echo "moved earlier run $typ/$sec → $typ/$m/$sec"
done
true""")


def _env_file(values: dict[str, str]) -> str:
    return "".join(f"{k}={shlex.quote(v)}\n" for k, v in values.items())


def _model_key(model: str) -> str:
    """HF cache folder name for a repo id (``Qwen/Qwen3.6-27B`` → ``models--Qwen--Qwen3.6-27B``)."""
    return "models--" + model.replace("/", "--")


# --- commands ----------------------------------------------------------------------------------

@app.command()
def setup(
    skip_container: bool = typer.Option(
        False, "--skip-container", help="Don't (re)pull the vLLM container."
    ),
) -> None:
    """One-time (re-runnable) cluster setup: sync code, build the Python env, and submit a short
    Slurm CPU job that builds the vLLM container (too big for the login node's limits).

    Then: `iaccm hpc sync-corpus`, `iaccm hpc models download`, and `iaccm hpc status` to watch."""
    host, _ = _hosts()
    _check_master(host)
    sync_code()
    root = shlex.quote(remote_root())
    remote(host, f"IACCM_HPC_ROOT={root} bash {root}/code/hpc/setup.sh env")
    if not skip_container:
        h = get_settings().hpc
        if not h.account:
            typer.echo("error: set IACCM_HPC_ACCOUNT in .env to build the container.", err=True)
            raise typer.Exit(1)
        opts = " ".join(shlex.quote(o) for o in (
            f"--account={h.account}", "--job-name=iaccm-container", "--cpus-per-task=8",
            "--mem=32G", "--time=02:00:00", f"--output={remote_root()}/logs/container.log",
            f"--export=ALL,IACCM_HPC_ROOT={remote_root()},VLLM_IMAGE={h.vllm_image}",
        ))
        out = remote(
            host, f"mkdir -p {root}/logs && sbatch --parsable {opts} {root}/code/hpc/setup.sh "
            "container", capture=True,
        )
        job = out.stdout.strip().splitlines()[-1] if out.stdout.strip() else "?"
        typer.echo(f"container build submitted as job {job} (log: logs/container.log); "
                   "`iaccm hpc status`.")
    typer.echo("setup done. Next: `iaccm hpc sync-corpus` and `iaccm hpc models download`.")


def _background(host: str, name: str, command: str) -> None:
    """Start ``command`` detached on ``host`` (survives logout); output → <root>/logs/<name>.log."""
    root = shlex.quote(remote_root())
    log = f"{root}/logs/{name}.log"
    remote(
        host,
        # mkdir must be its own statement: `a && b &` would background the whole list and keep
        # this ssh session attached until the task finishes.
        f"mkdir -p {root}/logs; nohup setsid bash -c {shlex.quote(command)} "
        f"> {log} 2>&1 < /dev/null & echo started",
    )
    typer.echo(f"started '{name}' in the background on {host} (log: {log}); `iaccm hpc status`.")


@app.command(name="sync-corpus")
def sync_corpus(
    only: list[str] = typer.Argument(None, help="Specific PDF file names (default: all *.pdf)."),
) -> None:
    """Copy your source PDFs (sources/*/*.pdf, and any in corpus/) to the cluster's corpus/ (via
    the data-transfer node; incremental)."""
    from .ingest.pdf import local_pdf, local_pdfs

    _, dtn = _hosts()
    _check_master(dtn)
    found = {n: local_pdf(n) for n in only} if only else {p.name: p for p in local_pdfs()}
    missing = [n for n, p in found.items() if p is None]
    if missing:
        typer.echo(f"error: no such PDF in sources/ or corpus/: {', '.join(missing)}", err=True)
        raise typer.Exit(1)
    pdfs = [p for p in found.values() if p is not None]
    root = remote_root()
    remote(dtn, f"mkdir -p {shlex.quote(root)}/corpus && chmod 700 {shlex.quote(root)}")
    for p in pdfs:
        rsync(str(p), f"{dtn}:{root}/corpus/")
        typer.echo(f"  {p.name}")
    typer.echo(f"{len(pdfs)} PDF(s) → {dtn}:{root}/corpus")


@models_app.command("download")
def models_download(
    model: str = typer.Argument(None, help="Hugging Face repo id (default IACCM_HPC_MODEL)."),
) -> None:
    """Download a model's weights to the cluster (background job on the data-transfer node;
    resumable — re-run the same command after an interruption)."""
    _, dtn = _hosts()
    _check_master(dtn)
    model = model or get_settings().hpc.model
    root = shlex.quote(remote_root())
    _background(
        dtn, f"download-{slugify(model)}",
        f"IACCM_HPC_ROOT={root} bash {root}/code/hpc/download_model.sh {shlex.quote(model)}",
    )


@models_app.command("list")
def models_list() -> None:
    """Show the models on the cluster, their size, and whether the download finished."""
    host, _ = _hosts()
    root = shlex.quote(remote_root())
    remote(host, f"""
cd {root}/hf/hub 2>/dev/null || {{ echo "no models downloaded yet"; exit 0; }}
for d in models--*; do
  [ -d "$d" ] || {{ echo "no models downloaded yet"; break; }}
  id="${{d#models--}}"; id="${{id//--//}}"
  if [ -e {root}/hf/complete/"$d" ]; then state=ready; else state=incomplete; fi
  printf "%-10s %8s  %s\\n" "$state" "$(du -sh "$d" 2>/dev/null | cut -f1)" "$id"
done""")


@models_app.command("remove")
def models_remove(
    model: str = typer.Argument(..., help="Hugging Face repo id to delete from the cluster."),
    yes: bool = typer.Option(False, "--yes", help="Don't ask for confirmation."),
) -> None:
    """Delete a model's weights from the cluster to free scratch space."""
    if not yes:
        typer.confirm(f"Delete {model} from the cluster?", abort=True)
    host, _ = _hosts()
    root = remote_root()
    key = shlex.quote(_model_key(model))
    r = shlex.quote(root)
    remote(host, f"rm -rf {r}/hf/hub/{key} {r}/hf/complete/{key} && echo removed {key}")


def _preflight(spec: RunSpec, model: str, *, need_model: bool = True) -> list[str]:
    """What a job needs that is not on the cluster yet (empty list = ready)."""
    host, _ = _hosts()
    r = shlex.quote(remote_root())
    pdf_q, key_q = shlex.quote(spec.pdf), shlex.quote(_model_key(model))
    check_model = (
        f'[ -e {r}/hf/complete/{key_q} ] ||\n'
        f'  echo "model {model} not downloaded — run: iaccm hpc models download {model}"\n'
        if need_model else ""
    )
    pre = remote(host, f"""
[ -x {r}/venv/bin/iaccm ] || echo "python env missing — run: iaccm hpc setup"
[ -s {r}/containers/vllm.sif ] || echo "vLLM container missing — run: iaccm hpc setup (and wait)"
[ -f {r}/corpus/{pdf_q} ] || echo "{spec.pdf} not on the cluster — run: iaccm hpc sync-corpus"
{check_model}true""", capture=True)
    return [ln for ln in pre.stdout.splitlines() if ln.strip()]


def _job_name(spec: RunSpec, section: Section, model: str) -> str:
    return f"iaccm-{spec.slug}-{slugify(section.name)}-{slugify(model)}"[:120]


def _run_dir(spec: RunSpec, section: Section, model: str) -> str:
    return f"{remote_root()}/runs/{spec.slug}/{slugify(model)}/{slugify(section.name)}"


def _submit_sections(
    spec: RunSpec, secs: list[Section], model: str, gres: str, mem: str, redo: bool
) -> list[tuple[Section, str]]:
    """Submit one job per section; a section whose job is already queued/running is attached to
    instead of submitted twice. Returns (section, job id) pairs."""
    h = get_settings().hpc
    host, _ = _hosts()
    root = remote_root()
    r = shlex.quote(root)
    queued = remote(host, 'squeue --me -h -o "%i %j"', capture=True).stdout.split("\n")
    by_name = {ln.split()[1]: ln.split()[0] for ln in queued if len(ln.split()) == 2}
    jobs: list[tuple[Section, str]] = []
    for s in secs:
        name = _job_name(spec, s, model)
        if name in by_name and not redo:
            typer.echo(f"{spec.slug}/{slugify(s.name)}: already queued/running as job "
                       f"{by_name[name]} — following it")
            jobs.append((s, by_name[name]))
            continue
        run_dir = _run_dir(spec, s, model)
        rd = shlex.quote(run_dir)
        if redo:
            remote(host, f"rm -rf {rd}/bundle {rd}/index {rd}/COMPLETE")
        env = _env_file({
            "ROOT": root, "RUN_DIR": run_dir, "PDF": spec.pdf, "PAGES": s.pages,
            "SOURCE": spec.source, "WARE": s.ware or "", "MODEL": model,
            "WORKERS": str(h.workers), "RESUME": "0" if redo else "1",
            "MAX_MODEL_LEN": str(h.max_model_len), "VLLM_ARGS": h.vllm_args,
        })
        sb = _sbatch_opts(name, run_dir, gres, mem, h.time)
        out = remote(
            host,
            f"mkdir -p {rd} && cat > {rd}/job.env && "
            f"sbatch --parsable {sb} {r}/code/hpc/ingest.sbatch",
            stdin=env, capture=True,
        )
        job = out.stdout.strip().splitlines()[-1] if out.stdout.strip() else "?"
        typer.echo(f"submitted {spec.slug}/{slugify(s.name)} pp.{s.pages} ({model}) → job {job}")
        jobs.append((s, job))
    return jobs


def _sbatch_opts(name: str, run_dir: str, gres: str, mem: str, time_limit: str) -> str:
    """The sbatch options every IACCM GPU job shares (quoted, ready for the command line)."""
    h = get_settings().hpc
    opts = [
        f"--account={h.account}", f"--job-name={name}",
        f"--gres={gres}", f"--time={time_limit}", f"--mem={mem}",
        f"--cpus-per-task={h.cpus}", f"--output={run_dir}/slurm-%j.out",
        f"--export=ALL,JOB_ENV={run_dir}/job.env",
    ]
    if h.constraint:
        opts.append(f"--constraint={h.constraint}")
    if h.partition:
        opts.append(f"--partition={h.partition}")
    if _preemptible(h.preempt, h.constraint):
        # Torch's B200s are stakeholder-owned: other accounts reach them only through the
        # preemption partitions. Requeue is safe — ingest resumes from its finished pages, and an
        # eval simply reruns.
        opts.append("--comment=preemption=yes;preemption_partitions_only=yes;requeue=true")
    return " ".join(shlex.quote(o) for o in opts)


def _preemptible(preempt: str, constraint: str) -> bool:
    """``IACCM_HPC_PREEMPT``: yes | no | auto (= on when the constraint asks for B200s)."""
    p = preempt.strip().lower()
    if p in ("yes", "true", "1"):
        return True
    if p in ("no", "false", "0"):
        return False
    return "b200" in constraint.lower()


def _resources(gpus: int | None, mem: str | None) -> tuple[str, str]:
    h = get_settings().hpc
    gres = f"gpu:{gpus}" if gpus else h.gres
    return gres, mem or ("128G" if gpus and gpus > 1 else h.mem)


def _require_account() -> None:
    if not get_settings().hpc.account:
        typer.echo("error: set IACCM_HPC_ACCOUNT in .env (e.g. torch_pr_1465_general).", err=True)
        raise typer.Exit(1)


_SECTION_OPT = typer.Option(None, "--section", help="Only this section (repeatable; name or slug).")
_MODEL_OPT = typer.Option(None, "--model", help="HF model id (default IACCM_HPC_MODEL).")
_GPUS_OPT = typer.Option(
    None, "--gpus", min=1,
    help="GPUs per job (default from IACCM_HPC_GRES). vLLM splits the model across them — "
    "e.g. --gpus 2 for Qwen/Qwen3.5-122B-A10B on H200s.",
)
_MEM_OPT = typer.Option(
    None, "--mem", help="Host memory per job (default IACCM_HPC_MEM; 128G when --gpus > 1)."
)


@app.command()
def submit(
    typology: str = typer.Argument(..., help="Source slug: sources/<slug>/run.yaml"),
    section: list[str] = _SECTION_OPT,
    model: str = _MODEL_OPT,
    redo: bool = typer.Option(
        False, "--redo", help="Discard earlier remote results for these sections and redo them."
    ),
    dry_run: bool = typer.Option(False, "--dry-run", help="Show what would be submitted."),
    gpus: int = _GPUS_OPT,
    mem: str = _MEM_OPT,
) -> None:
    """Submit one Slurm GPU job per section of a typology. Each job starts vLLM, runs the
    ordinary `iaccm ingest` live path against it, and writes to its own run directory on scratch.
    Re-submitting resumes (pages already done are skipped) unless --redo."""
    h = get_settings().hpc
    spec = load_spec(typology)
    secs = pick_sections(spec, section)
    model = model or h.model
    gres, mem = _resources(gpus, mem)
    if dry_run:
        for s in secs:
            ware = f"  ware={s.ware!r}" if s.ware else ""
            typer.echo(
                f"would submit {spec.slug}/{slugify(model)}/{slugify(s.name)}: "
                f"{spec.pdf} pp.{s.pages}{ware}"
            )
        acct = h.account or "(IACCM_HPC_ACCOUNT not set)"
        gpu = f"{gres} ({h.constraint})" if h.constraint else f"{gres} (any GPU type)"
        typer.echo(f"model {model}; account {acct}; gpu {gpu}; mem {mem}; time {h.time}")
        return
    _require_account()
    host, _ = _hosts()
    _check_master(host)
    sync_code()
    problems = _preflight(spec, model)
    if problems:
        for p in problems:
            typer.echo(f"  ✗ {p}")
        raise typer.Exit(1)
    _submit_sections(spec, secs, model, gres, mem, redo)
    typer.echo("watch with `iaccm hpc status`; collect with `iaccm hpc fetch " + spec.slug + "`.")


# --- monitoring --------------------------------------------------------------------------------

def _stamp() -> str:
    return time.strftime("%H:%M")


def _ensure_model(model: str, interval: int) -> None:
    """Start the model download if it isn't complete (and isn't already running), then wait."""
    host, dtn = _hosts()
    r = shlex.quote(remote_root())
    key = shlex.quote(_model_key(model))
    log = f"{r}/logs/download-{slugify(model)}.log"

    def state() -> tuple[bool, str]:
        out = remote(host, f'[ -e {r}/hf/complete/{key} ] && echo READY; '
                           f'tail -n 1 {log} 2>/dev/null | tr "\\r" "\\n" | tail -n 1',
                     capture=True).stdout.splitlines()
        return (bool(out) and out[0] == "READY"), (out[-1] if out else "")

    ready, _ = state()
    if ready:
        typer.echo(f"[{_stamp()}] model {model}: ready")
        return
    # "[d]ownload" so the pattern can't match this probe's own command line (which contains it)
    pattern = shlex.quote("[d]ownload_model.sh " + model)
    running = remote(dtn, f"pgrep -f {pattern} >/dev/null && echo yes || echo no",
                     capture=True).stdout.strip().endswith("yes")
    if running:
        typer.echo(f"[{_stamp()}] model {model}: download already running — waiting")
    else:
        _check_master(dtn)
        models_download(model)
    last = ""
    while True:
        time.sleep(interval)
        ready, line = state()
        if ready:
            typer.echo(f"[{_stamp()}] model {model}: downloaded and verified")
            return
        if line.startswith("ERROR"):
            typer.echo(f"[{_stamp()}] model download failed: {line}", err=True)
            raise typer.Exit(1)
        if line and line != last:
            typer.echo(f"[{_stamp()}] download: {line[:110]}")
            last = line


def _wait_jobs(spec: RunSpec, jobs: list[tuple[Section, str]], model: str, interval: int) -> bool:
    """Poll until every job has left the queue; report per-section progress as it changes.
    Returns True when every section finished with its COMPLETE marker."""
    host, _ = _hosts()
    ids = ",".join(j for _, j in jobs)
    dirs = {slugify(s.name): _run_dir(spec, s, model) for s, _ in jobs}
    last = ""
    while True:
        probe = "; ".join(
            f'echo "{sec} $(cat {shlex.quote(d)}/index/*.done 2>/dev/null | wc -l) '
            f'$([ -e {shlex.quote(d)}/COMPLETE ] && echo complete || echo -)"'
            for sec, d in dirs.items()
        )
        out = remote(host, f'squeue -h -j {ids} -o "%i %T %M" 2>/dev/null; echo ---; {probe}',
                     capture=True).stdout
        queue, _, prog = out.partition("---")
        states = {ln.split()[0]: ln.split()[1] for ln in queue.splitlines() if ln.split()}
        progress = {ln.split()[0]: ln.split()[1:] for ln in prog.splitlines() if ln.split()}
        report = "; ".join(
            f"{slugify(s.name)} {states.get(j, 'finished').lower()} "
            f"{progress.get(slugify(s.name), ['?'])[0]} done"
            for s, j in jobs
        )
        if report != last:
            typer.echo(f"[{_stamp()}] {report}")
            last = report
        if not states:
            ok = all(progress.get(sec, ["", ""])[1:] == ["complete"] for sec in dirs)
            if not ok:
                typer.echo("some sections did not complete — last lines of their job logs:")
                for sec, d in dirs.items():
                    if progress.get(sec, ["", ""])[1:] != ["complete"]:
                        remote(host, f"echo '-- {sec}'; tail -n 15 {shlex.quote(d)}/slurm-*.out"
                                     " 2>/dev/null", check=False)
            return ok
        time.sleep(interval)


@app.command()
def run(
    typology: str = typer.Argument(..., help="Source slug: sources/<slug>/run.yaml"),
    section: list[str] = _SECTION_OPT,
    model: str = _MODEL_OPT,
    gpus: int = _GPUS_OPT,
    mem: str = _MEM_OPT,
    redo: bool = typer.Option(False, "--redo", help="Discard earlier results and redo."),
    merge: bool = typer.Option(
        False, "--merge", help="Merge into bundle/catalog.jsonl at the end (default: copy back "
        "and compare only)."
    ),
    interval: int = typer.Option(60, "--interval", help="Seconds between progress checks."),
) -> None:
    """Do it all and watch it: sync code, download the model if needed (and wait), submit,
    follow the jobs to the end, copy the results back, and compare them with the Claude records.

    Leave the terminal open. Ctrl-C only stops watching — the cluster work continues; re-run the
    same command to pick it up again (running jobs are followed, not resubmitted)."""
    _require_account()
    h = get_settings().hpc
    spec = load_spec(typology)
    secs = pick_sections(spec, section)
    model = model or h.model
    gres, mem = _resources(gpus, mem)
    host, _ = _hosts()
    _check_master(host)
    sync_code()
    problems = _preflight(spec, model, need_model=False)
    if problems:
        for p in problems:
            typer.echo(f"  ✗ {p}")
        raise typer.Exit(1)
    _ensure_model(model, interval)
    jobs = _submit_sections(spec, secs, model, gres, mem, redo)
    typer.echo(f"[{_stamp()}] following {len(jobs)} job(s); Ctrl-C stops watching, not the jobs")
    ok = _wait_jobs(spec, jobs, model, interval)
    fetch(typology, replace=False, dry_run=not merge, model=model)
    compare(typology, section=section)
    if not ok:
        raise typer.Exit(1)


@app.command(name="eval")
def eval_(
    case_ids: list[str] = typer.Argument(None, help="Eval case ids (default: every case)."),
    model: str = _MODEL_OPT,
    gpus: int = _GPUS_OPT,
    mem: str = _MEM_OPT,
    interval: int = typer.Option(30, "--interval", help="Seconds between checks."),
) -> None:
    """Run identification evals (eval/cases/*.yaml) against an open model on a Torch GPU.

    One job: start vLLM, run `iaccm eval --provider vllm` on the same node, copy the results back
    (appended to the local index/eval/results.jsonl, next to earlier runs) and print the job's
    PASS/FAIL report. Uses the catalogue and fixtures as synced with the code. Ctrl-C stops
    watching, not the job (check it with `iaccm hpc status`)."""
    _require_account()
    h = get_settings().hpc
    model = model or h.model
    gres, mem = _resources(gpus, mem)
    host, _ = _hosts()
    _check_master(host)
    if case_ids:  # fail here, not after the queue, on a mistyped id
        from . import evals

        evals.load_cases(list(case_ids))
    sync_code()
    _ensure_model(model, interval)
    root = remote_root()
    run_dir = f"{root}/evals/{slugify(model)}/{time.strftime('%Y%m%d-%H%M%S')}"
    name = f"iaccm-eval-{slugify(model)}"[:60]
    env = _env_file({
        "ROOT": root, "RUN_DIR": run_dir, "MODEL": model, "CASES": " ".join(case_ids or []),
        "MAX_MODEL_LEN": str(h.eval_max_model_len), "VLLM_ARGS": h.vllm_args,
    })
    rd = shlex.quote(run_dir)
    out = remote(
        host,
        f"mkdir -p {rd} && cat > {rd}/job.env && sbatch --parsable "
        f"{_sbatch_opts(name, run_dir, gres, mem, h.eval_time)} "
        f"{shlex.quote(root)}/code/hpc/eval.sbatch",
        stdin=env, capture=True,
    )
    job = out.stdout.strip().splitlines()[-1] if out.stdout.strip() else "?"
    typer.echo(f"submitted eval ({', '.join(case_ids) if case_ids else 'all cases'}; {model}) "
               f"→ job {job}; following — Ctrl-C stops watching, not the job")
    last = ""
    while True:
        st = remote(host, f'squeue -h -j {job} -o "%T %M %R" 2>/dev/null', capture=True,
                    check=False).stdout.strip()
        if st != last:
            typer.echo(f"[{_stamp()}] {st.lower() or 'finished'}")
            last = st
        if not st:
            break
        time.sleep(interval)

    local = get_settings().index_path / "eval"
    local.mkdir(parents=True, exist_ok=True)
    got = remote(host, f"cat {rd}/index/eval/results.jsonl 2>/dev/null", capture=True,
                 check=False).stdout
    if got.strip():
        with (local / "results.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(got if got.endswith("\n") else got + "\n")
        typer.echo(f"{len(got.splitlines())} result(s) appended → {local / 'results.jsonl'}")
    report = remote(
        host,
        f"f=$(ls -t {rd}/slurm-*.out 2>/dev/null | head -n 1); "
        f"grep -vE ' INFO |^\\s*$' \"$f\" | tail -n 40; echo; "
        f"echo \"exit: $(cat {rd}/EXIT 2>/dev/null || echo 'none — job did not finish; "
        f"see iaccm hpc log or {rd}')\"",
        capture=True, check=False,
    ).stdout
    typer.echo(report.rstrip())
    rc = remote(host, f"cat {rd}/EXIT 2>/dev/null", capture=True, check=False).stdout.strip()
    if rc != "0":
        raise typer.Exit(1)


@app.command()
def status() -> None:
    """Queued/running jobs, per-section progress, and background tasks (container, downloads)."""
    host, _ = _hosts()
    _check_master(host)
    r = shlex.quote(remote_root())
    remote(host, f"""
echo "== jobs =="
squeue --me -o "%.10i %.40j %.9T %.10M %.10l %R" 2>/dev/null | sed -n '1,40p'
echo; echo "== runs (pages/classes done) =="
for d in {r}/runs/*/*/*/; do
  [ -d "$d" ] || {{ echo "(none)"; break; }}
  n=$(cat "$d"index/*.done 2>/dev/null | wc -l)
  st=$([ -e "$d"COMPLETE ] && echo complete || echo "")
  printf "  %-62s %5s  %s\\n" "${{d#{r}/runs/}}" "$n" "$st"
done
echo; echo "== background tasks =="
for f in {r}/logs/*.log; do
  [ -e "$f" ] || {{ echo "(none)"; break; }}
  printf "  %-40s %s\\n" "$(basename "$f" .log)" "$(tail -n 1 "$f" | cut -c1-100)"
done""")


@app.command()
def log(
    typology: str = typer.Argument(..., help="Source slug (sources/<slug>/run.yaml)."),
    section: list[str] = _SECTION_OPT,
    model: str = _MODEL_OPT,
    vllm: bool = typer.Option(
        False, "--vllm",
        help="Show the vLLM server log (model load, errors) instead of the job log.",
    ),
    lines: int = typer.Option(40, "--lines", "-n", min=1, help="How many trailing lines."),
    follow: bool = typer.Option(False, "--follow", "-f", help="Keep printing new lines (Ctrl-C)."),
) -> None:
    """Tail the newest job log of a typology's run (most recently active section by default).

    The job log (`slurm-<job>.out`) shows the ingest's page progress; `--vllm` shows the model
    server's log, which is where startup failures (memory, cache, unsupported options) appear."""
    spec = load_spec(typology)
    secs = pick_sections(spec, section)
    m = model or get_settings().hpc.model
    host, _ = _hosts()
    _check_master(host)
    dirs = " ".join(shlex.quote(_run_dir(spec, s, m)) for s in secs)
    pattern = "vllm-*.log" if vllm else "slurm-*.out"
    tail = f"tail -n {lines}" + (" -F" if follow else "")
    script = f"""
d=$(ls -td {dirs} 2>/dev/null | head -n 1)
[ -n "$d" ] || {{ echo "no run directory yet for {spec.slug} ({m})"; exit 0; }}
f=$(ls -t "$d"/{pattern} 2>/dev/null | head -n 1)
[ -n "$f" ] || {{ echo "no {pattern} in $d yet (job not started?)"; exit 0; }}
echo "== $f =="
{tail} "$f"
"""
    if follow:  # a tty so Ctrl-C ends the remote tail too, not just the local ssh
        subprocess.run(["ssh", "-t", host, "bash -lc " + shlex.quote(script)])
        return
    remote(host, script)


@app.command()
def fetch(
    typology: str = typer.Argument(..., help="Run spec slug whose results to collect."),
    replace: bool = typer.Option(
        False, "--replace",
        help="Drop this typology's existing local records first (like `forget-source`), so the HPC "
        "results replace them instead of unioning in. Requires every section to be complete.",
    ),
    dry_run: bool = typer.Option(False, "--dry-run", help="Copy back and report; don't merge."),
    model: str = typer.Option(
        None, "--model", help="Which model's results (default IACCM_HPC_MODEL)."
    ),
) -> None:
    """Copy a typology's run results back (into the git-ignored index/hpc/) and merge them into
    bundle/catalog.jsonl. Safe to repeat: merging is idempotent."""
    from .catalog.store import CatalogStore

    spec = load_spec(typology)
    host, _ = _hosts()
    _check_master(host)
    mslug = slugify(model or get_settings().hpc.model)
    local = get_settings().index_path / "hpc" / spec.slug / mslug
    local.mkdir(parents=True, exist_ok=True)
    rsync(f"{host}:{remote_root()}/runs/{spec.slug}/{mslug}/", f"{local}/")

    files = sorted(local.glob("*/bundle/catalog.jsonl"))
    incomplete = [
        slugify(s.name) for s in spec.all_sections()
        if not (local / slugify(s.name) / "COMPLETE").exists()
    ]
    for f in files:
        typer.echo(f"  {f.parent.parent.name}: {sum(1 for _ in CatalogStore(f))} record(s)")
    if incomplete:
        typer.echo(f"not complete: {', '.join(incomplete)}")
    if not files:
        typer.echo("no results yet.")
        return
    if dry_run:
        typer.echo("dry run — nothing merged.")
        return

    store = CatalogStore()
    if replace:
        if incomplete:
            typer.echo("error: --replace needs every section complete.", err=True)
            raise typer.Exit(1)
        keep = [r for r in store if not (r.source and r.source.source_file == spec.pdf)]
        typer.echo(f"--replace: dropping existing {spec.pdf} records")
        store.save(keep)
    incoming = _apply_rules(spec, [r for f in files for r in CatalogStore(f)])
    total = store.merge(incoming)
    typer.echo(f"merged {len(incoming)} record(s); catalog holds {total} → {store.path}")


@app.command()
def cancel(
    typology: str = typer.Argument(None, help="Cancel only this typology's jobs (default: all)."),
) -> None:
    """Cancel queued/running iaccm jobs."""
    host, _ = _hosts()
    prefix = f"iaccm-{typology}-" if typology else "iaccm-"
    remote(host, f"""
ids=$(squeue --me -h -o "%i %j" | awk -v p={shlex.quote(prefix)} 'index($2,p)==1 {{print $1}}')
[ -n "$ids" ] && scancel $ids && echo "cancelled: $ids" || echo "nothing to cancel"
""")


def _apply_rules(spec: RunSpec, recs: list[FormRecord]) -> list[FormRecord]:
    """Apply the source's deterministic clean-up (``sources/<slug>/rules.py``) and its reviewed
    corrections to fetched records, merging any that now share an id — so a run made before a rule
    or correction existed is corrected on fetch."""
    from .catalog.corrections import apply_corrections
    from .ingest.source_rules import apply_source_rules

    return apply_corrections(spec.source, apply_source_rules(spec.source, recs))


_ID_PREFIX = re.compile(r"\b(?:form|stamp|type|motif|class)\s+", re.IGNORECASE)


def _prefixless(form_id: str) -> str:
    """``form_id`` without its Form/Stamp/Type/Motif/Class word, for spotting naming-only
    differences between two runs. Diagnostic only — never an identity."""
    return _ID_PREFIX.sub("", form_id).strip().lower()


@app.command()
def compare(
    typology: str = typer.Argument(..., help="Run spec slug."),
    section: list[str] = _SECTION_OPT,
) -> None:
    """Compare every model's fetched results (index/hpc/<typology>/) with the Claude-read records
    in bundle/catalog.jsonl for the same book and sections. Read-only."""
    from .catalog.store import CatalogStore

    spec = load_spec(typology)
    secs = pick_sections(spec, section)
    wares = {s.ware for s in secs if s.ware}
    base_dir = get_settings().index_path / "hpc" / spec.slug

    def in_scope(rec: FormRecord) -> bool:
        return bool(rec.source and rec.source.source_file == spec.pdf) and (
            not wares or rec.ware in wares
        )

    claude = {
        r.id: r for r in CatalogStore()
        if in_scope(r) and not any(e.startswith("vllm:") for e in r.extracted_by)
    }
    runs: dict[str, dict[str, FormRecord]] = {}
    for mdir in sorted(p for p in base_dir.glob("*") if p.is_dir()):
        recs: dict[str, FormRecord] = {}
        for s in secs:
            f = mdir / slugify(s.name) / "bundle" / "catalog.jsonl"
            if f.exists():
                recs.update({r.id: r for r in _apply_rules(spec, list(CatalogStore(f)))})
        if recs:
            runs[mdir.name] = recs
    if not runs:
        typer.echo("nothing fetched for these sections yet (`iaccm hpc fetch … --dry-run`).")
        return

    def pct(rs: list[FormRecord], test) -> str:  # type: ignore[no-untyped-def]
        return f"{sum(1 for r in rs if test(r)) / len(rs):.0%}" if rs else "-"

    cols = {"claude (baseline)": claude, **runs}
    typer.echo(f"{spec.slug}: {', '.join(s.name for s in secs)}")
    typer.echo(f"{'':28}{'records':>8}{'shared':>8}{'missed':>8}{'extra':>7}"
               f"{'bbox':>7}{'dates':>7}{'xrefs':>7}{'unk.part':>9}{'page=':>7}{'date≈':>7}")
    for name, recs in cols.items():
        rs = list(recs.values())
        shared = recs.keys() & claude.keys()
        is_base = recs is claude
        def page(rec: FormRecord) -> int | None:
            return rec.source.page_pdf if rec.source else None

        page_eq = sum(1 for i in shared if page(recs[i]) is not None
                      and page(recs[i]) == page(claude[i]))
        dated = [i for i in shared if recs[i].date_start is not None
                 and claude[i].date_start is not None]
        date_ok = sum(
            1 for i in dated
            if abs((recs[i].date_start or 0) - (claude[i].date_start or 0)) <= 25
        )
        typer.echo(
            f"{name[:27]:28}{len(rs):>8}"
            f"{'' if is_base else len(shared):>8}"
            f"{'' if is_base else len(claude.keys() - recs.keys()):>8}"
            f"{'' if is_base else len(recs.keys() - claude.keys()):>7}"
            f"{pct(rs, lambda r: bool(r.source and r.source.bbox)):>7}"
            f"{pct(rs, lambda r: r.date_start is not None):>7}"
            f"{pct(rs, lambda r: bool(r.cross_refs)):>7}"
            f"{pct(rs, lambda r: [p.value for p in r.part_types] == ['unknown']):>9}"
            f"{'' if is_base else f'{page_eq}/{len(shared)}':>7}"
            f"{'' if is_base else f'{date_ok}/{len(dated)}':>7}"
        )
    for name, recs in runs.items():
        extra = sorted(recs.keys() - claude.keys())
        missed = sorted(claude.keys() - recs.keys())
        typer.echo(f"\n{name}")
        # Same entry under a different prefix ("Stamp 70" vs "Form 70"): reported, not merged —
        # within one ware a Form N and a Stamp N can both be real, so this is never a match.
        by_key: dict[str, list[str]] = {}
        for i in extra:
            by_key.setdefault(_prefixless(i), []).append(i)
        renamed = [(m, by_key[_prefixless(m)][0]) for m in missed if _prefixless(m) in by_key]
        if renamed:
            ex = ", ".join(f"{a} ≈ {b}" for a, b in renamed[:5])
            more_r = " …" if len(renamed) > 5 else ""
            typer.echo(f"  same number, other prefix ({len(renamed)} of the missed): {ex}{more_r}")
        more_e = " …" if len(extra) > 15 else ""
        more_m = " …" if len(missed) > 15 else ""
        typer.echo(f"  extra (not in Claude): {', '.join(extra[:15])}{more_e}")
        typer.echo(f"  missed (Claude only):  {', '.join(missed[:15])}{more_m}")
    typer.echo("\nshared = same form id as Claude; page= / date≈ = of the shared ids, same page /"
               " start date within 25 years.")
