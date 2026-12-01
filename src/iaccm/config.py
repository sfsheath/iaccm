"""Configuration. All paths resolve relative to a configurable root — nothing hardcoded,
so the repo runs unchanged after being moved to a different directory.

Settings come from environment variables (prefix ``IACCM_``) and an optional ``.env`` file.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _load_dotenv(root: Path) -> None:
    """Load ``KEY=VALUE`` lines from ``<root>/.env`` into the process environment (a shell-exported
    value wins). Lets per-provider keys (``ANTHROPIC_API_KEY``, ``FEATHERLESS_API_KEY``, …) live in
    ``.env`` without the ``IACCM_MODEL_`` prefix — pydantic-settings only auto-reads its own
    prefixed fields. No python-dotenv dependency."""
    env = root / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        if key:
            os.environ.setdefault(key, val.strip().strip('"').strip("'"))


def find_root(start: Path | None = None) -> Path:
    """Walk up from ``start`` (or CWD) to the folder containing pyproject.toml.

    Falls back to the starting directory if none is found, so the app still runs when
    installed as a wheel rather than from a checkout.
    """
    start = (start or Path.cwd()).resolve()
    for candidate in (start, *start.parents):
        if (candidate / "pyproject.toml").exists():
            return candidate
    return start


class ModelSettings(BaseSettings):
    """Model backend. Owner's policy (2026-11-30): open-weight models by default; Claude where an
    open model would really get in the way.

    - Identification (`iaccm ui`, `iaccm id`): Claude (``provider="anthropic"``), with the
      Featherless open models (Qwen) as the alternative — per run with --provider/--model, or the
      UI's model picker. For Claude, leave ``api_key`` empty to let the SDK read
      ``ANTHROPIC_API_KEY``, or set ``IACCM_MODEL_API_KEY``.
    - Ingest (`iaccm ingest`, `iaccm hpc …`): open weights only — ``ingest_provider`` /
      ``ingest_name`` (Qwen 3.5-122B on vLLM), used when --provider/--model are not given.

    Provider/model are never hardcoded elsewhere — read from here.
    """

    model_config = SettingsConfigDict(
        env_prefix="IACCM_MODEL_", env_file=".env", extra="ignore", protected_namespaces=()
    )

    provider: str = "anthropic"
    base_url: str = ""  # OpenAI-compatible endpoint; blank → per-provider default (see `endpoint`)
    name: str = "claude-opus-4-8"
    ingest_provider: str = "vllm"  # open weights only for ingest
    ingest_name: str = "Qwen/Qwen3.5-122B-A10B"
    api_key: str = ""
    # Reasoning ("thinking") mode for OpenAI-compatible open models that have one (Qwen3.5/3.6).
    # Off by default for provider=vllm/featherless: the thinking trace can contain braces that
    # break the prompted-JSON parse, and the extraction is constrained reading, not open
    # reasoning (and on a capped hosted window the trace eats the output budget).
    thinking: bool = False

    @property
    def endpoint(self) -> str:
        """OpenAI-compatible base URL: an explicit ``base_url`` wins, else a per-provider default
        (so ``--provider featherless`` needs only a key + model, not a URL)."""
        defaults = {
            "featherless": "https://api.featherless.ai/v1",
            "ollama": "http://localhost:11434/v1",
            "vllm": "http://localhost:8000/v1",
        }
        return self.base_url or defaults.get(self.provider.lower(), "http://localhost:11434/v1")


class HpcSettings(BaseSettings):
    """The optional NYU HPC (Torch) ingest backend — see docs/hpc.md. Only ``iaccm hpc …`` reads
    these; nothing else in the app touches them. Hosts are ``~/.ssh/config`` aliases, so the PIN /
    ControlMaster setup lives in ssh, not here."""

    model_config = SettingsConfigDict(
        env_prefix="IACCM_HPC_", env_file=".env", extra="ignore", protected_namespaces=()
    )

    host: str = "torch"  # login-node alias: code sync, sbatch, squeue
    dtn_host: str = "torch-dtn"  # data-transfer-node alias: corpus sync + model downloads
    account: str = ""  # Slurm account, e.g. torch_pr_1465_general (required to submit)
    remote_root: str = ""  # blank → ${SCRATCH:-/scratch/$USER}/iaccm on the cluster
    # Default HPC ingest model. Qwen3.5-122B-A10B read Hayes LRC far cleaner than Qwen3.6-27B
    # (70 vs 183 records against Claude's 32; far fewer unknown parts). BF16 needs 2 GPUs.
    model: str = "Qwen/Qwen3.5-122B-A10B"
    gres: str = "gpu:2"
    constraint: str = "b200"  # Torch GPU feature tag (sinfo %f): b200 (2×180 GB) or h200
    partition: str = ""
    # Submit to Torch's preemption partitions: yes | no | auto (on for b200, which only its
    # stakeholders get outside preemption). Preempted jobs requeue and resume.
    preempt: str = "auto"
    time: str = "08:00:00"
    mem: str = "128G"
    cpus: int = 8
    workers: int = 8  # concurrent model calls per job (vLLM batches them on the GPU)
    max_model_len: int = 32768
    # Evals send the sherd photo + up to 10 candidate drawings + the full candidate text: longer
    # than an ingest page, so a larger window (memory permitting; fine on 2×B200 for the 122B).
    eval_max_model_len: int = 65536
    eval_time: str = "01:00:00"  # a few cases take minutes once the model is loaded
    vllm_image: str = "docker://vllm/vllm-openai:latest"
    vllm_args: str = ""  # extra `vllm serve` args, e.g. "--quantization fp8"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="IACCM_", env_file=".env", extra="ignore", protected_namespaces=()
    )

    root: Path = Field(default_factory=find_root)
    # one folder per source: profile.yaml, run.yaml, rules.py, corrections.yaml, README.md and
    # the PDF itself (PDFs git-ignored — copyright firewall)
    sources_dir: Path = Path("sources")
    corpus_dir: Path = Path("corpus")  # extra PDFs not (yet) in a source folder — git-ignored
    bundle_dir: Path = Path("bundle")  # shareable derived facts (the catalog) — committed
    index_dir: Path = Path("index")  # local-only derived artifacts (vectors, caches) — git-ignored
    # vessel shapes recovered from drawings (profiles, meshes, previews — no plate pixels);
    # local until docs/copyright.md admits derived geometry to the shareable bundle
    shapes_dir: Path = Path("index/shapes")
    eval_dir: Path = Path("eval")  # regression cases (cases/*.yaml) + sherd-photo fixtures
    log_dir: Path = Path("index/logs")  # rotating log files — under git-ignored index/
    log_level: str = "INFO"  # console + file level (DEBUG|INFO|WARNING|ERROR); UI trace stays INFO
    log_to_file: bool = True  # write index/logs/iaccm.log in addition to the console
    model: ModelSettings = Field(default_factory=ModelSettings)
    hpc: HpcSettings = Field(default_factory=HpcSettings)

    def _resolve(self, p: Path) -> Path:
        p = Path(p)
        return p if p.is_absolute() else (self.root / p)

    @property
    def sources_path(self) -> Path:
        return self._resolve(self.sources_dir)

    @property
    def corpus_path(self) -> Path:
        return self._resolve(self.corpus_dir)

    @property
    def bundle_path(self) -> Path:
        return self._resolve(self.bundle_dir)

    @property
    def index_path(self) -> Path:
        return self._resolve(self.index_dir)

    @property
    def shapes_path(self) -> Path:
        return self._resolve(self.shapes_dir)

    @property
    def eval_path(self) -> Path:
        return self._resolve(self.eval_dir)

    @property
    def log_path(self) -> Path:
        return self._resolve(self.log_dir)


@lru_cache
def get_settings() -> Settings:
    _load_dotenv(find_root())  # make bare per-provider keys in .env available to the SDKs
    return Settings()
