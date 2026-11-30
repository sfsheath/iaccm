"""Atlante II (1985) — deterministic clean-up (loaded by iaccm.ingest.source_rules), and the
section table that textlayer.py shares.

The volume is nine typologies by different authors, each with its own numbering. A record's ware
is decided here from its PDF page (the running heads do not tell ESA from ESB), and its id is
built from the printed heading the model reads ("FORMA 42.", "Forma P 14.", "Tipo 1/23."),
in the form each field cites it, keeping the author where that is the usual citation:

    ESA Hayes 42 · ESB Hayes 60 · Çandarlı L19 (series A, L = Loeschcke, H) ·
    Cypriot Sigillata Hayes P14 · Pontic Sigillata Hayes A · TSH Mezquíriz 15/17 ·
    TSNI Mazzeo Saracino 6 (plain) / 1D (decorated) · Thin-walled Ricci 1/23 · TSI Pucci X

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
    s = re.sub(r"(?i)^\s*(forma|form|tipo|type)\s+", "", raw.strip()).strip(" .,:;)")
    for p in (sec.prefix, ware):  # a model may already give the prefix
        if s.lower().startswith(p.lower() + " "):
            s = s[len(p) + 1:]
    s = s.replace(" ", "") if ware != "TSI" else s.strip()
    sure = True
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
    if ware == "TSNI":
        m = re.fullmatch(r"(.+?)(D)?", s)
        n, ok = _num(m.group(1) if m else s)
        d = (m.group(2) or "") if m else ""
        return f"{sec.prefix} {int(n) if n.isdigit() else n}{d}", ok and n.isdigit()
    if ware == "TSI":
        r = s.upper().replace("K", "X").replace("T", "I").replace("1", "I").strip(" .,")
        return f"{sec.prefix} {r}", bool(_ROMAN.fullmatch(r)) and r != ""
    return f"{sec.prefix} {s}", True  # Pontic: a type letter


def record(rec: FormRecord) -> FormRecord:
    src = rec.source
    if src is None or src.page_pdf is None:
        return rec
    update: dict = {}
    if src.page_pdf < FIRST_PLATE:
        update["source"] = src.model_copy(update={"page_printed": printed_page(src.page_pdf)})
        ware = section_of(src.page_pdf)
    else:
        ware = rec.ware if rec.ware in BY_WARE else None
    if ware:
        new_id, _ = form_id(ware, rec.id)
        update |= {"id": new_id, "ware": ware}
    return rec.model_copy(update=update) if update else rec
