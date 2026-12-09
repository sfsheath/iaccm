"""Per-source ingest profiles: ``sources/<slug>/profile.yaml``.

Every source (monograph, dictionary, conspectus…) has its own layout, identity scheme and metadata.
A profile bundles the scalar knobs (offset, dpi, title, layout) plus that source's own prompt text,
on top of one shared ``BASE_PROMPT`` here that owns the non-negotiables (breadth-before-depth,
paraphrase-don't-copy, archetype tagging, bbox, the copyright firewall) so every source inherits
them. Adding a source is a folder with a profile.yaml, not code (see sources/README.md).
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, model_validator

from ..catalog.archetypes import ARCHETYPES
from ..catalog.models import PartType
from ..config import get_settings


class PlatePairs(BaseModel):
    """Plates printed as a caption page (numbered list: drawing → form) facing a drawing page. Each
    caption page in ``first``..``last`` (PDF pages) is read together with the next page, in one
    call; the drawing pages get no call of their own. Boxes are on the drawing page, which becomes
    the record's page."""

    first: int  # PDF page of the first caption page
    last: int  # last PDF page of the plates
    prompt: str  # replaces the profile's `prompt` on plate pairs


class Rights(BaseModel):
    """What may be shared of a source's pages (profile.yaml ``rights:``). The owner records the
    status; IACCM does not decide it (no legal basis is stored). Facts are always shareable; this
    governs page images only — see docs/copyright.md."""

    # in-copyright (default) | public-domain | public-domain-us | open-licence
    status: Literal["in-copyright", "public-domain", "public-domain-us", "open-licence"] = (
        "in-copyright"
    )
    # crops (default): drawing crops, in the members-only hosted browser (the owner's exception);
    # pages: also the whole page, in the local and the hosted browser. pages needs a status other
    # than in-copyright.
    share: Literal["crops", "pages"] = "crops"
    scan: str | None = None  # where the scan comes from (URL), shown with the page
    scan_licence: str | None = None  # the scan provider's licence, as they state it
    attribution: str | None = None  # credit line shown with every image of the source

    @model_validator(mode="after")
    def _pages_need_a_free_status(self) -> Rights:
        if self.share == "pages" and self.status == "in-copyright":
            raise ValueError("rights.share: pages needs a status other than in-copyright")
        return self

    @property
    def label(self) -> str:
        return {"in-copyright": "In copyright", "public-domain": "Public domain",
                "public-domain-us": "Public domain (US)", "open-licence": "Openly licensed"
                }[self.status]


