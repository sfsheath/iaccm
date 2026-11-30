"""Reviewed corrections (sources/<slug>/corrections.yaml) and the catalogue report. Offline."""

from __future__ import annotations

import pytest
import yaml

from iaccm import config
from iaccm.catalog.corrections import Correction, apply_corrections
from iaccm.catalog.models import FormRecord, SourcePointer
from iaccm.catalog.store import CatalogStore

TITLE = "Keay 1984 Late Roman Amphorae"


def rec(i: str, ware: str = "A-AFR", origin: str | None = None, **kw) -> FormRecord:
    return FormRecord(
        id=i, ware=ware, vessel_class="amphora", origin=origin,
        source=SourcePointer(short_title=TITLE, page_printed=87, page_pdf=59), **kw,
    )


@pytest.fixture
def root(tmp_path, monkeypatch, copy_source):
    copy_source(tmp_path, "keay-1984")
    monkeypatch.setenv("IACCM_ROOT", str(tmp_path))
    monkeypatch.setenv("IACCM_LOG_TO_FILE", "false")
    config.get_settings.cache_clear()
    yield tmp_path
    config.get_settings.cache_clear()


def write(root, entries, **extra) -> None:
    d = root / "sources" / "keay-1984"
    d.mkdir(parents=True, exist_ok=True)
    (d / "corrections.yaml").write_text(
        yaml.safe_dump({"book": "keay-1984", "corrections": entries, **extra}, allow_unicode=True)
    )


def test_type_matches_variants_but_not_bis() -> None:
    c = Correction(type="Keay XXV", set={"ware": "A-AFR"})
    assert c.matches("Keay XXV") and c.matches("Keay XXV G") and c.matches("Keay XXV Z.2")
    assert not c.matches("Keay XXVI") and not c.matches("Keay XXV bis")
    assert Correction(type="Keay XXIII bis", set={"ware": "x"}).matches("Keay XXIII bis A")


def test_bad_corrections_are_rejected() -> None:
    with pytest.raises(ValueError):
        Correction(set={"ware": "x"})  # no target
    with pytest.raises(ValueError):
        Correction(id="a", set={"nonsense": 1})
    with pytest.raises(ValueError):
        Correction(id="a")  # changes nothing


def test_set_fill_drop_and_notes(root) -> None:
    write(root, [
        {"type": "Keay XXV", "set": {"ware": "A-AFR"}, "fill": {"date_start": 275, "date_end": 450},
         "source": "summary table p.394", "note": "type ware"},
        {"id": "Keay XXV G", "set": {"origin": "Africa"}, "source": "p.394", "note": "plate"},
        {"id": "Keay Dressel 7-11", "drop": True, "note": "comparison drawing", "source": "p.80"},
    ])
    recs = [
        rec("Keay XXV G", ware="A-BET", origin="Baetica"),
        rec("Keay XXV A", date_start=300, date_end=400),
        rec("Keay Dressel 7-11"),
        rec("Keay XXVI"),
    ]
    out = {r.id: r for r in apply_corrections("keay-1984", recs)}
    assert set(out) == {"Keay XXV G", "Keay XXV A", "Keay XXVI"}
    g = out["Keay XXV G"]
    assert (g.ware, g.origin, g.date_start, g.date_end) == ("A-AFR", "Africa", 275, 450)
    assert any(n.startswith("ware: 'A-BET' → 'A-AFR'") and "summary table p.394" in n
               for n in g.corrections)
    assert (out["Keay XXV A"].date_start, out["Keay XXV A"].date_end) == (300, 400)  # fill only
    assert out["Keay XXV A"].corrections == []  # ware already right, dates present: no note
    assert out["Keay XXVI"].corrections == []
    again = apply_corrections("keay-1984", list(out.values()))
    assert [r.corrections for r in again] == [r.corrections for r in out.values()]  # idempotent


def test_source_fields_and_store_roundtrip(root) -> None:
    write(root, [{"id": "Keay I A", "set": {"source.figure_label": "FIG. 26"}, "note": "n"}])
    (r,) = apply_corrections("keay-1984", [rec("Keay I A")])
    assert r.source is not None and r.source.figure_label == "FIG. 26"
    CatalogStore().save([r, rec("Keay II")])
    lines = (root / "bundle" / "catalog.jsonl").read_text().splitlines()
    assert '"corrections"' in lines[0] and '"corrections"' not in lines[1]  # no churn when empty


def test_apply_rules_and_report(root) -> None:
    from typer.testing import CliRunner

    from iaccm.cli import app

    write(root, [{"id": "Keay XC", "set": {"ware": "A-AFR", "origin": "Africa"},
                  "source": "summary table p.398", "note": "row misread"}],
          open=["LXXXVII not extracted"], method="Checked against the summary table.")
    CatalogStore().save([rec("Keay XC", ware="A-TAR", origin="Tarraconensis"), rec("Keay IX")])
    runner = CliRunner()
    res = runner.invoke(app, ["apply-rules", "keay-1984"])
    assert res.exit_code == 0, res.output
    xc = {r.id: r for r in CatalogStore()}["Keay XC"]
    assert (xc.ware, xc.origin) == ("A-AFR", "Africa") and xc.corrections
    res = runner.invoke(app, ["report", "keay-1984"])
    assert res.exit_code == 0, res.output
    text = (root / "sources" / "keay-1984" / "catalogue.md").read_text()
    assert text.index("### Keay IX") < text.index("### Keay XC ✎")  # Roman order, marked
    assert "LXXXVII not extracted" in text and "row misread" in text


def test_natural_order() -> None:
    from iaccm.report import natural_key

    ids = ["Keay XXV", "Keay IX", "Keay XXV D", "Keay XXV C", "Keay L", "Keay XL",
           "Hayes Form 10", "Hayes Form 9A"]
    assert sorted(ids, key=natural_key) == [
        "Hayes Form 9A", "Hayes Form 10", "Keay IX", "Keay XXV", "Keay XXV C", "Keay XXV D",
        "Keay XL", "Keay L",
    ]
