"""Further drawings of one form (``FormRecord.drawings``): merge, hand records, the browser's
crops and pages, and how ``shapes`` picks the drawing to model. Offline; no PDFs, no model calls."""

from __future__ import annotations

from iaccm.browse import pages
from iaccm.browse.build import Image, StaticLinks
from iaccm.browse.index import BrowseIndex
from iaccm.catalog.models import FormRecord, SourcePointer
from iaccm.ingest.profiles import SourceProfile

TITLE = "Kapitän 1961 Klio"


def ptr(page: int, box: list[float] | None, fig: str = "Abb. 1", item: str | None = None,
        ) -> SourcePointer:
    return SourcePointer(short_title=TITLE, source_file="k.pdf", page_printed=page,
                         page_pdf=page - 275, figure_label=fig, item_label=item, bbox=box)


def rec(**kw: object) -> FormRecord:
    return FormRecord(id="Kapitän II", ware="A-ORI", vessel_class="amphora",
                      source=ptr(297, [0.1, 0.1, 0.4, 0.5], item="a"), **kw)  # type: ignore[arg-type]


def test_all_drawings_main_first_and_only_located() -> None:
    r = rec(drawings=[ptr(297, [0.6, 0.1, 0.9, 0.4], item="b"), ptr(297, None)])
    assert [d.item_label for d in r.all_drawings()] == ["a", "b"]
    assert FormRecord(id="x", ware="w", vessel_class="").all_drawings() == []


def test_union_keeps_further_drawings_once() -> None:
    b = ptr(297, [0.6, 0.1, 0.9, 0.4], item="b")
    c = ptr(295, [0.1, 0.6, 0.3, 0.9], item="c")
    a = rec(drawings=[b])
    m = a.union(rec(drawings=[b, c]))
    assert [d.item_label for d in m.drawings] == ["b", "c"]
    assert m.union(m) == m
    # a further drawing that repeats the main one is not listed twice
    assert rec(drawings=[]).union(rec(drawings=[ptr(297, [0.1, 0.1, 0.4, 0.5])])).drawings == []


def test_hand_records_complete_each_further_drawing(tmp_path, monkeypatch) -> None:
    from iaccm import config
    from iaccm.ingest.hand_records import load_hand_records

    (tmp_path / "sources" / "k").mkdir(parents=True)
    (tmp_path / "sources" / "k" / "records.yaml").write_text(
        "records:\n  - id: Kapitän II\n    ware: A-ORI\n    vessel_class: amphora\n"
        "    page_printed: 297\n    figure_label: Abb. 1\n    item_label: a\n"
        "    bbox: [0.1, 0.1, 0.4, 0.5]\n    drawings:\n      - page_printed: 297\n"
        "        figure_label: Abb. 1\n        item_label: b\n        bbox: [0.6, 0.1, 0.9, 0.4]\n",
        encoding="utf-8")
    monkeypatch.setenv("IACCM_ROOT", str(tmp_path))
    config.get_settings.cache_clear()
    try:
        prof = SourceProfile(slug="k", short_title=TITLE, pdf="k.pdf", page_offset=-275,
                             layout="entry-per-page", prompt_body="")
        (r,) = load_hand_records(prof)
    finally:
        config.get_settings.cache_clear()
    (d,) = r.drawings
    assert (d.short_title, d.source_file, d.page_pdf, d.item_label) == (TITLE, "k.pdf", 22, "b")
    assert r.source is not None and r.source.page_pdf == 22


def _ix(r: FormRecord) -> BrowseIndex:
    prof = SourceProfile(slug="kapitan-1961", short_title=TITLE, page_offset=-275,
                         layout="entry-per-page", prompt_body="")
    return BrowseIndex([r], {"kapitan-1961": prof})


def test_record_page_shows_further_drawings() -> None:
    r = rec(drawings=[ptr(297, [0.6, 0.1, 0.9, 0.4], item="b")])
    page = pages.record_page(_ix(r), r, pages.Drawing("ok", r, "k.pdf"))
    assert "Further drawings of this form" in page and "d=1" in page and "Abb. 1 b" in page
    bare = rec()
    assert "Further drawings" not in pages.record_page(_ix(bare), bare,
                                                       pages.Drawing("ok", bare, "k.pdf"))


def test_static_links_address_further_drawings() -> None:
    r = rec(drawings=[ptr(297, [0.6, 0.1, 0.9, 0.4]), ptr(297, [0.6, 0.5, 0.9, 0.9])])
    lk = StaticLinks({r.id: Image("main", r, None, (("b1", None), (None, None)))})
    assert lk.crop(r.id) == "/img/main.webp" and lk.crop(r.id, 1) == "/img/b1.webp"
    assert lk.crop(r.id, 2) is None and lk.crop(r.id, 3) is None and lk.page(r.id, 1) is None


