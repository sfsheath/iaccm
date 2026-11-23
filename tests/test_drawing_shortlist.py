"""Fixes from the Hayes 67 diagnosis. Hermetic — no model, no PDFs.

* The drawing slots go to the forms a text read makes plausible (call 2a), not to catalogue order.
* A multi-page entry keeps its opening definition when a later page's text is longer.
* A cross-reference boost matches whole tokens ("Hayes 5" is not inside "Hayes 59").
"""

from __future__ import annotations

from pathlib import Path

from iaccm.agent import identify
from iaccm.agent.identify import Identifier, RankResult, Shortlist, TriageResult
from iaccm.catalog.models import FormRecord, PartType, SourcePointer
from iaccm.catalog.store import CatalogStore
from iaccm.retrieve.search import Retriever


def _form(n: int, page: int | None = None, desc: str = "", xrefs: list[str] | None = None):
    return FormRecord(
        id=f"ARS Form {n}",
        ware="ARS",
        vessel_class="dish",
        part_types=[PartType.RIM],
        description=desc,
        description_by_page={page: desc} if (page and desc) else {},
        cross_refs=xrefs or [],
        source=SourcePointer(
            short_title="T", source_file="t.pdf", page_printed=page or n, page_pdf=page or n,
            bbox=[0.1, 0.1, 0.2, 0.2],
        ),
    )


def _run(tmp_path, monkeypatch, shortlist: list[str]) -> dict:
    store = CatalogStore(tmp_path / "c.jsonl")
    store.save([_form(n) for n in range(1, 41)])  # 40 tied candidates; only 10 drawing slots
    monkeypatch.setattr(
        identify, "render_candidate_crops",
        lambda forms, n, dpi=200: [(Path(f"/crop/{f.id}.png"), f.id) for f in forms[:n]],
    )
    seen: dict = {"calls": []}

    class Stub:
        model_name = "stub"

        def parse(self, prompt, schema, **kw):
            seen["calls"].append(schema.__name__)
            if schema is TriageResult:
                return TriageResult(observed_parts=["rim"], ware_family="ARS")
            if schema is Shortlist:
                seen["shortlist_images"] = kw.get("images")
                return Shortlist(form_ids=shortlist)
            seen["rank_prompt"] = prompt
            return RankResult()

        def generate(self, *a, **k):
            return ""

    sherd = tmp_path / "sherd.png"
    sherd.write_bytes(b"x")
    Identifier(catalog=store, client=Stub()).step("a dish rim", images=[sherd])
    return seen


def test_shortlisted_forms_get_the_drawing_slots(tmp_path, monkeypatch) -> None:
    seen = _run(tmp_path, monkeypatch, ["ARS Form 35", "ARS Form 39", "not a real id"])
    assert seen["calls"] == ["TriageResult", "Shortlist", "RankResult"]
    assert seen["shortlist_images"] and len(seen["shortlist_images"]) == 1  # sherd only, no plates
    key = seen["rank_prompt"].split("ATTACHED IMAGES:")[1].split("CANDIDATE FORMS")[0]
    # forms 35 and 39 sit far down the tied retrieval order, yet their drawings are attached first
    assert "image 2: drawing of candidate ARS Form 35" in key
    assert "image 3: drawing of candidate ARS Form 39" in key
    assert key.count("drawing of candidate") == 10  # remaining slots topped up from retrieval order
    # breadth (rule 2): the shortlist never removes a candidate from the text set
    assert all(f"- ARS Form {n} " in seen["rank_prompt"] for n in range(1, 41))


def test_empty_shortlist_falls_back_to_retrieval_order(tmp_path, monkeypatch) -> None:
    seen = _run(tmp_path, monkeypatch, [])
    key = seen["rank_prompt"].split("ATTACHED IMAGES:")[1].split("CANDIDATE FORMS")[0]
    assert key.count("drawing of candidate") == 10


