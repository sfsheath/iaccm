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
  links to the Hayes record (evidence/hayes-concordance.yaml);
- the drawing box (``source.bbox``) and its page are the drawing as located in the PDF
  (evidence/drawings.yaml, from drawings.py: the vector frame above the entry's heading and the
  embedded images inside it), not the model's estimate, which cut off about half the drawings;
  an entry printed with no drawing (a series heading) has no box;
- likewise an A-AFR entry whose Class. ref. is Keay 1984 with no type number ("Keay 1984",
  "Keay 1984, var. A à E"): A-AFR is numbered after Keay, so the entry's own number is Keay's
  type and it carries "Keay XXXV" (A-AFR 35a), linking to that type and its variants.

- "guilloche" (DICOCER's "guilloché", left untranslated in the model's English paraphrase) is
  rendered "rouletting" / "rouletted" in the description, so an archaeologist's "rouletting" meets
  it. Only here: in English, "guilloche" is a braided ornament (Hayes and others use it so).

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
DRAWINGS = Path(__file__).resolve().parent / "evidence" / "drawings.yaml"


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
def drawings() -> dict[str, dict]:
    """key → the entry's drawing as located in the PDF (drawings.py): page and bbox. An id printed
    twice keeps its first drawing."""
    if not DRAWINGS.exists():
        return {}
    data = yaml.safe_load(DRAWINGS.read_text(encoding="utf-8")) or {}
    out: dict[str, dict] = {}
    for d in data.get("drawings", []):
        out.setdefault(key(d["id"]), d)
    for rid in data.get("no_drawing", []):
        out.setdefault(key(rid), {"bbox": None})  # printed with no drawing: no box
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


_KEAY_BARE = re.compile(r"^Keay 1984\s*(?:[,.;]\s*var\b.*)?\.?$", re.I)


def _roman(n: int) -> str:
    out = ""
    for value, numeral in ((50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"),
                           (1, "I")):
        while n >= value:
            out, n = out + numeral, n - value
    return out


def keay_ref(e: dict) -> str | None:
    """'Keay XXXV' for an A-AFR entry classed by Keay 1984 without a type number."""
    m = re.match(r"^A-AFR (\d+)", e["id"])
    if e.get("ware") != "A-AFR" or not m or not _KEAY_BARE.match(e.get("class_ref") or ""):
        return None
    return f"Keay {_roman(int(m.group(1)))}"


# Order matters. "guilloched"/"guilloching" first; then guilloche/guilloché modifying a noun
# ("guilloché decoration") → "rouletted"; then as a noun after "with", "and", a comma etc.
# ("decorated with guilloché") → "rouletting"; a leftover accented guilloché is the French
# participle ("may be guilloché") → "rouletted"; a leftover unaccented one is the noun.
_G = r"guilloch[eé]e?s?"
_NOUN = (r"(?:decoration|decor|pattern|zone|circle|rim|molding|moulding|thickening|wall|band"
         r"|section|line|motif)s?")
_GUILLOCHE = [
    (re.compile(r"\bguilloched\b", re.I), "rouletted"),
    (re.compile(r"\bguilloching\b", re.I), "rouletting"),
    (re.compile(r"\bguillochures?\b", re.I), "rouletting"),
    (re.compile(rf"\b{_G}(?= {_NOUN}\b)", re.I), "rouletted"),
    (re.compile(rf"(?P<pre>\b(?:with|featuring|by|of|and|or) |, ){_G}\b", re.I), "rouletting"),
    (re.compile(r"\bguillochée?s?(?!\w)", re.I), "rouletted"),
    (re.compile(r"\bguilloches?\b", re.I), "rouletting"),
]


def rouletting(text: str) -> str:
    """DICOCER's untranslated 'guilloche' → 'rouletting' / 'rouletted' (keeps a leading capital)."""

    def sub(m: re.Match[str], repl: str) -> str:
        pre = m.groupdict().get("pre") or ""
        word = m.group(0)[len(pre):]
        return pre + (repl.capitalize() if word[0].isupper() else repl)

    for pat, repl in _GUILLOCHE:
        text = pat.sub(lambda m, r=repl: sub(m, r), text)
    return text


def _translate(rec: FormRecord) -> dict:
    out: dict = {}
    if rec.description and (d := rouletting(rec.description)) != rec.description:
        out["description"] = d
    if rec.description_by_page:
        by_page = {k: rouletting(v) for k, v in rec.description_by_page.items()}
        if by_page != rec.description_by_page:
            out["description_by_page"] = by_page
    return out


def record(rec: FormRecord) -> FormRecord:
    e = entries().get(key(rec.id))
    if e is None:
        upd = _translate(rec)
        return rec.model_copy(update=upd) if upd else rec
    update: dict = {"id": e["id"], "ware": e["ware"], **_translate(rec)}
    if e.get("class"):  # the printed class word, canonicalized as every record's is
        update["vessel_class"] = normalize_vessel_class(e["class"])
    if e.get("chrono"):
        start, end = sorted(e["chrono"])  # one entry prints its range high-low ("-250/-350")
        update |= {"date_start": start, "date_end": end}
    refs = list(rec.cross_refs)
    for ref in (hayes_ref(e), keay_ref(e)):
        if ref and key(ref) not in {key(x) for x in refs}:
            refs.append(ref)
    if refs != rec.cross_refs:
        update["cross_refs"] = refs
    d = drawings().get(key(rec.id))
    if d and rec.source:  # the drawing as located in the PDF, not the model's estimate
        located = {"bbox": d["bbox"]}
        if d["bbox"]:
            located |= {"page_pdf": d["page_pdf"], "page_printed": d["page"]}
        update["source"] = rec.source.model_copy(update=located)
    return rec.model_copy(update=update)


def group(recs: list[FormRecord]) -> list[FormRecord]:
    known, printed = entries(), wares()
    return [r for r in recs if r.ware not in printed or key(r.id) in known]
