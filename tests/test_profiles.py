"""Per-source ingest-profile contract tests — no model calls, no PDFs.

This is the seam that keeps "adding a source is a folder, not code" honest: every
sources/<slug>/profile.yaml must be self-consistent and compose a prompt without blowing up, so a
new source's profile fails CI here (cheaply) rather than at ingest time. Add a source → it is
exercised automatically.
"""

from __future__ import annotations

import re

import pytest

from iaccm.ingest.profiles import PROFILES, SourceProfile, build_prompt

PROFILE_ITEMS = sorted(PROFILES.items())


@pytest.mark.parametrize("slug,profile", PROFILE_ITEMS, ids=[s for s, _ in PROFILE_ITEMS])
def test_profile_is_well_formed(slug: str, profile: SourceProfile) -> None:
    assert profile.slug == slug, "registry key must equal the profile's own slug"
    assert profile.short_title.strip()
    assert isinstance(profile.page_offset, int)
    assert profile.dpi > 0
    assert profile.layout in {"forms-per-page", "entry-per-page", "class-window"}
    assert profile.prompt_body.strip()


@pytest.mark.parametrize("slug,profile", PROFILE_ITEMS, ids=[s for s, _ in PROFILE_ITEMS])
def test_build_prompt_composes(slug: str, profile: SourceProfile) -> None:
    # Must not raise KeyError on the format placeholders, and must carry the shared non-negotiables.
    prompt = build_prompt(profile, 100)
    assert profile.short_title in prompt
    assert "Breadth is critical" in prompt  # the breadth rule is inherited by every source
    assert "Paraphrase" in prompt  # the copyright firewall is inherited by every source
    assert profile.prompt_body[:40] in prompt  # the layout body was actually injected


@pytest.mark.parametrize("slug,profile", PROFILE_ITEMS, ids=[s for s, _ in PROFILE_ITEMS])
def test_class_window_requires_header_regex(slug: str, profile: SourceProfile) -> None:
    if profile.layout != "class-window":
        return
    assert profile.window_header, "class-window layout needs a window_header regex"
    rx = re.compile(profile.window_header, re.MULTILINE)
    assert rx.groups >= 1, "window_header must have one capture group (the class number)"
    # It must match a real header line and NOT a running-text reference (the false-positive risk).
    assert rx.search("CLASS 4 (Dressel 1B)")
    assert not rx.search("as discussed for Class 27 above")


def test_prev_page_context_note_only_when_attached() -> None:
    hayes = PROFILES["hayes-1972"]
    assert hayes.prev_page_context
    assert "CONTEXT IMAGE" in build_prompt(hayes, 333, with_prev=True)
    assert "CONTEXT IMAGE" not in build_prompt(hayes, 333)


def test_page_images_attach_previous_page_for_context(monkeypatch) -> None:
    from pathlib import Path

    from iaccm.ingest import pdf

    monkeypatch.setattr(pdf, "render_page", lambda _p, n, dpi=200: Path(f"/r/{n}.png"))
    monkeypatch.setattr(pdf, "_page_count", lambda _p: 527)
    hayes = PROFILES["hayes-1972"]
    assert pdf._page_images(Path("x.pdf"), hayes, 359, 200) == [
        Path("/r/359.png"), Path("/r/358.png"), Path("/r/360.png"),  # this, previous, next
    ]
    assert pdf._page_images(Path("x.pdf"), hayes, 1, 200) == [Path("/r/1.png"), Path("/r/2.png")]
    assert pdf._page_images(Path("x.pdf"), hayes, 527, 200) == [
        Path("/r/527.png"), Path("/r/526.png"),  # last page: no next
    ]
    sciallano = PROFILES["sciallano-1994"]  # no page context
    assert pdf._page_images(Path("x.pdf"), sciallano, 50, 200) == [Path("/r/50.png")]
    assert pdf._page_images(Path("x.pdf"), PROFILES["dicocer"], 50, 200) == [  # next only
        Path("/r/50.png"), Path("/r/51.png"),
    ]
    keay = PROFILES["keay-1984"]  # previous only
    assert pdf._page_images(Path("x.pdf"), keay, 60, 200) == [Path("/r/60.png"), Path("/r/59.png")]