class SourceProfile(BaseModel):
    slug: str  # selector, e.g. "dicocer" | "sciallano-1994"
    short_title: str  # stored on every SourcePointer.short_title
    page_offset: int  # printed page + offset = 1-based PDF page
    dpi: int = 200
    # The render TOPOLOGY — the one thing that ever forks code. "forms-per-page": many forms on a
    # plate (DICOCER). "entry-per-page": one catalogue entry per page, occasionally a spread
    # (Sciallano). "class-window": one entry spanning MULTIPLE pages whose continuation pages carry
    # no identity anchor, so it is rendered as one multi-image call (Peacock & Williams). See
    # ingest/windows.py.
    layout: Literal["forms-per-page", "entry-per-page", "class-window"]
    prompt_body: str  # source-specific layout/identity/metadata instructions
    # class-window only: a regex with ONE integer capture group that locates an entry header on a
    # rendered page's text layer (used to set window boundaries; extraction stays visual). Match is
    # MULTILINE — anchor with ^ so a running-text mention ("see Class 27") is not mistaken for a
    # header. Required when layout == "class-window".
    window_header: str | None = None
    # forms-per-page only: also attach the PREVIOUS page as a context-only image, so a
    # continuation page (no "FORM N" header — e.g. a form's numbered specimen list running over)
    # can be read as part of the entry it continues. Pages are still extracted independently, so
    # concurrency and resume are unchanged; the cost is one extra image per call.
    prev_page_context: bool = False
    # forms-per-page only: also attach the NEXT page as a context-only image, so an entry that
    # starts on this page but finishes on the next (Hayes: the specimen list runs over and the
    # "Suggested date" follows it) is completed — its date, discussion and cross-references read
    # from the next page. Nothing is extracted from the next page itself.
    next_page_context: bool = False
    # Whether the stored id is "<ware> <form_id>" (default) or just the form_id. Off when the ware
    # is decided per TYPE from evidence that only some pages carry (Keay: origin stated on text and
    # table pages, not on figures) — a ware in the id would split one type into several records.
    id_with_ware: bool = True
    # How other books cite this one, as a prefix to a form's designation: "Hayes" makes the
    # printed reference "Hayes 50B" resolve to "African Red Slip Ware Form 50B" (the browser's
    # cross-reference links). Empty when ids already carry the citation form (Keay).
    cite_as: list[str] = []
    # Names this source uses for another publication than the one IACCM holds under that name
    # (Conspectus "Hayes 1" is not Hayes 1972): its references by these names are not linked.
    refs_elsewhere: list[str] = []
    # Other years other books give this source ('Dressel 1895' in DICOCER): a reference with one
    # of these years, or a year in `citation`, is to this source.
    cited_years: list[int] = []
    # Ware for a form whose page states none (and no --ware override applies).
    default_ware: str | None = None
    # Descriptive, from profile.yaml: what kind of source it is (monograph, dictionary, …),
    # the PDF's file name inside the source folder, and the folder itself.
    kind: str | None = None
    # Full bibliographic citation of the source, from profile.yaml (`citation:`); *asterisks*
    # mark a title in italics.
    citation: str | None = None
    # forms-per-page only: plates printed as caption page + facing drawing page (PlatePairs)
    plates: PlatePairs | None = None
    pdf: str | None = None
    dir: Path | None = None
    rights: Rights = Rights()


def _archetype_menu() -> str:
    return "\n".join(f"  {a.id}: {a.name} — {a.gloss}" for a in ARCHETYPES)


# Non-negotiables shared by every source. {layout_body} is the per-profile section; the page
# context (title + printed page) is appended last by build_prompt().
BASE_PROMPT = """You are cataloguing the published ceramic typology "{short_title}" \
(printed page {printed_page}). The page image is attached.

Breadth is critical (this is the project's first rule): enumerate EVERY distinct published form
relevant to this page — never skip one and never merge two forms into one. A missed form becomes
an unfindable candidate later.

Copyright: return FACTS ONLY. Paraphrase diagnostic features IN YOUR OWN WORDS — never copy the
book's sentences verbatim. We store pointers and facts, never page content.

{layout_body}

For each form return:
- ware: see the layout note above.
- form_id: see the layout note above.
- vessel_class: the shape word(s) exactly as printed in the book's own language (do not translate \
yourself — it is canonicalized to English downstream).
- part_types: zero or more of: {part_values}.
- description: a SHORT paraphrase of the diagnostic features (rim, wall, base, decoration).
- origin / contents: production origin/region and transported product if the page states them
  (e.g. origin "Baetica", contents "wine"); else null.
- date_start / date_end: years if given (negative = BCE), else null.
- cross_refs: any printed equivalences to OTHER typologies (e.g. "Hayes 50B", "Lamboglia 40").
- archetype_ids: the 1–2 closest gross-shape archetypes from this controlled vocabulary:
{archetype_menu}
- figure_label / item_label: the printed plate/figure label and the item number on it, if shown.
- bbox: if this form's PROFILE DRAWING appears on this page, a tight normalized box
  [x0,y0,x1,y1] (0–1, origin top-left) around just that drawing; null if it is only described.
"""


def _load_profile(path: Path) -> SourceProfile:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    try:
        data["short_title"] = data.pop("title")
        data["prompt_body"] = data.pop("prompt").rstrip("\n")
    except KeyError as e:
        raise ValueError(f"{path}: missing {e.args[0]!r}") from None
    return SourceProfile(slug=path.parent.name, dir=path.parent, **data)


@lru_cache
def load_profiles(sources: Path) -> dict[str, SourceProfile]:
    """Every ``<sources>/<slug>/profile.yaml``, keyed by folder name."""
    return {p.parent.name: _load_profile(p) for p in sorted(sources.glob("*/profile.yaml"))}


