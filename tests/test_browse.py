"""Catalogue browser (``iaccm browse --serve``): reference linking, families, search, and the
copyright firewall on the server. Offline; no PDFs, no model calls."""

from __future__ import annotations

import pytest

from iaccm import config
from iaccm.browse.index import BrowseIndex, Query, family_key, ref_key
from iaccm.browse.server import BrowserApp, parse_year
from iaccm.catalog.models import FormRecord, SourcePointer
from iaccm.catalog.store import CatalogStore
from iaccm.ingest.profiles import SourceProfile

HAYES, KEAY, DICO = "Hayes 1972 Late Roman Pottery", "Keay 1984 Late Roman Amphorae", "DICOCER"


def prof(slug: str, title: str, cite_as: list[str] | None = None) -> SourceProfile:
    return SourceProfile(
        slug=slug, short_title=title, page_offset=0, layout="forms-per-page", prompt_body="",
        cite_as=cite_as or [],
    )


PROFILES = {
    "hayes-1972": prof("hayes-1972", HAYES, ["Hayes"]),
    "keay-1984": prof("keay-1984", KEAY),
    "dicocer": prof("dicocer", DICO),
}


def rec(i: str, ware: str, title: str, refs: list[str] | None = None, **kw) -> FormRecord:
    return FormRecord(
        id=i, ware=ware, vessel_class=kw.pop("vessel_class", "dish"), cross_refs=refs or [],
        source=SourcePointer(short_title=title, page_printed=10, page_pdf=12,
                             source_file="book.pdf", bbox=[0.1, 0.1, 0.4, 0.4]),
        **kw,
    )


ARS, LRC = "African Red Slip Ware", "Late Roman C Ware"
RECORDS = [
    rec(f"{ARS} Form 50A", ARS, HAYES, date_start=230, date_end=325),
    rec(f"{ARS} Form 50B", ARS, HAYES, ["Form 50A"], date_start=350, date_end=420),
    rec(f"{ARS} Form 3A", ARS, HAYES),
    rec(f"{ARS} Form 3B", ARS, HAYES),
    rec(f"{LRC} Form 3", LRC, HAYES),
    rec("Keay XXV", "A-AFR", KEAY, vessel_class="amphora"),
    rec("Keay XXV B", "A-AFR", KEAY, ["Hayes 1972, forme 50 B"], vessel_class="amphora",
        date_start=-50, date_end=10, corrections=["ware: 'A-ORI' → 'A-AFR' — note [p.1]"]),
    rec("CLAIR-C 50B", "CLAIR-C", DICO, ["Hayes 50B", "Keay XXV.B", "Hayes 3", "Stamp M.X 12",
                                         "Lamboglia 40 bis"]),
]


@pytest.fixture
def ix() -> BrowseIndex:
    return BrowseIndex(RECORDS, PROFILES)


def test_ref_key_canonical_forms() -> None:
    assert ref_key("Hayes 1972, forme 71A") == ref_key("Hayes 71 A") == "hayes 71a"
    assert ref_key("Keay 1984 type XXV.B") == ref_key("Keay XXVB") == "keay 25b"
    assert family_key("Keay XXV B") == "Keay XXV"
    assert family_key(f"{ARS} Form 50B") == f"{ARS} Form 50"
    assert family_key("CLAIR-C 42.1") == "CLAIR-C 42"


def test_cross_refs_resolve_between_sources(ix: BrowseIndex) -> None:
    links = {x.text: x for x in ix.links(ix.by_id["CLAIR-C 50B"])}
    assert [t.id for t in links["Hayes 50B"].targets] == [f"{ARS} Form 50B"]
    assert [t.id for t in links["Keay XXV.B"].targets] == ["Keay XXV B"]
    # Hayes numbers per ware: 'Hayes 3' is LRC Form 3 and ARS 3A/3B; on a Claire C (ARS)
    # record it is the ARS forms only (sources/ware-productions.yaml)
    assert {t.id for t in links["Hayes 3"].targets} == {f"{ARS} Form 3A", f"{ARS} Form 3B"}
    assert links["Stamp M.X 12"].match == "none"  # a shortened key must keep its number
    assert links["Lamboglia 40 bis"].targets == []
    # a long printed reference matches on its leading part
    k = ix.links(ix.by_id["Keay XXV B"])[0]
    assert [t.id for t in k.targets] == [f"{ARS} Form 50B"] and k.match == "exact"


