"""Regression eval over real identifications (``eval/cases/*.yaml``).

Two tiers, sharing one case model:

* **Static** (free, no model) — the case is well formed, every form id it names exists in the
  catalogue, and retrieval for the case's observed ``parts`` surfaces every
  ``must_include_candidates`` form (the rule-2 breadth guard).
* **Live** (spends three model calls per case) — the fixture photos + intake go through one real
  identification turn and the result is scored against ``expected``.

A live case PASSES when the expected form is ranked within ``expected.top_n`` (default 3) and the
turn did not conclude on a different form. A turn that asks a question instead of concluding still
passes as long as the expected form is in the top N — the tool proposes, the archaeologist decides.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, model_validator

from .catalog.models import PartType
from .catalog.store import CatalogStore
from .config import get_settings
from .model import ModelClient
from .retrieve.search import Retriever

DEFAULT_TOP_N = 3


class Expected(BaseModel):
    form_id: str  # exact catalogue id of the correct form
    family: str = ""  # human-readable ware family (documentation; not scored)
    top_n: int = DEFAULT_TOP_N  # pass bar: expected form must rank within the first N


class EvalCase(BaseModel):
    id: str
    images: list[str]  # paths relative to eval/fixtures/
    intake: str  # what the archaeologist types — never names the answer
    expected: Expected
    must_include_candidates: list[str]  # forms retrieval must surface (always incl. the expected)
    parts: list[PartType] = Field(default_factory=list)  # observed parts → static retrieval check
    must_not_conclude: list[str] = Field(default_factory=list)  # form ids barred as the conclusion
    notes: str = ""  # human-only

    @model_validator(mode="after")
    def _expected_is_a_candidate(self) -> EvalCase:
        if self.expected.form_id not in self.must_include_candidates:
            raise ValueError("expected.form_id must be listed in must_include_candidates")
        return self

    def image_paths(self) -> list[Path]:
        return [fixtures_dir() / p for p in self.images]

    def missing_images(self) -> list[Path]:
        return [p for p in self.image_paths() if not p.exists()]


class Outcome(BaseModel):
    """The scored result of one live run of one case."""

    case_id: str
    model: str
    passed: bool
    reasons: list[str]  # why it failed (empty on a pass)
    expected: str
    rank: int | None  # 1-based position of the expected form; None = not ranked at all
    top_n: int
    conclusion: str
    confidence: str
    question: str
    top: list[tuple[str, float]]  # the first few ranked (form_id, score)
    seconds: float
    when: str


def cases_dir() -> Path:
    return get_settings().eval_path / "cases"


def fixtures_dir() -> Path:
    return get_settings().eval_path / "fixtures"


def load_case(path: Path) -> EvalCase:
    return EvalCase.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def load_cases(ids: list[str] | None = None) -> list[EvalCase]:
    """All cases (sorted by file name), or just those whose id is in ``ids``."""
    cases = [load_case(p) for p in sorted(cases_dir().glob("*.yaml"))]
    if not ids:
        return cases
    known = {c.id for c in cases}
    unknown = [i for i in ids if i not in known]
    if unknown:
        raise KeyError(f"no eval case named {unknown}; have {sorted(known)}")
    return [c for c in cases if c.id in ids]


def check_static(case: EvalCase, catalog: CatalogStore | None = None) -> list[str]:
    """Model-free checks. Returns a list of problems (empty = OK)."""
    catalog = catalog or CatalogStore()
    ids = {r.id for r in catalog}
    problems = [
        f"form id not in catalogue: {fid!r}"
        for fid in [*case.must_include_candidates, *case.must_not_conclude]
        if fid not in ids
    ]
    if case.parts:
        got = {c.form.id for c in Retriever(catalog).candidates_for_parts(list(case.parts))}
        parts = "/".join(p.value for p in case.parts)
        problems += [
            f"retrieval for {parts} does not surface {fid!r}"
            for fid in case.must_include_candidates
            if fid in ids and fid not in got
        ]
    return problems


def run_live(case: EvalCase, client: ModelClient | None = None) -> Outcome:
    """Run one real identification turn on the case and score it. Spends three model calls."""
    from .agent.identify import Identifier

    ident = Identifier(client=client)
    t0 = time.monotonic()
    result = ident.step(case.intake.strip(), images=case.image_paths())
    seconds = time.monotonic() - t0

    want = case.expected.form_id
    # Variants of one form family are folded under their best-ranked member (_collapse_variants),
    # so the expected form counts at the position of the entry that carries it.
    rank = next(
        (i for i, c in enumerate(result.candidates, 1) if want == c.form_id or want in c.variants),
        None,
    )
    reasons: list[str] = []
    if rank is None:
        reasons.append("expected form was not ranked at all")
    elif rank > case.expected.top_n:
        reasons.append(f"expected form ranked {rank}, outside the top {case.expected.top_n}")
    if result.conclusion and result.conclusion != want:
        reasons.append(f"concluded on a different form: {result.conclusion!r}")
    if result.conclusion in case.must_not_conclude:
        reasons.append(f"concluded on a barred form: {result.conclusion!r}")

    return Outcome(
        case_id=case.id,
        model=str(getattr(ident.client, "model_name", "?")),
        passed=not reasons,
        reasons=reasons,
        expected=want,
        rank=rank,
        top_n=case.expected.top_n,
        conclusion=result.conclusion,
        confidence=result.confidence,
        question=result.question,
        top=[(c.form_id, c.score) for c in result.candidates[:5]],
        seconds=round(seconds, 1),
        when=datetime.now(UTC).isoformat(timespec="seconds"),
    )


def record(outcome: Outcome) -> Path:
    """Append the outcome to the local (git-ignored) results log, for comparing runs/models."""
    path = get_settings().index_path / "eval" / "results.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(outcome.model_dump(), ensure_ascii=False) + "\n")
    return path