class _Profiles(Mapping[str, SourceProfile]):
    """``PROFILES``: the profiles under the configured sources dir, read on first use."""

    def _all(self) -> dict[str, SourceProfile]:
        return load_profiles(get_settings().sources_path)

    def __getitem__(self, slug: str) -> SourceProfile:
        return self._all()[slug]

    def __iter__(self) -> Iterator[str]:
        return iter(self._all())

    def __len__(self) -> int:
        return len(self._all())


PROFILES: Mapping[str, SourceProfile] = _Profiles()


def get_profile(slug: str) -> SourceProfile:
    try:
        return PROFILES[slug]
    except KeyError:
        known = ", ".join(sorted(PROFILES))
        raise KeyError(f"unknown source profile {slug!r}; known: {known}") from None


PREV_PAGE_NOTE = """
CONTEXT IMAGE: the SECOND attached image is the PREVIOUS page, for context only. Use it to see \
which form/type heading the top of THIS page continues (a page that opens mid-entry belongs to the \
last heading on the previous page). Extract NOTHING from the previous page, and give every \
`bbox` relative to the FIRST image (this page).
"""

NEXT_PAGE_NOTE = """
CONTEXT IMAGE: the {ordinal} attached image is the NEXT page, for context only. An entry whose \
heading is on THIS page may finish there: its text continues at the top of the next page, before \
the next page's first heading (a specimen list runs over; the date, description, discussion or \
cross-references follow). For the forms whose heading is on THIS page, complete date_start / \
date_end, cross_refs and the description from that continuation when this page does not give \
them — e.g. a "Suggested date" or "Chrono." printed after the page break. Do NOT emit any form \
whose heading is on the next page, take nothing from the next page's own entries or drawings, and \
give every `bbox` relative to the FIRST image (this page).
"""


PLATE_PAIR_NOTE = """
TWO IMAGES: the FIRST is the plate's CAPTION page (a numbered list: drawing number → form, a \
"Prototipo" mark for the type specimen, the source and the text page); the SECOND is the facing \
DRAWING page, whose drawings carry those numbers. Read the forms from the caption and find each \
drawing on the second image by its number. Give every `bbox` relative to the SECOND image (the \
drawing page), tight around that one drawing.
"""


def is_plate_caption(profile: SourceProfile, page_pdf: int) -> bool | None:
    """True: a caption page (read with the next page); False: a drawing page (no call of its own);
    None: not in the plates."""
    pl = profile.plates
    if pl is None or not pl.first <= page_pdf <= pl.last:
        return None
    return (page_pdf - pl.first) % 2 == 0


def build_plate_prompt(profile: SourceProfile, printed_page: int, ware: str | None = None) -> str:
    assert profile.plates is not None
    plate_profile = profile.model_copy(update={"prompt_body": profile.plates.prompt.rstrip()})
    return build_prompt(plate_profile, printed_page, ware=ware) + PLATE_PAIR_NOTE


def build_prompt(
    profile: SourceProfile,
    printed_page: int,
    ware: str | None = None,
    with_prev: bool = False,
    with_next: bool = False,
) -> str:
    """Compose the full extraction prompt: shared base + profile layout body + page context.

    ``ware`` (from ``iaccm ingest --ware``) is for section-organized books whose ware never appears
    on the page: it is stated as authoritative context so the model assigns it to every form."""
    prompt = BASE_PROMPT.format(
        short_title=profile.short_title,
        printed_page=printed_page,
        layout_body=profile.prompt_body,
        part_values=", ".join(p.value for p in PartType),
        archetype_menu=_archetype_menu(),
    )
    if ware:
        prompt += (
            f"\nWARE (authoritative for this page range): every form on this page belongs to "
            f'"{ware}". Use it as the `ware` for all of them; ignore the page\'s running header.\n'
        )
    if with_prev:
        prompt += PREV_PAGE_NOTE
    if with_next:  # attached after the previous page, when both are
        prompt += NEXT_PAGE_NOTE.format(ordinal="THIRD" if with_prev else "SECOND")
    return prompt


__all__ = [
    "SourceProfile", "PlatePairs", "PROFILES", "get_profile", "load_profiles", "build_prompt",
    "build_plate_prompt", "is_plate_caption",
]
