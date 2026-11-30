"""Atlante II's entry headings, dates and plate captions, read from the OCR text layer.

The scan had no text; it was OCR'd (tesseract, Italian, 2026-11-30) into an invisible text layer.
The OCR is good but this typeface's old-style numerals are sometimes misread ("80-120" →
"So-Iz0", "40C" → "4oC", "11" → "II"), so what is read here is evidence for the review — a check
list of the headings and dates the book prints — not values copied into records.

    evidence/entries.yaml   per form heading: id, ware, PDF and printed page, the heading as OCR'd,
                            the Datazione line as OCR'd (+ years when they read cleanly)
    evidence/plates.yaml    per drawing in a plate caption: plate, item, form id, prototype or not,
                            the text page cited

Facts and short labels only; the OCR text itself stays in the (git-ignored) PDF.

    uv run python sources/atlante-ii-1985/textlayer.py
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

import fitz  # PyMuPDF
import yaml

HERE = Path(__file__).resolve().parent
PDF = HERE / "Atlante_II_1985_Ceramica_fine_romana.pdf"
sys.path.insert(0, str(HERE))
from rules import SECTIONS, form_id, printed_page, section_of  # noqa: E402

PLATES = range(417, 736)  # caption pages are odd PDF pages from 417 (Tav. I), drawings follow


def page_lines(page: fitz.Page) -> list[str]:
    """Lines of an OCR'd page in reading order: the gutter between two columns is the x near the
    centre that the fewest words cross; each column's words are grouped by baseline."""
    width = page.rect.width
    words = [w for w in page.get_text("words") if w[4].strip()]
    if not words:
        return []
    xs = [width * (0.35 + 0.005 * i) for i in range(61)]
    cross = [sum(1 for w in words if w[0] < x < w[2]) for x in xs]
    fewest = min(cross)
    cand = [x for x, c in zip(xs, cross, strict=True) if c == fewest]
    gutter = cand[len(cand) // 2]
    two_col = fewest <= 2 and sum(1 for w in words if w[0] > gutter) > 20
    out: list[str] = []
    for col in (0, 1) if two_col else (None,):
        cw = words if col is None else [w for w in words if (w[0] >= gutter) == bool(col)]
        cw.sort(key=lambda w: (w[3], w[0]))
        line: list = []
        base = 0.0
        for w in cw:
            if line and w[3] - base > 4:
                out.append(" ".join(x[4] for x in sorted(line, key=lambda x: x[0])))
                line = []
            if not line:
                base = w[3]
            line.append(w)
        if line:
            out.append(" ".join(x[4] for x in sorted(line, key=lambda x: x[0])))
    return out


# a form heading, per section (the OCR'd line, whole)
# a form heading, per section (the OCR'd line, whole). Headings are small caps, OCR'd as "FORMA",
# "ForMA", "FoRMA"…: a capital after the F tells them from "Forma 22" cross-references in the text.
_F = r"F(?=[a-zA-Z]{4}\b)(?![a-z]{4}\b)[oO][rR][mM][aA]"
HEADS = {
    "ESA": _F + r"\s+(\S{1,4}?)[.,]?",
    "ESB": _F + r"\s+(\S{1,4}?)[.,]?",
    "Çandarlı": r"(?:FORMA|Forma)\s+([ALH]\s*\S{1,3}?)[.,]?",
    "Cypriot Sigillata": r"(?:" + _F + r"|Forma)\s+([PX]\s*\S{1,3}?)[.,)]*",
    "Pontic Sigillata": r"Tipo\s+(\S):.*",
    "TSH": _F + r"\s+(\S{1,6}?)[.,]?",
    "TSNI": r"(?:\d{1,2}\.\s*)?(?:FORMA|Forma)\s+(\S{1,3}\s*D)D?\b.*|(\d{1,2})\.\s*Forma\s+.+",
    "Thin-walled": r"Tipo\s+(\S{1,3}\s*/\s*\S{1,4}?)[.,]?(?:\s*=.*)?",
    "TSI": r"Forma\s+([IVXLKT]{1,7})[.,]?(?:\s*[,.(].{0,30})?",
}
DATE = re.compile(r"^Datazione\s*[:.,;]?\s*(.+)$")
YEARS = re.compile(r"(-?\d{1,3})\s*[-–]\s*(\d{1,3})")


def entries(doc: fitz.Document) -> list[dict]:
    out: list[dict] = []
    for sec in SECTIONS:
        head = re.compile(r"^" + HEADS[sec.ware] + r"$")
        cur: dict | None = None
        for pdf in range(sec.first, sec.last + 1):
            for ln in page_lines(doc[pdf - 1]):
                if m := head.match(ln):
                    raw = next(g for g in m.groups() if g)
                    fid, sure = form_id(sec.ware, raw)
                    cur = {"id": fid, "ware": sec.ware, "pdf": pdf, "page": printed_page(pdf),
                           "heading": ln[:60]}
                    if not sure:
                        cur["ocr_uncertain"] = True
                    out.append(cur)
                elif cur is not None and (d := DATE.match(ln)) and "date" not in cur:
                    cur["date"] = d.group(1)[:80]
                    if y := YEARS.search(d.group(1)):
                        sign = -1 if re.search(r"a\.\s*C", d.group(1)) else 1
                        cur["years"] = sorted([sign * int(y.group(1)), sign * int(y.group(2))])
    return out


CAPTION = re.compile(
    r"^(\d{1,2}|[IVXl]{1,4}|[sS])\.\s+(?:(?:Forma|Tipo)\s+(.+?)|(.+?))\.\s+(Prototipo\.)?.*?"
    r"(?:Pag\.\s*(\d{1,3}))?\.?$"
)
def _roman(n: int) -> str:
    out = ""
    for v, r in ((100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"),
                 (4, "IV"), (1, "I")):
        while n >= v:
            out, n = out + r, n - v
    return out


def plates(doc: fitz.Document) -> list[dict]:
    out: list[dict] = []
    for pdf in PLATES[::2]:
        lines = page_lines(doc[pdf - 1])
        if not any(re.match(r"Tav\b", ln) for ln in lines[:4]):
            continue  # not a caption page
        # plates run in strict order (checked: PDF 427 = VI, 451 = XVIII, 521 = LIII); the OCR'd
        # numeral is often garbled ("Tav KAXX:"), so the number comes from the page
        tav = _roman((pdf - PLATES.start) // 2 + 1)
        sec = section_of(pdf, plate=True, lines=lines)
        for ln in lines:
            m = CAPTION.match(ln)
            if not m or not (m.group(2) or m.group(3)):
                continue
            item = {"s": "5", "S": "5"}.get(m.group(1), m.group(1)).replace("I", "1").replace(
                "l", "1")
            label = (m.group(2) or m.group(3))[:40]
            row = {"plate": tav, "item": item, "pdf": pdf + 1, "label": label}
            if sec and m.group(2):
                row["id"], sure = form_id(sec, m.group(2))
                if not sure:
                    row["ocr_uncertain"] = True
            if m.group(4):
                row["prototype"] = True
            if m.group(5):
                row["text_page"] = int(m.group(5))
            out.append(row)
    return out


def dump(rows: list[dict], name: str, head: str) -> None:
    body = "rows:\n" + "".join(
        "- " + yaml.safe_dump(r, allow_unicode=True, sort_keys=False, default_flow_style=True,
                              width=10_000) for r in rows)
    (HERE / "evidence").mkdir(exist_ok=True)
    (HERE / "evidence" / name).write_text(head + body, encoding="utf-8")


def main() -> None:
    doc = fitz.open(PDF)
    ents = entries(doc)
    dump(ents, "entries.yaml",
         "# Atlante II form headings read from the OCR text layer by textlayer.py; do not edit.\n"
         "# date: the Datazione/Cronologia line as OCR'd (old-style numerals are often misread);\n"
         "# years: only when it read as two clean numbers. ocr_uncertain: the id needed a guess.\n")
    pls = plates(doc)
    dump(pls, "plates.yaml",
         "# Atlante II plate captions read from the OCR text layer by textlayer.py; do not edit.\n"
         "# plate, item number, the drawing's PDF page, the form, prototype or not, text page.\n")
    by = Counter(e["ware"] for e in ents)
    print(f"{len(ents)} headings: " + ", ".join(f"{w} {n}" for w, n in by.items()))
    print(f"  uncertain ids {sum(1 for e in ents if e.get('ocr_uncertain'))}; "
          f"with a date line {sum(1 for e in ents if 'date' in e)}; "
          f"clean years {sum(1 for e in ents if 'years' in e)}")
    print(f"{len(pls)} plate items on {len({p['plate'] for p in pls})} plates; "
          f"{sum(1 for p in pls if p.get('prototype'))} prototypes")


if __name__ == "__main__":
    main()