def test_next_page_note_names_the_right_image(monkeypatch) -> None:
    from pathlib import Path

    from iaccm.ingest import pdf

    monkeypatch.setattr(pdf, "_page_count", lambda _p: 527)
    hayes = PROFILES["hayes-1972"]
    both = pdf._page_prompt(Path("x.pdf"), hayes, 333, 359, None)
    assert "SECOND attached image is the PREVIOUS" in both
    assert "THIRD attached image is the NEXT" in both
    first = pdf._page_prompt(Path("x.pdf"), hayes, 1, 1, None)  # no previous page
    assert "PREVIOUS" not in first and "SECOND attached image is the NEXT" in first
    last = pdf._page_prompt(Path("x.pdf"), hayes, 527, 527, None)
    assert "NEXT page" not in last
    assert "NEXT page" not in build_prompt(PROFILES["keay-1984"], 60, with_prev=True)


def test_apply_rules_fixes_existing_records_idempotently(tmp_path, monkeypatch,
                                                         copy_source) -> None:
    from typer.testing import CliRunner

    from iaccm import config
    from iaccm.catalog.models import FormRecord, SourcePointer
    from iaccm.catalog.store import CatalogStore
    from iaccm.cli import app

    copy_source(tmp_path, "hayes-1972")
    monkeypatch.setenv("IACCM_ROOT", str(tmp_path))
    monkeypatch.setenv("IACCM_LOG_TO_FILE", "false")
    config.get_settings.cache_clear()
    try:
        hayes = FormRecord(
            id="African Red Slip Ware Form 67", ware="African Red Slip Ware", vessel_class="bowl",
            source=SourcePointer(short_title="Hayes 1972 Late Roman Pottery",
                                 page_printed=138, page_pdf=138),
        )
        other = FormRecord(
            id="CLAIR-C Dn9.11", ware="CLAIR-C", vessel_class="lid",
            source=SourcePointer(short_title="DICOCER (Lattara 6)", page_printed=40, page_pdf=42),
        )
        CatalogStore().save([other, hayes])
        runner = CliRunner()
        assert runner.invoke(app, ["apply-rules", "hayes-1972", "--dry-run"]).exit_code == 0
        assert {r.id: r.source.page_printed for r in CatalogStore()}[hayes.id] == 138  # untouched
        res = runner.invoke(app, ["apply-rules", "hayes-1972"])
        assert res.exit_code == 0, res.output
        pages = {r.id: r.source.page_printed for r in CatalogStore()}
        assert pages == {hayes.id: 112, other.id: 40}  # only Hayes changed
        again = runner.invoke(app, ["apply-rules", "hayes-1972"])
        assert "already up to date" in again.output
    finally:
        config.get_settings.cache_clear()


def test_hayes_form_ids() -> None:
    from iaccm.ingest.source_rules import load_rules

    rules = load_rules("hayes-1972")
    assert rules is not None
    hayes_form_id = rules.hayes_form_id

    assert hayes_form_id("Late Roman C Ware Form 6.2") == "Late Roman C Ware Form 6"
    assert hayes_form_id("African Red Slip Ware Form 171.51") == "African Red Slip Ware Form 171"
    assert hayes_form_id("African Red Slip Ware Form 9A.1") == "African Red Slip Ware Form 9A"
    assert hayes_form_id("Late Roman C Ware Form 3 Type F") == "Late Roman C Ware Form 3F"
    for v in ("Form 70var", "Form 70 variant", "Form 70 Variant", "Form 70 var."):
        assert hayes_form_id(f"African Red Slip Ware {v}") == "African Red Slip Ware Form 70 var."
    for keep in ("African Red Slip Ware Form 14/17", "Late Roman C Ware Stamp 70",
                 "African Red Slip Ware Form 50A/B", "Late Roman C Ware Form 3D"):
        assert hayes_form_id(keep) == keep