def test_ref_key_authors_accents_and_pucci_numerals() -> None:
    assert ref_key("Goudineau 7") == ref_key("Goud. 7") == "goud 7"
    assert ref_key("Dragendorff 17 B") == "drag 17b"
    assert ref_key("TSH Mezquíriz 37A") == "tsh mezquiriz 37a"
    assert ref_key("Çandarlı L19") == "candarli l19"
    assert ref_key("Pucci VI") == ref_key("Pucci 6") == "pucci 6"


def test_pucci_variety_lists_link_each_variety() -> None:
    atl = "Atlante II 1985"
    recs = [rec("TSI Pucci VI", "TSI", atl), *(rec(f"TSI Pucci VI var. {n}", "TSI", atl)
                                               for n in (1, 2, 3, 4)),
            rec("Conspectus 4.3", "ITS", "Conspectus", ["Pucci 6,2-3", "Pucci 6,4.1", "Pucci 6"])]
    profs = {"atl": prof("atl", atl), "con": prof("con", "Conspectus")}
    x = BrowseIndex(recs, profs)
    links = {k.text: [t.id for t in k.targets] for k in x.links(x.by_id["Conspectus 4.3"])}
    assert links["Pucci 6,2-3"] == ["TSI Pucci VI var. 2", "TSI Pucci VI var. 3"]
    assert links["Pucci 6,4.1"] == ["TSI Pucci VI var. 1", "TSI Pucci VI var. 4"]
    assert links["Pucci 6"][0] == "TSI Pucci VI"


def test_in_book_reference_uses_the_citing_ware(ix: BrowseIndex) -> None:
    (link,) = ix.links(ix.by_id[f"{ARS} Form 50B"])
    assert [t.id for t in link.targets] == [f"{ARS} Form 50A"]
    assert [c.id for c, _ in ix.cited_by(ix.by_id[f"{ARS} Form 50A"])] == [f"{ARS} Form 50B"]


def test_families_and_neighbours(ix: BrowseIndex) -> None:
    key, fam = ix.family(ix.by_id["Keay XXV B"])
    assert key == "Keay XXV" and [r.id for r in fam] == ["Keay XXV", "Keay XXV B"]
    prev, nxt = ix.neighbours(ix.by_id["Keay XXV"])
    assert prev is None and nxt is not None and nxt.id == "Keay XXV B"


def test_search(ix: BrowseIndex) -> None:
    assert ix.search(Query(q="Hayes 50B"))[0].id == f"{ARS} Form 50B"
    assert [r.id for r in ix.search(Query(date_from=0, date_to=300))] == [
        f"{ARS} Form 50A", "Keay XXV B"]
    assert [r.id for r in ix.search(Query(corrected=True))] == ["Keay XXV B"]
    assert [r.id for r in ix.search(Query(source="keay-1984", vessel_class="amphora"))] == [
        "Keay XXV", "Keay XXV B"]


def test_parse_year() -> None:
    assert parse_year("50 BC") == parse_year("-50") == -50
    assert parse_year("AD 120") == parse_year("120") == 120
    assert parse_year("") is None and parse_year("soon") is None


@pytest.fixture
def root(tmp_path, monkeypatch, copy_source):
    for slug in ("hayes-1972", "keay-1984", "dicocer"):
        copy_source(tmp_path, slug)
    monkeypatch.setenv("IACCM_ROOT", str(tmp_path))
    monkeypatch.setenv("IACCM_LOG_TO_FILE", "false")
    config.get_settings.cache_clear()
    CatalogStore().save(RECORDS)
    yield tmp_path
    config.get_settings.cache_clear()


