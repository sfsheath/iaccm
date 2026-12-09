"""Reviewed corrections to extracted records — ``sources/<slug>/corrections.yaml``.

Extraction (an open model on the HPC) gets most of a typology right and some of it wrong. A
reviewer checks the output against the book and records each fix here, with its evidence, instead
of editing ``bundle/catalog.jsonl`` by hand. The file is applied after the book's deterministic
source rules wherever records are finalized (``iaccm apply-rules``, ``iaccm hpc fetch``), so the
same fixes are re-applied to any later re-run, git shows what changed and why, and every changed
record carries a note of it in ``FormRecord.corrections``. ``iaccm report <book>`` renders the
corrected catalogue for a human.

An entry targets one record (``id``) or a whole type (``type``: that id and every
``<type> <variant>`` record, e.g. ``Keay XXV`` → ``Keay XXV G``; not ``Keay XXV bis``, a separate
type). ``set`` overwrites fields; ``fill`` sets them only where the record has none; ``drop``
removes a record that is not a form at all. Fields are FormRecord fields, or ``source.<field>``
for the page pointer. Changing a value leaves a note; re-applying an unchanged file changes
nothing (idempotent).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, model_validator

from ..config import get_settings
from .models import FormRecord, SourcePointer

_RECORD_FIELDS = set(FormRecord.model_fields) - {"id", "source", "drawings", "corrections"}
_SOURCE_FIELDS = set(SourcePointer.model_fields)


class Correction(BaseModel):
    id: str | None = None  # one record
    type: str | None = None  # a type and all its variants
    set: dict[str, Any] = Field(default_factory=dict)
    fill: dict[str, Any] = Field(default_factory=dict)
    drop: bool = False
    source: str = ""  # the evidence: page / table / figure
    note: str = ""  # why

    @model_validator(mode="after")
    def _check(self) -> Correction:
        if (self.id is None) == (self.type is None):
            raise ValueError("a correction needs exactly one of `id` or `type`")
        if not (self.set or self.fill or self.drop):
            raise ValueError(f"correction for {self.id or self.type!r} changes nothing")
        for f in [*self.set, *self.fill]:
            ok = f in _RECORD_FIELDS or (
                f.startswith("source.") and f.removeprefix("source.") in _SOURCE_FIELDS
            )
            if not ok:
                raise ValueError(f"unknown field {f!r} in correction for {self.id or self.type!r}")
        return self

    def matches(self, rec_id: str) -> bool:
        if self.id is not None:
            return rec_id == self.id
        assert self.type is not None
        if rec_id == self.type:
            return True
        rest = rec_id[len(self.type):] if rec_id.startswith(self.type + " ") else None
        return rest is not None and not rest.strip().lower().startswith("bis")


class CorrectionsFile(BaseModel):
    book: str  # profile slug
    reviewed_by: str = ""
    method: str = ""  # how the review was done, for the report
    open: list[str] = Field(default_factory=list)  # known issues not (yet) corrected
    corrections: list[Correction] = Field(default_factory=list)


def corrections_path(slug: str) -> Path:
    return get_settings().sources_path / slug / "corrections.yaml"


def load_corrections(slug: str) -> CorrectionsFile | None:
    path = corrections_path(slug)
    if not path.exists():
        return None
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return CorrectionsFile.model_validate(data)


def _get(rec: FormRecord, field: str) -> Any:
    if field.startswith("source."):
        return getattr(rec.source, field.removeprefix("source."), None) if rec.source else None
    return getattr(rec, field)


def _put(rec: FormRecord, field: str, value: Any) -> FormRecord:
    if field.startswith("source."):
        src = rec.source or SourcePointer(short_title="", page_printed=0)
        src = src.model_copy(update={field.removeprefix("source."): value})
        return rec.model_copy(update={"source": src})
    # validate through the model so e.g. part_types strings become PartType values
    return FormRecord.model_validate({**rec.model_dump(), field: value})


def _empty(v: Any) -> bool:
    return v is None or v == "" or v == [] or v == {}


def _change(field: str, old: Any, new: Any, limit: int = 60) -> str:
    """One field's change for a note: short values verbatim; long ones (descriptions, per-page
    maps) just named, since the record itself holds the full new value."""
    o, n = ("—" if _empty(v) else repr(v) for v in (old, new))
    if len(o) > limit or len(n) > limit:
        return f"{field} rewritten"
    return f"{field}: {o} → {n}"


def apply_to(rec: FormRecord, corr: Correction) -> FormRecord:
    """Apply one correction to one (matching) record; one note lists every value it changed."""
    changed: list[str] = []
    changes = [(f, v, False) for f, v in corr.set.items()] + [
        (f, v, True) for f, v in corr.fill.items()
    ]
    for field, value, only_if_empty in changes:
        old = _get(rec, field)
        if only_if_empty and not _empty(old):
            continue
        if old == value:
            continue
        rec = _put(rec, field, value)
        if _get(rec, field) == old:  # validation normalized it back to the same value
            continue
        changed.append(_change(field, old, value))
    if changed:
        why = f" — {corr.note}" if corr.note else ""
        src = f" [{corr.source}]" if corr.source else ""
        note = "; ".join(changed) + why + src
        if note not in rec.corrections:
            rec = rec.model_copy(update={"corrections": [*rec.corrections, note]})
    return rec


def apply_corrections(slug: str, recs: list[FormRecord]) -> list[FormRecord]:
    """Apply ``sources/<slug>/corrections.yaml`` (if any) to a book's records, in file order."""
    cf = load_corrections(slug)
    if cf is None:
        return recs
    out: list[FormRecord] = []
    for rec in recs:
        dropped = False
        for corr in cf.corrections:
            if not corr.matches(rec.id):
                continue
            if corr.drop:
                dropped = True
                break
            rec = apply_to(rec, corr)
        if not dropped:
            out.append(rec)
    return out