def test_multi_page_entry_keeps_its_opening_definition() -> None:
    head = _form(67, page=138, desc="Large bowl with a two-part flaring rim.")
    cont = _form(67, page=139, desc="Stamped decoration occurs in several schemes, " + "x" * 200)
    # whichever page is merged first, the result reads in page order and keeps the short opening
    for merged in (head.union(cont), cont.union(head)):
        assert merged.description.startswith("Large bowl with a two-part flaring rim.")
        assert "several schemes" in merged.description
    # re-ingesting a page REPLACES that page's piece (no unbounded growth)
    again = head.union(cont).union(_form(67, page=138, desc="Large bowl, two-part rim (v2)."))
    assert again.description.startswith("Large bowl, two-part rim (v2).")
    assert "two-part flaring rim" not in again.description
    assert head.union(head) == head  # idempotent


def test_legacy_text_is_kept_last_and_never_overwritten() -> None:
    # A legacy record's text has no known page (its source points at the FIGURE page), so a fresh
    # read of that figure page must not replace it — partial re-ingest may never lose text.
    legacy = _form(67, page=140).model_copy(update={"description": "Old merged text."})
    fresh = _form(67, page=138, desc="Large bowl with a two-part flaring rim.")
    merged = legacy.union(fresh).union(_form(67, page=140, desc="Fig. 19 profile."))
    assert merged.description == (
        "Large bowl with a two-part flaring rim. Fig. 19 profile. Old merged text."
    )
    assert merged.union(fresh) == merged  # idempotent


def test_cross_ref_boost_matches_whole_tokens(tmp_path) -> None:
    store = CatalogStore(tmp_path / "c.jsonl")
    store.save(
        [_form(1, xrefs=["Hayes 5"]), _form(2, xrefs=["Hayes 59"]), _form(3, xrefs=["Hayes 6?"])]
    )
    _, xrefs = Retriever(store).boost_terms("points to the Hayes 59 / Hayes 61 family")
    assert xrefs == ["Hayes 59"]


def test_one_ware_cannot_take_every_drawing_slot(tmp_path) -> None:
    """A wrong ware read at triage (ARS read as Italian sigillata) must not starve other wares."""
    ts = [f.model_copy(update={"id": f"TS {f.id}", "ware": "TS"}) for f in map(_form, range(1, 16))]
    ars = [_form(n) for n in range(60, 70)]
    store = CatalogStore(tmp_path / "c.jsonl")
    store.save(ts + ars)

    class Stub:
        model_name = "stub"

        def parse(self, prompt, schema, **kw):
            return Shortlist(form_ids=[f.id for f in ts[:10]])  # all ten slots asked for TS

    ident = Identifier(catalog=store, client=Stub())
    picked = ident._pick_drawings(ts + ars, 10, "", "", "", "a rim")
    n_ts = sum(f.ware == "TS" for f in picked)
    assert len(picked) == 10
    assert n_ts == 10 - identify._RESERVED_OTHER_WARE_SLOTS
    assert any(f.ware == "ARS" for f in picked)


def test_named_ware_cannot_fill_the_visible_cap() -> None:
    """A ware boost outranks every shape boost; the visible text set must still hold other wares."""
    ars = [_form(n) for n in range(1, 201)]  # all boosted, ranked first
    ts = [f.model_copy(update={"id": f"TS {f.id}", "ware": "TS"}) for f in map(_form, range(1, 51))]
    shown = identify._cap_by_ware(ars + ts, 120)
    n_other = sum(f.ware == "TS" for f in shown)
    assert len(shown) == 120
    assert n_other == round(120 * identify._RESERVED_OTHER_WARE_SHARE)
    assert [f.id for f in shown if f.ware == "ARS"] == [f.id for f in ars[: 120 - n_other]]
    # other wares exhausted → the favoured ware backfills
    assert len(identify._cap_by_ware(ars + ts[:5], 120)) == 120
