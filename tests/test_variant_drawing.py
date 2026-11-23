"""Family-aware drawing resolution: a sub-form's drawing is a drawing of the parent form, so a base
form with no figure of its own (e.g. Hayes 'Form 8', drawn only as sub-forms 8A/8B) renders a
sibling variant's drawing instead of its bare text page. Hermetic — no model, no PDFs."""

from __future__ import annotations

from iaccm.catalog.models import (
    FormRecord,
    PartType,
    SourcePointer,
    form_base_id,
    resolve_drawing_form,
)


def test_form_base_id() -> None:
    assert form_base_id("African Red Slip Ware Form 8A") == "African Red Slip Ware Form 8"
    assert form_base_id("African Red Slip Ware Form 8") == "African Red Slip Ware Form 8"
    assert form_base_id("African Red Slip Ware Form 12.1") == "African Red Slip Ware Form 12"
    assert form_base_id("CLAIR-C Dn9.11") == "CLAIR-C Dn9"
    assert form_base_id("Form 2/3B") == "Form 2/3"


def _form(id_: str, *, page: int | None = None, bbox=None) -> FormRecord:
    src = None
    if page is not None:
        src = SourcePointer(
            short_title="t", source_file="hayes.pdf", page_printed=page, page_pdf=page,
            bbox=list(bbox) if bbox else None,
        )
    return FormRecord(id=id_, ware="ARS", vessel_class="bowl", part_types=[PartType.WALL],
                      source=src)


def test_resolve_uses_own_drawing_when_present() -> None:
    f = _form("ARS Form 7", page=54, bbox=(0.1, 0.2, 0.3, 0.4))
    assert resolve_drawing_form(f, [f]) is f  # has its own bbox → itself


def test_resolve_falls_back_to_sibling_variant() -> None:
    base = _form("ARS Form 8", page=53)                          # text page, no bbox
    v_a = _form("ARS Form 8A", page=58, bbox=(0.1, 0.2, 0.3, 0.4))  # the actual drawing
    v_b = _form("ARS Form 8B", page=58, bbox=(0.5, 0.6, 0.7, 0.8))
    other = _form("ARS Form 9", page=63)                         # different family, no bbox
    pool = [base, v_a, v_b, other]
    got = resolve_drawing_form(base, pool)
    assert got is v_a                          # first variant by id, has a drawing
    assert got.source.page_pdf == 58           # the FIGURE page, not the text page p.53


def test_resolve_does_not_cross_ware() -> None:
    base = _form("ARS Form 8", page=53)
    foreign = FormRecord(
        id="ITS Form 8A", ware="Italian terra sigillata", vessel_class="bowl",
        part_types=[PartType.WALL],
        source=SourcePointer(short_title="t", source_file="e.pdf", page_printed=5, page_pdf=5,
                             bbox=[0.1, 0.2, 0.3, 0.4]),
    )
    # same base_id token but different ware → not a sibling; falls back to the form's own text page
    assert resolve_drawing_form(base, [base, foreign]) is base


def test_resolve_none_when_no_drawing_and_no_source() -> None:
    bare = FormRecord(id="ARS Form 99", ware="ARS", vessel_class="bowl", part_types=[PartType.WALL])
    assert resolve_drawing_form(bare, [bare]) is None