def test_server_pages_and_firewall(root) -> None:
    from iaccm.ingest.profiles import load_profiles

    load_profiles.cache_clear()
    local = BrowserApp(crops_enabled=True)
    remote = BrowserApp(crops_enabled=False)
    for path, params in [("/", {}), ("/search", {"q": ["keay"]}),
                         ("/source", {"s": ["keay-1984"]}), ("/ware", {"w": ["A-AFR"]}),
                         ("/record", {"id": ["Keay XXV B"]})]:
        for app in (local, remote):
            resp = app.handle(path, params)
            assert resp.status == 200, path
            assert b"data:image" not in resp.body and b"base64" not in resp.body
    page = local.handle("/record", {"id": ["Keay XXV B"]}).body.decode()
    assert "not found on this machine" in page  # no PDF in the test root
    assert "Hayes 1972, forme 50 B" in page and "corrected in review" in page
    assert "/crop" not in remote.handle("/record", {"id": ["Keay XXV B"]}).body.decode()
    assert remote.handle("/crop", {"id": ["Keay XXV B"]}).status == 403
    assert local.handle("/crop", {"id": ["Keay XXV B"]}).status == 404  # no PDF here
    assert local.handle("/record", {"id": ["nope"]}).status == 404
    load_profiles.cache_clear()


def test_thumbnails_only_on_loopback(root) -> None:
    from iaccm.ingest.profiles import load_profiles

    load_profiles.cache_clear()
    local, remote = BrowserApp(crops_enabled=True), BrowserApp(crops_enabled=False)
    assert "thumb=1" in local.handle("/ware", {"w": ["A-AFR"]}).body.decode()
    assert "thumb=1" not in remote.handle("/ware", {"w": ["A-AFR"]}).body.decode()
    assert remote.handle("/crop", {"id": ["Keay XXV B"], "thumb": ["1"]}).status == 403
    load_profiles.cache_clear()


def test_timeline_page_and_data(root) -> None:
    import json

    from iaccm.ingest.profiles import load_profiles

    load_profiles.cache_clear()
    local, remote = BrowserApp(crops_enabled=True), BrowserApp(crops_enabled=False)
    page = local.handle("/timeline", {}).body.decode()
    assert "timeline.js" in page and "data-json='/timeline.json'" in page
    assert local.handle("/timeline.js", {}).status == 200
    data = json.loads(local.handle("/timeline.json", {}).body)
    recs = {r["i"]: r for r in data["records"]}
    keay = recs["Keay XXV B"]
    assert keay["u"].startswith("/record") and "th" in keay  # loopback: thumbnails offered
    far = json.loads(remote.handle("/timeline.json", {}).body)["records"]
    assert all("th" not in r for r in far)  # off loopback: no drawings
    assert any("d0" in r or "d1" in r for r in recs.values())
    assert "/timeline#w=A-AFR" in local.handle("/ware", {"w": ["A-AFR"]}).body.decode()
    load_profiles.cache_clear()


def test_niederbieber_misspelling_resolves() -> None:
    assert ref_key("Neiderbieber 77") == ref_key("Niederbieber 77")


def test_dressel_ranges_letters_and_names_link_to_dressel_forms() -> None:
    """'Dressel 2-4' and '2/4' are forms 2, 3 and 4; 'Dressel 1A' is also form 1; an amphora named
    after a Dressel form ('A-ITA Dr1A') links to it by its name."""
    dr, dic = "Dressel 1899 CIL XV", "DICOCER"
    recs = [rec(f"Dressel {n}", "Roman amphora", dr, vessel_class="amphora") for n in (1, 2, 3, 4)]
    recs += [rec("Class 10", "Roman amphora", "P&W", ["Dressel 2/4"], vessel_class="amphora"),
             rec("A-ITA Dr1A", "A-ITA", dic, vessel_class="amphora"),
             rec("CLAIR-A 1", "CLAIR-A", dic, ["Dressel 1A"])]
    profs = {"dr": prof("dr", dr, ["Dressel"]), "dic": prof("dicocer", dic),
             "pw": prof("pw", "P&W")}
    x = BrowseIndex(recs, profs)
    (pw,) = x.links(x.by_id["Class 10"])
    assert [t.id for t in pw.targets] == ["Dressel 2", "Dressel 3", "Dressel 4"]
    (named,) = x.links(x.by_id["A-ITA Dr1A"])
    assert named.text == "Dressel 1A (by its name)"
    assert [t.id for t in named.targets] == ["Dressel 1"]
    assert {c.id for c, _ in x.cited_by(x.by_id["Dressel 1"])} == {"A-ITA Dr1A", "CLAIR-A 1"}