def test_server_serves_further_drawings_on_loopback_only(tmp_path, monkeypatch) -> None:
    from iaccm import config
    from iaccm.browse.server import BrowserApp
    from iaccm.catalog.store import CatalogStore
    from iaccm.ingest.profiles import load_profiles

    monkeypatch.setenv("IACCM_ROOT", str(tmp_path))
    monkeypatch.setenv("IACCM_LOG_TO_FILE", "false")
    config.get_settings.cache_clear()
    load_profiles.cache_clear()
    try:
        r = rec(drawings=[ptr(297, [0.6, 0.1, 0.9, 0.4])])
        CatalogStore().save([r])
        local, remote = BrowserApp(crops_enabled=True), BrowserApp(crops_enabled=False)
        assert remote.handle("/crop", {"id": [r.id], "d": ["1"]}).status == 403
        assert local.handle("/crop", {"id": [r.id], "d": ["1"]}).status == 404  # no PDF here
        assert local.handle("/crop", {"id": [r.id], "d": ["2"]}).status == 404  # no such drawing
    finally:
        config.get_settings.cache_clear()
        load_profiles.cache_clear()


def test_shapes_ranking_of_a_forms_drawings() -> None:
    from types import SimpleNamespace

    from iaccm.shape.pipeline import _score

    def ex(handles: int = 0, *flags: str) -> SimpleNamespace:
        return SimpleNamespace(handles=[0] * handles, flags=list(flags))

    whole, frag = {"complete_to_axis": True, "px_height": 100}, {"px_height": 900}
    # hatching read as many handles, or an axis guessed from the silhouette: last
    assert _score(frag, ex()) > _score(whole, ex(23))  # type: ignore[arg-type]
    assert _score(frag, ex()) > _score(whole, ex(0, "symmetry_axis"))  # type: ignore[arg-type]
    assert _score(whole, ex()) > _score(frag, ex(2))  # type: ignore[arg-type]
    assert _score(frag, ex(2)) > _score({"px_height": 950}, ex())  # type: ignore[arg-type]
    assert _score(frag, ex(0, "outline")) > _score(frag, ex(0, "extra_ink"))  # type: ignore[arg-type]
    assert _score({"px_height": 950}, ex()) > _score(frag, ex())  # type: ignore[arg-type]


def test_shapes_drawing_can_be_pinned_in_review(tmp_path, monkeypatch) -> None:
    from iaccm import config
    from iaccm.shape.pipeline import pinned_drawing

    (tmp_path / "sources" / "k").mkdir(parents=True)
    (tmp_path / "sources" / "k" / "shapes.yaml").write_text(
        "drawing:\n  Kapitän II: 1\n", encoding="utf-8")
    monkeypatch.setenv("IACCM_ROOT", str(tmp_path))
    config.get_settings.cache_clear()
    try:
        assert pinned_drawing("k") == {"Kapitän II": 1}
        assert pinned_drawing("absent") == {}
    finally:
        config.get_settings.cache_clear()


def test_store_omits_empty_drawings(tmp_path) -> None:
    """Records without further drawings serialize exactly as before the field existed."""
    from iaccm.catalog.store import CatalogStore

    st = CatalogStore(tmp_path / "c.jsonl")
    st.save([rec(), rec(drawings=[ptr(297, [0.6, 0.1, 0.9, 0.4])])])
    plain, extra = (tmp_path / "c.jsonl").read_text(encoding="utf-8").splitlines()
    assert '"drawings"' not in plain and '"rotate"' not in plain
    assert '"drawings"' in extra and '"rotate"' not in extra
    assert [r.drawings for r in st][1][0].bbox == [0.6, 0.1, 0.9, 0.4]


def test_kapitan_citations_and_names_link() -> None:
    from iaccm.browse.index import ref_key

    keys = {ref_key(t) for t in ("Kapitän II", "Kapitan II", "Kapitän 1961 type II", "Kapitän 2")}
    assert keys == {ref_key("Kapitän II")}
    assert ref_key("Kapitän I") != ref_key("Kapitän II")
    prof = SourceProfile(slug="s", short_title="S", page_offset=0, layout="entry-per-page",
                         prompt_body="")
    named = FormRecord(id="Amphore orientale Kapitän 2", ware="Amphore orientale",
                       vessel_class="amphora")
    dico = FormRecord(id="A-ORI Kap2", ware="A-ORI", vessel_class="amphora",
                      cross_refs=["Kapitän 1961 type II"])
    ix = BrowseIndex([named, dico, rec()], {"s": prof})
    assert ix.implied_refs(named) == ["Kapitän 2"]
    assert ix.implied_refs(dico) == []  # already cites it
    assert ix.implied_refs(rec()) == []  # Kapitän's own record
