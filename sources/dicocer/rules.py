"""DICOCER — deterministic clean-up (loaded by iaccm.ingest.source_rules).

DICOCER prints every entry in one fixed form with a usable text layer, so its facts are read
exactly by ``textlayer.py`` into ``evidence/entries.yaml`` (id, class word, Chrono., Class. ref.).
The model's reading is corrected from that file.

``record`` — for a printed entry:
- id and ware take the printed spelling ("AF-CUI 23 A" → "AF-CUI 23A", "Dn 9.11" → "Dn9.11",
  "FUMIGÉE FUMIGEE B12" → "FUMIGEE B12");
- vessel_class is the printed class word, canonicalized (the model misspells Greek shape names);
- the date range is the printed Chrono. (open models drop or flip the sign: "325/400" → -325);
  an id printed twice with two dates (CL-MAS 712, GREC-OR Am4) keeps the model's date;
- an entry whose Class. ref. cites Hayes 1972 carries that form in cross_refs ("Hayes 3A"), so it
  links to the Hayes record (evidence/hayes-concordance.yaml).

``group`` — a record whose id is not a printed entry of its ware is dropped: what the model read
off an introduction chart or table ("CLAIR-D Hayes 58", "A-MAS forme 1", "A-BET Dressel 20"), not
a dictionary entry. Wares with no entries in the file are left alone.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import yaml

from iaccm.catalog.models import FormRecord
from iaccm.catalog.vessel_class import normalize_vessel_class

EVIDENCE = Path(__file__).resolve().parent / "evidence" / "entries.yaml"


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().upper()


def key(form_id: str) -> str:
    """Spelling-insensitive key: the ware code matched loosely (spaces or hyphens anywhere in it,
    accents ignored: 'FUMIGÉE', 'ETRUCOR', 'CEL T'), then the form part without spaces ('AF-CUI
    23 A' = 'AF-CUI 23A'). Dots and hyphens inside the form part are kept: PAR-FIN 2.1 and
    PAR-FIN 21 are different entries."""
    folded = _fold(form_id).strip()
    for code, pat in _ware_patterns():
        if m := pat.match(folded):
            rest = folded[m.end():].strip()
            if m2 := pat.match(rest):  # the code given twice: "FUMIGÉE FUMIGEE B12"
                rest = rest[m2.end():]
            return code + " " + re.sub(r"\s+", "", rest)
    return re.sub(r"\s+", "", folded)


@lru_cache
def entries() -> dict[str, dict]:
    if not EVIDENCE.exists():
        return {}
    data = yaml.safe_load(EVIDENCE.read_text(encoding="utf-8")) or {}
    out: dict[str, dict] = {}
    for e in data.get("entries", []):
        k = key(e["id"])
        if k in out and out[k].get("chrono") != e.get("chrono"):
            out[k] = {**out[k], "chrono": None}  # printed twice, two dates: don't choose
        else:
            out.setdefault(k, e)
    return out


@lru_cache
def _codes() -> tuple[str, ...]:
    if not EVIDENCE.exists():
        return ()
    data = yaml.safe_load(EVIDENCE.read_text(encoding="utf-8")) or {}
    return tuple(sorted({e["ware"] for e in data.get("entries", [])}, key=len, reverse=True))


@lru_cache
def _ware_patterns() -> list[tuple[str, re.Pattern[str]]]:
    out = []
    for code in _codes():
        letters = [c for c in _fold(code) if c.isalnum()]
        sep = r"[\s\-]*"
        out.append((code, re.compile(sep.join(map(re.escape, letters)) + r"(?=[\s\-])")))
    return out


@lru_cache
def wares() -> frozenset[str]:
    return frozenset(e["ware"] for e in entries().values())


def hayes_ref(e: dict) -> str | None:
    """'Hayes 50B' for an entry citing Hayes 1972 ('=id': the entry's own number is Hayes's)."""
    h = e.get("hayes")
    form = e["id"].split(" ", 1)[1] if h == "=id" else h
    if not form or not re.match(r"^\d", form):
        return None
    return "Hayes " + re.sub(r"[a-z]", lambda m: m.group(0).upper(), form)


def record(rec: FormRecord) -> FormRecord:
    e = entries().get(key(rec.id))
    if e is None:
        return rec
    update: dict = {"id": e["id"], "ware": e["ware"]}
    if e.get("class"):  # the printed class word, canonicalized as every record's is
        update["vessel_class"] = normalize_vessel_class(e["class"])
    if e.get("chrono"):
        start, end = sorted(e["chrono"])  # one entry prints its range high-low ("-250/-350")
        update |= {"date_start": start, "date_end": end}
    ref = hayes_ref(e)
    if ref and key(ref) not in {key(x) for x in rec.cross_refs}:
        update["cross_refs"] = [*rec.cross_refs, ref]
    return rec.model_copy(update=update)


def group(recs: list[FormRecord]) -> list[FormRecord]:
    known, printed = entries(), wares()
    return [r for r in recs if r.ware not in printed or key(r.id) in known]