def test_dragendorff_pairs_and_letters_link_to_both_forms() -> None:
    """'Drag. 18/31' is forms 18 and 31 (not 18-31); 'Dragendorff 46B' and 'Drag. 17 A' are also
    forms 46 and 17."""
    dg = "Dragendorff 1895 Terra sigillata"
    recs = [rec(f"Dragendorff {n}", "Terra sigillata", dg) for n in (17, 18, 19, 31, 46)]
    recs += [rec("X 1", "X", "X", ["Drag. 18/31", "Dragendorff 46B", "Drag. 17 A"])]
    x = BrowseIndex(recs, {"dg": prof("dragendorff-1895", dg, ["Dragendorff", "Drag."]),
                           "x": prof("x", "X")})
    pair, lettered, spaced = x.links(x.by_id["X 1"])
    assert [t.id for t in pair.targets] == ["Dragendorff 18", "Dragendorff 31"]
    assert [t.id for t in lettered.targets] == ["Dragendorff 46"]
    assert [t.id for t in spaced.targets] == ["Dragendorff 17"]


def test_marabini_citations_by_form_and_catalogue_number() -> None:
    """Marabini Moevs 1973 is cited by form (Roman or Arabic, lists, ranges) and by catalogue
    number, resolved through evidence/catalogue.yaml; another year is another book."""
    from iaccm.browse.index import marabini_forms
    cat = {86: ["VIII"], 140: ["XXIX"], 407: []}
    assert marabini_forms("Dressel 2-4", cat) is None
    assert marabini_forms("MARABINI XV", cat) == ["Marabini XV"]
    assert marabini_forms("MARABINI MOEVS 1973, forma VII", cat) == ["Marabini VII"]
    assert marabini_forms("Marabini 1973, 36", cat) == ["Marabini XXXVI"]
    assert marabini_forms("Marabini 73, 36", cat) == ["Marabini XXXVI"]
    assert marabini_forms("Marabini 1973, 33 et 34", cat) == ["Marabini XXXIII", "Marabini XXXIV"]
    assert marabini_forms("Marabini V/VI", cat) == ["Marabini V", "Marabini VI"]
    assert marabini_forms("Marabini 1973, formes XXXIX à XLI", cat) == [
        "Marabini XXXIX", "Marabini XL", "Marabini XLI"]
    assert marabini_forms("Marabini 1973, tav. 8, n. 86", cat) == ["Marabini VIII"]
    assert marabini_forms("Marabini 1973, tav. 44, n. 407", cat) == []
    assert marabini_forms("MARABINI 1973, p. 87", cat) == []
    assert marabini_forms("Marabini Moevs 1980, n. 15", cat) == []


def test_marabini_records_file() -> None:
    """The hand-encoded Marabini records: 76 forms, each drawn on the foldout but XLII bis."""
    import yaml
    path = config.get_settings().root / "sources" / "marabini-1973" / "records.yaml"
    recs = yaml.safe_load(path.read_text(encoding="utf-8"))["records"]
    assert len(recs) == 76 and len({r["id"] for r in recs}) == 76
    drawn = [r for r in recs if r.get("figure_label") == "Foldout"]
    assert {r["id"] for r in recs} - {r["id"] for r in drawn} == {"Marabini XLII bis"}
    assert all(400 <= r["page_pdf"] <= 405 and len(r["bbox"]) == 4 for r in drawn)
    by = {r["id"]: r for r in recs}
    assert (by["Marabini I"]["date_start"], by["Marabini I"]["date_end"]) == (-175, -25)
    assert (by["Marabini LXXV"]["date_start"], by["Marabini LXXV"]["date_end"]) == (41, 68)
    assert "date_start" not in by["Marabini II"]


