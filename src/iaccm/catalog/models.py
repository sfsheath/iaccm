"""Typed data models shared across modules. Facts only — safe to store and share; no
copyrighted plate content ever lives in these records (see docs/copyright.md)."""

from __future__ import annotations

import re
from enum import StrEnum

from pydantic import BaseModel, Field

# A trailing sub-form/variant marker after the form number: "Form 8A" → "Form 8", "Form 12.1" →
# "Form 12". A sub-form's drawing IS a drawing of the parent form, so a form and its sub-forms share
# this base id and render as one family (see resolve_drawing_form).
_VARIANT_SUFFIX = re.compile(r"(?<=\d)(\.\d+|[A-Za-z]+)+$")


def form_base_id(form_id: str) -> str:
    """Strip a trailing variant marker so a form and its sub-forms share a base id."""
    return _VARIANT_SUFFIX.sub("", form_id)


class PartType(StrEnum):
    RIM = "rim"
    BASE = "base"
    FOOT = "foot"
    WALL = "wall"
    HANDLE = "handle"
    KNOB = "knob"
    LID = "lid"
    SPOUT = "spout"
    TOE = "toe"  # amphora spike/toe (pointed base)
    COMPLETE = "complete"
    UNKNOWN = "unknown"


class SourcePointer(BaseModel):
    """A citation into a user-held PDF — a two-layer locator for one form's profile.

    Layer 1 (semantic, robust, always): page + the printed figure/plate label + the item number
    on that plate, mirroring how the book itself refers to the drawing. Layer 2 (geometry, for
    isolating the drawing): a normalized bbox on the page. Carries a pointer, never page content.
    """

    short_title: str  # e.g. "DICOCER (Lattara 6)"
    source_file: str | None = None  # original PDF filename, to resolve a recipient's drop-in copy
    page_printed: int  # printed page number
    page_pdf: int | None = None  # resolved PDF page (printed + offset)
    checksum: str | None = None  # exact-match verification of the user's local file
    figure_label: str | None = None  # printed plate/figure label, e.g. "Pl. CLAIR-C, fig. 9"
    item_label: str | None = None  # item number within the plate, e.g. "11"
    bbox: list[float] | None = None  # normalized [x0, y0, x1, y1] on the page; None → whole page
    # degrees counter-clockwise (0/90/180/270) to turn the crop so the drawing stands upright,
    # for plates the book prints sideways; set in review (corrections.yaml: source.rotate)
    rotate: int = 0

    def cite(self) -> str:
        """One compact, paste-friendly provenance line for a shown page/drawing, so a wrong page is
        diagnosable from the log alone: ``file · printed p.N · pdf p.M · whole page|cropped`` (the
        figure label is included when present; missing fields are omitted)."""
        parts: list[str] = []
        if self.source_file:
            parts.append(self.source_file)
        parts.append(f"printed p.{self.page_printed}")
        if self.page_pdf is not None:
            parts.append(f"pdf p.{self.page_pdf}")
        if self.figure_label:
            parts.append(self.figure_label)
        parts.append("cropped" if self.bbox else "whole page")
        return " · ".join(parts)


_LEGACY_PAGE = 0  # description_by_page key for text whose page of origin was never recorded


