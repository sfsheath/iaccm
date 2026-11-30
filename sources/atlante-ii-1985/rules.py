"""Atlante II (1985) — deterministic clean-up (loaded by iaccm.ingest.source_rules), and the
section table that textlayer.py shares.

The volume is nine typologies by different authors, each with its own numbering. A record's ware
is decided here from its PDF page (the running heads do not tell ESA from ESB), and its id is
built from the printed heading the model reads ("FORMA 42.", "Forma P 14.", "Tipo 1/23."),
in the form each field cites it, keeping the author where that is the usual citation:

    ESA Hayes 42 · ESB Hayes 60 · Çandarlı L19 (series A, L = Loeschcke, H) ·
    Cypriot Sigillata Hayes P14 · Pontic Sigillata Hayes A · TSH Mezquíriz 15/17 ·
    TSNI Goud. 7 / TSNI Drag. 17A (plain: the first typology named in the heading) ·
    TSNI Mazzeo Saracino 1D (decorated) · Thin-walled Ricci 1/23 · TSI Pucci X ·
    ESA Hayes rare h / tarda a (lettered rare and late forms) · TSH Mezquíriz 37 tarda A ·
    TSI Pucci III var. 2 (Pucci's varieties). A type or variety with no date takes its form's.

``record`` also sets the printed page: the scan lacks three pages, so printed = PDF − 12, 11, 10
or 9 by range (checked against the page numbers OCR'd from the footers).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from iaccm.catalog.models import FormRecord


@dataclass(frozen=True)
class Section:
    ware: str
    prefix: str  # id prefix: ware + author, as the field cites it
    first: int  # PDF pages of the whole section (intro included)
    last: int
    plate_head: str  # words of the caption pages' running head that identify the section


SECTIONS = [
    Section("ESA", "ESA Hayes", 21, 60, "ORIENTALE A"),
    Section("ESB", "ESB Hayes", 61, 82, "ORIENTALE B"),
    Section("Çandarlı", "Çandarlı", 83, 90, "ANDARLI"),
    Section("Cypriot Sigillata", "Cypriot Sigillata Hayes", 91, 103, "CIPRIOTA"),
    Section("Pontic Sigillata", "Pontic Sigillata Hayes", 104, 108, "PONTICA"),
    Section("TSH", "TSH Mezquíriz", 109, 186, "ISPANICA"),
    Section("TSNI", "TSNI Mazzeo Saracino", 187, 242, "NORD-ITALICA"),
    Section("Thin-walled", "Thin-walled Ricci", 243, 370, "PARETI SOTTILI"),
    Section("TSI", "TSI Pucci", 371, 415, "SIGILLATA ITALICA"),
]
BY_WARE = {s.ware: s for s in SECTIONS}
FIRST_PLATE = 416  # "TAVOLE"; plates are caption page + drawing page pairs from PDF 417


def printed_page(pdf: int) -> int:
    """Printed page of a text page; plates keep the PDF page (they carry plate numbers)."""
    if pdf >= FIRST_PLATE:
        return pdf
    for last, offset in ((117, 12), (194, 11), (368, 10)):
        if pdf <= last:
            return pdf - offset
    return pdf - 9


def section_of(pdf: int, plate: bool = False, lines: list[str] | None = None) -> str | None:
    if plate:  # the caption page's running head names the ware
        head = " ".join(lines or [])[:200].upper()
        for s in SECTIONS:
            if s.plate_head in head:
                return s.ware
        return None
    return next((s.ware for s in SECTIONS if s.first <= pdf <= s.last), None)


# OCR / model misreadings of this typeface's old-style numerals; S, s, g, z, a are guesses
_SURE = str.maketrans({"I": "1", "l": "1", "|": "1", "i": "1", "O": "0", "o": "0"})
_GUESS = str.maketrans({"S": "5", "s": "5", "g": "9", "z": "2", "Z": "2", "a": "2"})
_ROMAN = re.compile(r"M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})")


def _num(tok: str) -> tuple[str, bool]:
    """'4o' → '40'; 'IO' → '10'; 'So' → '50' (unsure). Returns (digits, sure)."""
    t = tok.translate(_SURE)
    sure = t == t.translate(_GUESS)
    return t.translate(_GUESS), sure


def form_id(ware: str, raw: str) -> tuple[str, bool]:
    """The id for a printed heading in a section: (id, sure). Unparseable → the raw text."""
    sec = BY_WARE[ware]
    s = raw.strip()
    for p in (sec.prefix, ware):  # a model may already give the prefix
        if s.lower().startswith(p.lower() + " "):
            s = s[len(p) + 1:]
    s = re.sub(r"(?i)^\s*(forma|form|tipo|type)\s+", "", s).strip(" .,:;)")
    if ware == "TSNI":
        return _tsni(s)
    if ware == "Thin-walled" and (m := re.fullmatch(r"([12])1(\d{3})", s)):
        # "21391": the slash read as "1" (plate PDF 698)
        return f"{sec.prefix} {m.group(1)}/{int(m.group(2))}", True
    ricci = r"([0-9IlOoSs]{1,2})\s*/\s*([0-9IlOoSsgz]{1,4})"
    if ware == "Thin-walled" and (m := re.match(ricci, s)):
        a, ok1 = _num(m.group(1))  # "1/100 = MAYET XVIII": the Ricci number only
        b, ok2 = _num(m.group(2))
        ok = ok1 and ok2 and a.isdigit() and b.isdigit()
        return f"{sec.prefix} {int(a) if a.isdigit() else a}/{int(b) if b.isdigit() else b}", ok
    if ware == "TSI" and (m := re.match(r"(?i)([IVXLKT]+)\.?\s*VARIE\S*\s*(\S+)", s)):
        n, ok = _num(m.group(2))
        r = m.group(1).upper().replace("K", "X").replace("T", "I")
        return f"{sec.prefix} {r} var. {n}", ok and bool(_ROMAN.fullmatch(r))
    if ware == "TSI" and (m := re.fullmatch(r"(\S+) var\. (\d+)", s)):  # already canonical
        return f"{sec.prefix} {m.group(1)} var. {m.group(2)}", True
    if ware == "Pontic Sigillata":
        m = re.match(r"([IVXLT]{1,6}|[A-ZÈ])\s*[.:]", s + ".")
        if not m:
            return f"{sec.prefix} {s}", False
        t = m.group(1).replace("T", "I").replace("È", "B")
        return f"{sec.prefix} {t}", True
    s = s.replace(" ", "") if ware != "TSI" else s.strip()
    sure = True
    if ware == "TSH" and (m := re.fullmatch(r"(?i)(\d+)tarda([AB])?", s)):
        letter = f" {m.group(2).upper()}" if m.group(2) else ""
        return f"{sec.prefix} {m.group(1)} tarda{letter}", True
    if ware == "ESA" and (m := re.fullmatch(r"(?i)(rar[ae]|tarda)?([a-z])", s)):
        # lettered items: "forme rare e dubbie" (rare a …), late forms (tarda a …)
        kind = "tarda" if (m.group(1) or "").lower() == "tarda" else "rare"
        return f"{sec.prefix} {kind} {m.group(2).lower()}", True
    if ware == "TSH" and (m := re.fullmatch(r"(?i)(\d+)decorata", s)):
        return f"{sec.prefix} {m.group(1)} decorata", True
    if ware == "TSH" and (m := re.fullmatch(r"(\d+)T\.?([ab])?", s)):  # "37T", "37T.a"
        letter = f" {m.group(2).upper()}" if m.group(2) else ""
        return f"{sec.prefix} {m.group(1)} tarda{letter}", True
    if ware in ("ESA", "ESB", "TSH"):
        parts = []
        for part in s.split("/"):
            m = re.fullmatch(r"(.+?)([A-H])?", part)
            n, ok = _num(m.group(1) if m else part)
            letter = m.group(2) or "" if m else ""
            if not n.isdigit():
                return f"{sec.prefix} {s}", False
            parts.append(str(int(n)) + letter)
            sure &= ok
        return f"{sec.prefix} {'/'.join(parts)}", sure
    if ware == "Çandarlı":
        m = re.fullmatch(r"([ALHi])(.+)", s)
        if not m:
            return f"{sec.prefix} {s}", False
        n, ok = _num(m.group(2))
        series = {"i": "L"}.get(m.group(1), m.group(1))
        return f"{sec.prefix} {series}{int(n) if n.isdigit() else n}", ok and m.group(1) != "i"
    if ware == "Cypriot Sigillata":
        m = re.fullmatch(r"[PX](.+)", s)  # OCR reads the P as X
        n, ok = _num(m.group(1)) if m else (s, False)
        return f"{sec.prefix} P{int(n) if n.isdigit() else n}", ok and n.isdigit()
    if ware == "Thin-walled":
        m = re.fullmatch(r"(.+?)/(.+)", s)
        if not m:
            return f"{sec.prefix} {s}", False
        a, ok1 = _num(m.group(1))
        b, ok2 = _num(m.group(2))
        return f"{sec.prefix} {a}/{b}", ok1 and ok2 and a.isdigit() and b.isdigit()
    if ware == "TSI":
        r = s.upper().replace("K", "X").replace("T", "I").replace("1", "I").strip(" .,")
        return f"{sec.prefix} {r}", bool(_ROMAN.fullmatch(r)) and r != ""
    return f"{sec.prefix} {s}", True  # Pontic: a type letter


# North Italian plain forms are headed by other typologies' names ("9. Forma GOUDINEAU 7 -
# HALTERN …"): the first name is the id, as the field cites these forms. Decorated: "Forma 1 D".
_TYPOLOGY = {"DRAGENDORFF": "Drag.", "DRAG": "Drag.", "RITTERLING": "Ritt.", "RITT": "Ritt.",
             "GOUDINEAU": "Goud.", "GOUD": "Goud.", "HALTERN": "Haltern", "OHLENROTH": "Ohlenroth",
             "CURLE": "Curle", "LUDOWICI": "Ludowici", "LAMBOGLIA": "Lamb."}


_NAMES = sorted(_TYPOLOGY, key=len, reverse=True) + ["SCHINDLER-SCHEFFENEGGER"]


def _mangled(name: str) -> str:
    """How an earlier version of ``form_id`` garbled a name in any case (O → 0, I → 1, a → 2,
    g → 9 …): records from the first Atlante text run carry these ids, so they are read back."""
    return name.translate(_SURE).translate(_GUESS).upper()


def _tsni(s: str) -> tuple[str, bool]:
    prefix = BY_WARE["TSNI"].prefix
    s = re.sub(r"^\d{1,2}\s*\.\s*", "", s.strip())  # the entry number
    s = re.sub(r"(?i)^(forma|f0rma|form)\s*", "", s)
    if m := re.fullmatch(r"(\S{1,3})\s*D+\b.*", s):  # decorated: "1 D", "10 DD — MAGDALENSBERG 5"
        n, ok = _num(m.group(1))
        return f"{prefix} {int(n) if n.isdigit() else n}D", ok and n.isdigit()
    up = s.upper()
    for name in _NAMES:
        spellings = {name, _mangled(name), _mangled(name.lower()), _mangled(name.title())}
        for spelling in sorted(spellings, key=len, reverse=True):
            if up.startswith(spelling):
                rest = s[len(spelling):].lstrip(" .")
                if name == "SCHINDLER-SCHEFFENEGGER":  # "… 1977, tav. 12b": cite by plate
                    t = re.search(r"t\S*v\.?\s*(\S+)", rest)
                    tav = t.group(1).translate(_SURE) if t else rest
                    return f"TSNI Schindler-Scheffenegger tav. {tav}", t is not None
                num = re.match(r"[\dA-Za-z/]+?(?=$|[-—–,]|\s)", rest.replace(" ", ""))
                n = num.group(0) if num else ""
                n = re.sub(r"(?<=\d)([a-z])$", lambda m: m.group(1).upper(), n)  # 17a → 17A
                label = _TYPOLOGY.get(name, name.title())
                return f"TSNI {label} {n}".strip(), bool(re.fullmatch(r"\d+[A-Z]?(/\d+)?", n))
    return f"TSNI {s}", False


# what a model reads off a section heading or a column of unclassified fragments: not a form
_NOT_A_FORM = re.compile(
    r"(?i)forme\s*(rare|chiuse|aperte|varie)|frammenti|non\s*classific|matrice|pianta|forno"
    r"|pontica|connessa|diversi|decorazione|scarto|^TSH Mezquíriz [ABC]\d$|^TSI Pucci N\."
    r"|^Thin-walled Ricci \d{1,2}$")


def group(recs: list[FormRecord]) -> list[FormRecord]:
    """Drop section headings read as forms, and North Italian records with a bare number (plain
    forms are named after a typology, decorated ones end in D): misreads, not entries."""
    keep = [r for r in recs
            if not _NOT_A_FORM.search(r.id) and not re.fullmatch(r"TSNI (\d+[a-z]?|\S+\.?)", r.id)]
    by_id = {r.id: r for r in keep}
    out = []
    for r in keep:
        parent = by_id.get(_parent(r.id))
        if r.date_start is None and parent is not None and parent is not r and parent.date_start:
            r = r.model_copy(update={"date_start": parent.date_start,
                                     "date_end": parent.date_end})
        out.append(r)
    return out


def _parent(rec_id: str) -> str:
    """The form a type or variety belongs to: 'ESA Hayes 13A' → 'ESA Hayes 13';
    'TSI Pucci III var. 2' → 'TSI Pucci III'; 'TSH Mezquíriz 37 tarda A' → '… 37 tarda'."""
    for pat in (r"^(.+ var)\. \d+$", r"^(.+\d)[A-H]$", r"^(.+ tarda) [AB]$"):
        if m := re.match(pat, rec_id):
            return m.group(1).removesuffix(" var")
    return rec_id


def record(rec: FormRecord) -> FormRecord:
    src = rec.source
    if src is None or src.page_pdf is None:
        return rec
    update: dict = {}
    if src.page_pdf < FIRST_PLATE:
        update["source"] = src.model_copy(update={"page_printed": printed_page(src.page_pdf)})
        ware = section_of(src.page_pdf)
    else:
        ware = rec.ware if rec.ware in BY_WARE else next(
            (x.ware for x in SECTIONS if x.plate_head in rec.ware.upper()), None)
    if ware:
        new_id, _ = form_id(ware, rec.id)
        update |= {"id": new_id, "ware": ware}
    return rec.model_copy(update=update) if update else rec