def test_hayes_rule_merges_a_specimen_into_its_form() -> None:
    from iaccm.catalog.models import FormRecord, SourcePointer
    from iaccm.ingest.source_rules import apply_source_rules

    def rec(i: str, desc: str, page: int) -> FormRecord:
        return FormRecord(
            id=i, ware="Late Roman C Ware", vessel_class="bowl", description=desc,
            source=SourcePointer(short_title="Hayes 1972 Late Roman Pottery",
                                 page_printed=page, page_pdf=page),
        )

    out = apply_source_rules("hayes-1972", [rec("Late Roman C Ware Form 6", "form", 366),
                                            rec("Late Roman C Ware Form 6.2", "specimen", 367)])
    assert [r.id for r in out] == ["Late Roman C Ware Form 6"]
    assert out[0].source is not None and out[0].source.page_printed == 340


def test_hayes_rule_records_the_printed_page() -> None:
    from iaccm.catalog.models import FormRecord, SourcePointer
    from iaccm.ingest.source_rules import get_rules

    rule = get_rules("hayes-1972")
    assert rule is not None
    rec = FormRecord(
        id="African Red Slip Ware Form 67", ware="African Red Slip Ware", vessel_class="bowl",
        source=SourcePointer(short_title="Hayes 1972", page_printed=138, page_pdf=138),
    )
    out = rule(rec)
    assert out.source is not None and (out.source.page_printed, out.source.page_pdf) == (112, 138)


@pytest.mark.parametrize("slug,profile", PROFILE_ITEMS, ids=[s for s, _ in PROFILE_ITEMS])
def test_source_folder_is_a_complete_package(slug: str, profile: SourceProfile) -> None:
    """Each sources/<slug>/ names its PDF, has a README, and any rules.py loads and has record()."""
    from iaccm.ingest.source_rules import get_rules, rules_path

    assert profile.dir is not None and profile.dir.name == slug
    assert profile.pdf, "profile.yaml must name the source PDF (`pdf:`)"
    assert profile.kind, "profile.yaml must say what kind of source it is (`kind:`)"
    assert (profile.dir / "README.md").exists(), "every source folder has a README.md"
    if rules_path(slug).exists():
        assert get_rules(slug) is not None


def test_bbox_accepts_a_list_or_an_object() -> None:
    """Open models return the bbox as [x0, y0, x1, y1] (the prompt's own shape); a page whose
    forms all failed validation on this was lost once (DICOCER p.196)."""
    from iaccm.ingest.pdf import PageForms

    pf = PageForms.model_validate({"forms": [
        {"ware": "CLAIR-D", "form_id": "106", "vessel_class": "plat", "bbox": [0.1, 0.2, 0.3, 0.4]},
        {"ware": "CLAIR-D", "form_id": "107", "vessel_class": "plat",
         "bbox": {"x0": 0.1, "y0": 0.2, "x1": 0.3, "y1": 0.4}},
    ]})
    assert pf.forms[0].bbox == pf.forms[1].bbox


def test_dicocer_rules_take_the_printed_entry() -> None:
    """DICOCER's facts come from its text layer (sources/dicocer/evidence/entries.yaml): printed id
    spelling, printed Chrono. (an open model flipped AD dates to BCE), the cited Hayes form; a
    record that is not a printed entry (read off an introduction chart) is dropped."""
    from iaccm.catalog.models import FormRecord
    from iaccm.ingest.source_rules import apply_source_rules

    def rec(i: str, ware: str, start: int | None = None, end: int | None = None) -> FormRecord:
        return FormRecord(id=i, ware=ware, vessel_class="plate", date_start=start, date_end=end)

    out = {r.id: r for r in apply_source_rules("dicocer", [
        rec("CLAIR-D 61 A", "CLAIR-D", -325, -400),
        rec("CLAIR-D Hayes 58", "CLAIR-D", -300, 500),
        rec("A-AFR 3/ 5", "A-AFR"),
    ])}
    assert set(out) == {"CLAIR-D 61A", "A-AFR 3/5"}
    assert (out["CLAIR-D 61A"].date_start, out["CLAIR-D 61A"].date_end) == (325, 400)
    assert "Hayes 61A" in out["CLAIR-D 61A"].cross_refs


