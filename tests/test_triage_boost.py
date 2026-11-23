"""Triage steers retrieval: the family the model READS (e.g. 'African Red Slip') lifts that ware
even when the archaeologist never typed it — which is how Hayes becomes the default for ARS (Hayes
records are ware 'African Red Slip Ware'; DICOCER ARS is ware 'CLAIR-C', which won't match). And a
degenerate/empty triage short-circuits instead of ranking the whole catalogue blind."""

from __future__ import annotations

from iaccm.agent import identify
from iaccm.agent.identify import Identifier, RankResult, TriageResult
from iaccm.catalog.models import FormRecord, PartType
from iaccm.catalog.store import CatalogStore
from iaccm.retrieve.search import Retriever


def _f(id_: str, ware: str) -> FormRecord:
    return FormRecord(id=id_, ware=ware, vessel_class="bowl", part_types=[PartType.WALL])


def test_boost_matches_family_without_ware_suffix(tmp_path) -> None:
    store = CatalogStore(tmp_path / "c.jsonl")
    store.save([_f("Form 8", "African Red Slip Ware"), _f("X", "CLAIR-C")])
    wares, _ = Retriever(store).boost_terms("a fineware, African Red Slip, found on Sardinia")
    assert "African Red Slip Ware" in wares   # matched despite the missing 'Ware' suffix
    assert "CLAIR-C" not in wares


def test_empty_triage_short_circuits(tmp_path) -> None:
    store = CatalogStore(tmp_path / "c.jsonl")
    store.save([_f("X", "ARS")])

    class Stub:
        model_name = "weak"

        def parse(self, p, s, **k):
            return TriageResult() if s is TriageResult else RankResult()

        def generate(self, *a, **k):
            return ""

    res = Identifier(catalog=store, client=Stub()).step("a sherd")
    assert res.candidates == []                 # did NOT rank the catalogue blind
    assert "empty triage" in res.question


def test_triage_family_lifts_hayes_over_dicocer(tmp_path, monkeypatch) -> None:
    store = CatalogStore(tmp_path / "c.jsonl")
    store.save([
        _f("CLAIR-C 1", "CLAIR-C"),
        _f("African Red Slip Ware Form 8", "African Red Slip Ware"),
    ])
    monkeypatch.setattr(identify, "render_candidate_crops", lambda f, n, dpi=200: [])
    captured: dict = {}

    class Stub:
        model_name = "m"

        def parse(self, prompt, schema, **k):
            if schema is TriageResult:  # reads the family but the user never typed the ware
                return TriageResult(observed_parts=["wall"], ware_family="African Red Slip")
            captured["prompt"] = prompt
            return RankResult()

        def generate(self, *a, **k):
            return ""

    Identifier(catalog=store, client=Stub()).step("a red bowl wall")
    block = captured["prompt"]
    # The boosted Hayes ARS form is ranked above CLAIR-C in the candidate block sent to RANK.
    assert block.index("African Red Slip Ware Form 8") < block.index("CLAIR-C 1")