class FormRecord(BaseModel):
    """One published typology form."""

    id: str  # e.g. "CLAIR-C Dn9.11"
    ware: str  # e.g. "CLAIR-C"
    vessel_class: str  # canonical English shape, e.g. "lid", "bowl/dish" (see catalog.vessel_class)
    part_types: list[PartType] = Field(default_factory=list)
    description: str = ""  # our own paraphrase of the diagnostic attributes
    # The paraphrase contributed by each PDF page of a multi-page entry (page_pdf → text). When
    # present, ``description`` is these joined in page order — so the opening definition on an
    # entry's first page is never displaced by a longer continuation page (see ``union``).
    description_by_page: dict[int, str] = Field(default_factory=dict)
    attributes: dict[str, str] = Field(default_factory=dict)  # {"rim": "everted/raised", ...}
    origin: str | None = None  # production origin/region, e.g. "Baetica" (amphora discriminator)
    contents: str | None = None  # transported product, e.g. "wine" / "oil" (amphora discriminator)
    date_start: int | None = None  # negative = BCE
    date_end: int | None = None
    archetype_ids: list[str] = Field(default_factory=list)
    cross_refs: list[str] = Field(default_factory=list)  # printed equivalences, e.g. ["Hayes 50B"]
    source: SourcePointer | None = None
    # Further drawings of this same form, beyond ``source`` (its main drawing): a type a source
    # defines from several fragments draws each one (Kapitän 1961: two necks of Typ II). Each is a
    # full pointer (page, figure, box). Shown with the main drawing in the browser; ``shapes``
    # models whichever drawing gives the best profile. Never specimens of other forms.
    drawings: list[SourcePointer] = Field(default_factory=list)
    # Provenance: the backend(s) that read this record, as "provider:model" (e.g.
    # "anthropic:claude-opus-4-8", "vllm:Qwen/Qwen3.6-27B"). Union-merged; empty on legacy records.
    extracted_by: list[str] = Field(default_factory=list)
    # Review notes, one line per field a reviewed correction changed (catalog/corrections.py):
    # "field: old → new — reason [evidence]". Empty when uncorrected.
    corrections: list[str] = Field(default_factory=list)

    def all_drawings(self) -> list[SourcePointer]:
        """The main drawing (``source``, if it has a box) then the further ``drawings``."""
        main = [self.source] if self.source and self.source.bbox else []
        return main + [d for d in self.drawings if d.bbox]

    @property
    def base_id(self) -> str:
        """This form's id with any sub-form/variant suffix stripped, so a parent form and its
        sub-forms (e.g. 'Form 8' and 'Form 8A'/'8B') share one family key."""
        return form_base_id(self.id)

    def union(self, other: FormRecord) -> FormRecord:
        """Combine two records that share an ``id`` into one, without either clobbering the other.

        Used when a form is catalogued across pages — e.g. its TEXT entry (description, dates,
        cross-refs) and its FIGURE drawing (bbox, shape-read parts) live on different pages of the
        same book. Field-level: the richer scalar wins, lists dedup-union, and the bbox-bearing
        source pointer is kept so ``show`` can still crop the drawing. Idempotent (``r.union(r) ==
        r``); intended for same-``id`` records, so callers should not union unrelated forms."""

        def richer(a: str, b: str) -> str:
            return a if len(a.strip()) >= len(b.strip()) else b

        def ulist(a: list[str], b: list[str]) -> list[str]:  # order-stable dedup union
            out = list(a)
            out.extend(x for x in b if x not in out)
            return out

        def pages(r: FormRecord) -> dict[int, str]:
            """A record's per-page description pieces. A legacy record (ingested before pieces
            were tracked) has ONE piece whose page is unknown — its source pointer names the
            figure page, not where the text came from — so it is filed under ``_LEGACY_PAGE`` and
            never overwritten by a page's fresh piece."""
            if r.description_by_page:
                return dict(r.description_by_page)
            return {_LEGACY_PAGE: r.description} if r.description.strip() else {}

        # Descriptions ACCUMULATE across the pages of an entry, in page order: the first page
        # carries the form's defining sentence (shape, rim), later pages its variants/decoration.
        # Keeping only the longer one dropped the definition. Same page twice → the newer replaces
        # (so re-ingesting a page refreshes its piece instead of growing the text). A legacy piece
        # goes LAST and is kept: re-ingesting only some pages of an entry must never lose text.
        by_page: dict[int, str] = {}
        if self.description_by_page or other.description_by_page:
            merged = {**pages(self), **pages(other)}
            order = sorted(merged, key=lambda k: (k == _LEGACY_PAGE, k))
            by_page = {k: merged[k].strip() for k in order if merged[k].strip()}
        description = (
            " ".join(by_page.values()) if by_page else richer(self.description, other.description)
        )

        parts: list[PartType] = list(self.part_types)
        parts.extend(p for p in other.part_types if p not in parts)
        parts = [p for p in parts if p != PartType.UNKNOWN] or parts
        # keep whichever source carries a drawing, so the geometry survives
        source = self.source
        if other.source and other.source.bbox and not (self.source and self.source.bbox):
            source = other.source
        drawings: list[SourcePointer] = []
        seen = {_where(source)} if source and source.bbox else set()
        for d in [*self.drawings, *other.drawings]:
            if _where(d) not in seen:
                seen.add(_where(d))
                drawings.append(d)
        return self.model_copy(
            update={
                "ware": _merged_ware(self, other),
                "vessel_class": self.vessel_class or other.vessel_class,
                "description": description,
                "description_by_page": by_page,
                "attributes": {**other.attributes, **self.attributes},
                "origin": self.origin if self.origin is not None else other.origin,
                "contents": self.contents if self.contents is not None else other.contents,
                "date_start": self.date_start if self.date_start is not None else other.date_start,
                "date_end": self.date_end if self.date_end is not None else other.date_end,
                "archetype_ids": ulist(self.archetype_ids, other.archetype_ids),
                "cross_refs": ulist(self.cross_refs, other.cross_refs),
                "part_types": parts,
                "source": source,
                "drawings": drawings,
                "extracted_by": ulist(self.extracted_by, other.extracted_by),
                "corrections": ulist(self.corrections, other.corrections),
            }
        )