def test_dicocer_drawing_boxes_come_from_the_pdf() -> None:
    """DICOCER's drawing boxes are located in the PDF (evidence/drawings.yaml: frame above the
    heading, images inside it), not taken from the model; the page comes with the box (the model
    was a page early for 761 records); a series heading printed with no drawing gets no box."""
    from iaccm.catalog.models import FormRecord, SourcePointer
    from iaccm.ingest.source_rules import apply_source_rules

    def rec(i: str, page: int) -> FormRecord:
        return FormRecord(id=i, ware=i.split()[0], vessel_class="jar", source=SourcePointer(
            short_title="DICOCER (Lattara 6)", page_printed=page - 2, page_pdf=page,
            bbox=[0.3, 0.3, 0.6, 0.6]))

    out = {r.id: r for r in apply_source_rules("dicocer", [
        rec("CNT-LOR J2a", 300), rec("AT-FN Al1", 92), rec("A-GRE Cor0", 40)])}
    j2a = out["CNT-LOR J2a"].source
    assert j2a.page_pdf == 300 and j2a.bbox[0] > 0.36 and j2a.bbox[3] < 0.28  # above its heading
    assert out["AT-FN Al1"].source.page_pdf == 93
    assert out["A-GRE Cor0"].source.bbox is None


def test_atlante_ids_keep_the_fields_citation() -> None:
    """Atlante II: ware from the page range, id as each field cites it, OCR digits repaired."""
    from iaccm.catalog.models import FormRecord, SourcePointer
    from iaccm.ingest.source_rules import apply_source_rules, load_rules

    m = load_rules("atlante-ii-1985")
    assert m is not None
    assert m.form_id("ESA", "Forma 4oC") == ("ESA Hayes 40C", True)
    assert m.form_id("Cypriot Sigillata", "FORMA X 38")[0] == "Cypriot Sigillata Hayes P38"
    assert m.form_id("Thin-walled", "Tipo 1/23")[0] == "Thin-walled Ricci 1/23"
    assert m.form_id("Thin-walled", "21391")[0] == "Thin-walled Ricci 2/391"  # slash read as "1"
    assert m.form_id("TSI", "Forma IT.")[0] == "TSI Pucci II"
    assert m.form_id("Çandarlı", "Forma L zo") == ("Çandarlı L20", False)  # 'z' is a guess
    rec = FormRecord(id="Forma 42", ware="SIGILLATE ORIENTALI", vessel_class="coppa",
                     source=SourcePointer(short_title="Atlante II 1985", page_printed=45,
                                          page_pdf=45))
    out = apply_source_rules("atlante-ii-1985", [rec])[0]
    assert (out.id, out.ware, out.source and out.source.page_printed) == ("ESA Hayes 42", "ESA", 33)


def test_plate_pairs_read_caption_and_drawing_together(monkeypatch) -> None:
    """Atlante plates: a caption page is read with its facing drawing page in one call; the
    drawing page gets no call of its own; records point at the drawing page (the boxes are on
    it)."""
    from pathlib import Path

    from iaccm.ingest import pdf
    from iaccm.ingest.pdf import ExtractedForm
    from iaccm.ingest.profiles import is_plate_caption

    atl = PROFILES["atlante-ii-1985"]
    assert is_plate_caption(atl, 417) is True and is_plate_caption(atl, 418) is False
    assert is_plate_caption(atl, 300) is None
    monkeypatch.setattr(pdf, "render_page", lambda _p, n, dpi=200: Path(f"/r/{n}.png"))
    monkeypatch.setattr(pdf, "_page_count", lambda _p: 736)
    units = list(pdf._page_units(Path("a.pdf"), atl, [427, 428, 44], set(), 200, "cs", "t", None))
    assert [u.key for u in units] == [427, 44]
    assert units[0].images == [Path("/r/427.png"), Path("/r/428.png")]
    assert "SECOND image" in units[0].prompt and "PLATE" in units[0].prompt
    rec = units[0].to_record(ExtractedForm(ware="ESA", form_id="Forma 42", vessel_class="coppa"))
    assert rec.source is not None and rec.source.page_pdf == 428
    assert (rec.id, rec.ware) == ("ESA Hayes 42", "ESA")
    assert "SECOND image" not in units[1].prompt  # a text page: the ordinary prompt


