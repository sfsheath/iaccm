"""Retrieval ordering must never violate the breadth invariant (CLAUDE.md rule 2):
ware/cross-ref boosts reorder candidates but never drop one."""

from __future__ import annotations

from iaccm.catalog.models import FormRecord, PartType, SourcePointer
from iaccm.catalog.store import CatalogStore
from iaccm.retrieve.search import Retriever


def _catalog(tmp_path) -> CatalogStore:
    store = CatalogStore(tmp_path / "catalog.jsonl")
    store.save(
        [
            FormRecord(
                id="ARS 8",
                ware="African Red Slip Ware",
                vessel_class="carinated bowl",
                part_types=[PartType.RIM, PartType.WALL],
                cross_refs=["Drag. 29", "Lamboglia 1"],
                source=SourcePointer(short_title="t", page_printed=1),
            ),
            FormRecord(
                id="ARS 9A",
                ware="African Red Slip Ware",
                vessel_class="bowl",
                part_types=[PartType.RIM],
            ),
            FormRecord(
                id="AMPH X",
                ware="Amphore italique",
                vessel_class="amphora",
                part_types=[PartType.RIM, PartType.TOE],
                cross_refs=["Dressel 1A"],
            ),
        ]
    )
    return store


def test_boost_orders_without_dropping(tmp_path) -> None:
    r = Retriever(_catalog(tmp_path))

    wares, xrefs = r.boost_terms("I think Drag-29, African Red Slip Ware")
    assert "African Red Slip Ware" in wares
    assert "Drag. 29" in xrefs
    assert "9" not in xrefs  # bare numeric cross-refs are not substring-matched

    ranked = r.all_candidates(prefer_wares=wares, cross_ref_terms=xrefs)
    # boost lifts the ware+cross_ref match to the top …
    assert ranked[0].form.id == "ARS 8"
    # … but nothing is dropped: every catalog form is still present (rule 2).
    assert {c.form.id for c in ranked} == {"ARS 8", "ARS 9A", "AMPH X"}


def test_part_breadth_holds_after_boost(tmp_path) -> None:
    r = Retriever(_catalog(tmp_path))
    wares, xrefs = r.boost_terms("African Red Slip Ware, Drag 29")
    rims = r.candidates_for_part(
        PartType.RIM, prefer_wares=wares, cross_ref_terms=xrefs
    )
    # Every RIM form across ALL wares (incl. the amphora) survives the boosted ordering.
    assert r.verify_breadth(rims, PartType.RIM)
    assert {c.form.id for c in rims} == {"ARS 8", "ARS 9A", "AMPH X"}


def _tied(tmp_path) -> Retriever:
    """Many forms tied on every boost; catalogue order puts one ware's long run first."""
    forms = [
        FormRecord(id=f"TS {i}", ware="Italian terra sigillata", vessel_class="plate",
                   part_types=[PartType.RIM], description="plate with simple rounded lip")
        for i in range(30)
    ] + [
        FormRecord(id="ARS 67", ware="African Red Slip Ware", vessel_class="bowl",
                   part_types=[PartType.RIM],
                   description="large bowl, flaring rim, convex upper face, thickened lip"),
        FormRecord(id="ARS 61", ware="African Red Slip Ware", vessel_class="dish",
                   part_types=[PartType.RIM], description="flat-based dish, plain rim"),
    ]
    store = CatalogStore(tmp_path / "tied.jsonl")
    store.save(forms)
    return Retriever(store)


def test_ties_break_on_the_archaeologists_words_not_catalogue_order(tmp_path) -> None:
    r = _tied(tmp_path)
    ids = [c.form.id for c in r.candidates_for_part(
        PartType.RIM, query_text="Wide rim, convex profile to thickened rim.")]
    assert ids[0] == "ARS 67"  # shares 'convex'/'thickened' with the description
    assert len(ids) == 32  # ordering only — nothing dropped (rule 2)


def test_ties_interleave_across_wares(tmp_path) -> None:
    r = _tied(tmp_path)
    ids = [c.form.id for c in r.candidates_for_part(PartType.RIM)]
    # No query text: within the single band, wares alternate instead of 30 TS forms first.
    assert {ids[0][:3], ids[1][:3]} == {"TS ", "ARS"}
    assert len(ids) == 32


def test_keay_references_share_one_canonical_form() -> None:
    from iaccm.retrieve.search import _norm

    same = ["Keay XXVB", "Keay XXV.B", "Keay XXV B", "Keay 25B", "Keay 25 B", "Keay 1984 type XXVB"]
    assert {_norm(s) for s in same} == {"keay 25b"}
    assert _norm("Keay LXII.A") == "keay 62a"
    assert _norm("Keay XXVI") == "keay 26"  # longest valid numeral wins; variant I is 'XXV.I'
    assert _norm("Keay XXV.I") == "keay 25i"
    assert _norm("Keay 1984") == "keay 1984"  # the book, not a type
    for prose in ("Keay in his study", "Keay is clear", "Keay types"):
        assert _norm(prose) == prose.lower()  # untouched
    assert _norm("Hayes 59") == "hayes 59"


def test_keay_boost_matches_across_spellings(tmp_path) -> None:
    store = CatalogStore(tmp_path / "k.jsonl")
    store.save([
        FormRecord(id="Peacock Class 34", ware="Roman amphora", vessel_class="amphora",
                   part_types=[PartType.RIM], cross_refs=["Keay XXV.B"]),
    ])
    _, xrefs = Retriever(store).boost_terms("this rim looks like Keay 25B to me")
    assert xrefs == ["Keay XXV.B"]


def test_archetype_boost_is_hit_or_miss(tmp_path) -> None:
    """A form tagged with every archetype must not outrank one tagged precisely with the match."""
    store = CatalogStore(tmp_path / "c.jsonl")
    store.save([
        FormRecord(id="broad", ware="W1", vessel_class="bowl", part_types=[PartType.RIM],
                   archetype_ids=["O-BOWL-HEMI", "O-BOWL-CARIN", "O-PLATE-FLAT"]),
        FormRecord(id="precise", ware="W2", vessel_class="bowl", part_types=[PartType.RIM],
                   archetype_ids=["O-BOWL-CARIN"]),
    ])
    got = Retriever(store, ware_aliases={}).candidates_for_part(
        PartType.RIM, archetype_ids=["O-BOWL-HEMI", "O-BOWL-CARIN"]
    )
    assert {c.form.id: c.score for c in got} == {"broad": 1.0, "precise": 1.0}