def _where(p: SourcePointer) -> tuple[str | None, int | None, tuple[float, ...]]:
    """A drawing's identity for de-duplication: file, page and box."""
    return (p.source_file, p.page_pdf, tuple(p.bbox or ()))


def _merged_ware(a: FormRecord, b: FormRecord) -> str:
    """Ware for a merged record. Where ids carry the ware (most books) the two always agree. Where
    they do not (``SourceProfile.id_with_ware=False``: Keay), a page that STATED an origin decided
    the ware from evidence, while a page without one fell back to the book's default — so the
    record that carries an origin wins; otherwise the first non-empty ware is kept."""
    if a.ware and b.ware and a.ware != b.ware and b.origin and not a.origin:
        return b.ware
    return a.ware or b.ware


def resolve_drawing_form(form: FormRecord, pool: list[FormRecord]) -> FormRecord | None:
    """The record whose figure should be rendered to represent ``form``: ``form`` itself when it
    carries a localized drawing (a ``bbox``), else a sibling sub-form/variant in the same family
    (same ware + ``base_id``) that does — because a sub-form's drawing IS a drawing of the parent
    form (Hayes draws 'Form 8' as its sub-forms 8A/8B). Returns ``None`` only when nothing in the
    family has any renderable source. ``pool`` is the catalogue to search (pass it materialized)."""
    if form.source and form.source.bbox:
        return form
    base = form.base_id
    sibs = sorted(
        (
            f for f in pool
            if f.id != form.id and f.ware == form.ware and f.base_id == base
            and f.source and f.source.bbox
        ),
        key=lambda f: f.id,
    )
    if sibs:
        return sibs[0]
    return form if (form.source and form.source.page_pdf is not None) else None


class Candidate(BaseModel):
    form: FormRecord
    score: float = 0.0
    why: str = ""


class Discriminator(BaseModel):
    """A single feature separating leading candidates; surfaced to the human."""

    feature: str  # e.g. "rim profile"
    options: list[str]  # e.g. ["everted/raised", "plain rounded", "collared"]
    splits: dict[str, str] = Field(default_factory=dict)  # option -> form id


class Identification(BaseModel):
    best: Candidate | None = None
    ranked: list[Candidate] = Field(default_factory=list)
    confidence: str = "low"  # low | moderate | high
    reasoning: str = ""
    discriminators_used: list[Discriminator] = Field(default_factory=list)
    what_would_narrow: str = ""
    citations: list[SourcePointer] = Field(default_factory=list)