def test_atlante_tsni_plain_forms_take_the_first_typology_named() -> None:
    from iaccm.ingest.source_rules import load_rules

    m = load_rules("atlante-ii-1985")
    assert m is not None
    assert m.form_id("TSNI", "9. Forma GOUDINEAU 7")[0] == "TSNI Goud. 7"
    assert m.form_id("TSNI", "Forma DRAGENDORFF 17A - HALTERN 2 - GOUDINEAU 26")[0] == (
        "TSNI Drag. 17A")
    garbled = "Dr29end0rff17A-H21tern2-G0ud1ne2u26"  # as the first text run stored it
    assert m.form_id("TSNI", garbled)[0] == "TSNI Drag. 17A"
    assert m.form_id("TSNI", "Forma 10 DD — MAGDALENSBERG 5")[0] == "TSNI Mazzeo Saracino 10D"
    pontic = m.form_id("Pontic Sigillata", "II. Grandi vassoi ovali")[0]
    assert pontic == "Pontic Sigillata Hayes II"
    for done in ("TSNI Goud. 7", "ESA Hayes rare h", "TSH Mezquíriz 37 tarda A"):
        ware = done.split(" ")[0]
        assert m.form_id(ware, done)[0] == done  # idempotent


def test_atlante_plate_ids_and_type_dates() -> None:
    from iaccm.catalog.models import FormRecord
    from iaccm.ingest.source_rules import load_rules

    m = load_rules("atlante-ii-1985")
    assert m is not None
    assert m.form_id("Thin-walled", "Tipo 1/100 = MAYET XVIII")[0] == "Thin-walled Ricci 1/100"
    assert m.form_id("TSI", "III. VARIETÀ 2")[0] == "TSI Pucci III var. 2"
    assert m.form_id("TSH", "37T.a")[0] == "TSH Mezquíriz 37 tarda A"
    assert m.form_id("ESA", "Forma tarda c")[0] == "ESA Hayes tarda c"

    def rec(i: str, start: int | None = None) -> FormRecord:
        return FormRecord(id=i, ware="TSI", vessel_class="cup", date_start=start,
                          date_end=start and start + 50)

    recs = [rec("TSI Pucci III", 10), rec("TSI Pucci III var. 2"), rec("TSI Pucci N. 4"),
            rec("Thin-walled Ricci Decorazione 5")]
    out = {r.id: r for r in m.group(recs)}
    assert set(out) == {"TSI Pucci III", "TSI Pucci III var. 2"}  # rims, motifs: not forms
    assert out["TSI Pucci III var. 2"].date_start == 10  # a variety takes its form's date


def test_rights_default_and_pages_need_a_free_status() -> None:
    """A source is in copyright, crops only, unless its profile says otherwise; whole pages can be
    shared only for a source marked public domain or openly licensed."""
    import pytest

    from iaccm.ingest.profiles import PROFILES, Rights

    assert PROFILES["hayes-1972"].rights == Rights()
    assert (PROFILES["oelmann-1914"].rights.status, PROFILES["oelmann-1914"].rights.share) == (
        "public-domain-us", "pages")
    with pytest.raises(ValueError):
        Rights(share="pages")


def test_hand_records_take_their_pointer_from_the_profile() -> None:
    """records.yaml (a source encoded by hand): the source pointer is completed from profile.yaml
    (title, file, PDF page = printed + offset)."""
    from iaccm.ingest.hand_records import load_hand_records
    from iaccm.ingest.profiles import PROFILES

    (nb,) = load_hand_records(PROFILES["oelmann-1914"])
    assert nb.id == "Niederbieber 77" and nb.ware == "A-ORI" and nb.extracted_by == ["claude-desktop-chat:claude-opus-5-5"]
    src = nb.source
    assert (src.short_title, src.page_printed, src.page_pdf) == ("Oelmann 1914 Niederbieber", 65, 1)
    assert src.source_file == "Oelmann_1914_Niederbieber_p065.pdf" and src.figure_label == "Abb. 47"