def test_marabini_forms_sort_by_numeral() -> None:
    from iaccm.report import natural_key
    ids = ["Marabini X", "Marabini XLII bis", "Marabini IX", "Marabini XLIII", "Marabini XLII",
           "Marabini I", "Marabini LXXV"]
    assert sorted(ids, key=natural_key) == ["Marabini I", "Marabini IX", "Marabini X",
        "Marabini XLII", "Marabini XLII bis", "Marabini XLIII", "Marabini LXXV"]


def test_a_lone_numeral_letter_is_a_form_not_a_variant() -> None:
    assert family_key("Marabini V") == "Marabini V"
    assert family_key("Marabini X") == "Marabini X"
    assert family_key("Keay XXV B") == "Keay XXV"


def test_every_source_has_a_citation_shown_with_italics() -> None:
    from iaccm.browse.pages import citation_html
    from iaccm.ingest.profiles import PROFILES
    assert all(p.citation for p in PROFILES.values()), [s for s, p in PROFILES.items() if not p.citation]
    assert citation_html("Hayes, J. W. *Late Roman Pottery*. 1972.") == (
        "Hayes, J. W. <em>Late Roman Pottery</em>. 1972.")


def test_hayes_numbers_link_within_the_citing_production_and_year() -> None:
    """'Hayes 34' on a Claire A record is ARS Hayes 34, not the Eastern Sigillata forms Hayes
    numbered separately; an amphora citing it gets the Hayes 1972 form; 'Hayes 1983 type 2' is
    another book; a source whose 'Hayes' is another publication is not linked."""
    atl, con = "Atlante II 1985", "Ettlinger Conspectus 1990"
    recs = [rec(f"{ARS} Form 34", ARS, HAYES), rec("ESA Hayes 34", "ESA", atl),
            rec("ESB Hayes 34", "ESB", atl), rec(f"{ARS} Form 2", ARS, HAYES),
            rec("ESA Hayes 2", "ESA", atl),
            rec("CLAIR-A 34", "CLAIR-A", DICO, ["Hayes 34"]),
            rec("ESA 99", "ESA", atl, ["Hayes 34"]),
            rec("Keay LXII", "A-AFR", KEAY, ["Hayes 34"], vessel_class="amphora"),
            rec("A-ORI Rb197", "A-ORI", DICO, ["Hayes 1983 type 2"], vessel_class="amphora"),
            rec("Conspectus 11.1", "Italian terra sigillata", con, ["Hayes 34"]),
            rec("Amphore italique Lamboglia 2", "Amphore italique", DICO, vessel_class="amphora"),
            rec(f"{ARS} Form 9A", ARS, HAYES, ["Lamboglia 2"])]
    profs = {**PROFILES, "atlante-ii-1985": prof("atlante-ii-1985", atl),
             "ettlinger-1990": prof("ettlinger-1990", con).model_copy(
                 update={"refs_elsewhere": ["Hayes"]})}
    prods = [("African Red Slip Ware", [ARS, "CLAIR-A"]), ("Amphorae", ["A-*", "Amphore *"])]
    x = BrowseIndex(recs, profs, productions=prods)
    ids = lambda rid: [[t.id for t in l.targets] for l in x.links(x.by_id[rid])]  # noqa: E731
    assert ids("CLAIR-A 34") == [[f"{ARS} Form 34"]]
    assert ids("ESA 99") == [["ESA Hayes 34"]]
    assert ids("Keay LXII") == [[f"{ARS} Form 34"]]
    assert ids("A-ORI Rb197") == [[]]
    assert ids("Conspectus 11.1") == [[]]
    assert ids(f"{ARS} Form 9A") == [[]]  # Lamboglia's chiara form 2, not the amphora
