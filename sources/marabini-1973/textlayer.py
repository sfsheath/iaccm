"""Marabini Moevs 1973: the forms and the catalogue, read from the scan's OCR text layer →
evidence/forms.yaml and evidence/catalogue.yaml. Facts only: numbers, pages, date phrases.

- Each form is introduced by a heading "FORM II: <short description> (<date>). Nos. 25-35,
  Pls. …" — Republican forms (I-XXIX) carry a date in brackets; later chapters date by period.
  A form recurs under later chapters (periods, wares) with a heading of its own.
- The chapter (period and ware) of every heading, from the chapter title pages.
- Printed page of a PDF page: the page number printed on it, else from its neighbours (the scan
  leaves out blank pages, so the offset drifts from +5 to +31).
- The catalogue: "No. 296, Form LVI, Pls. 32, 74, p. 164." — vase number → form, plates, page.

    uv run python sources/marabini-1973/textlayer.py      # needs the PDF in this folder
"""

from __future__ import annotations

import re
from pathlib import Path

import fitz  # PyMuPDF
import yaml

HERE = Path(__file__).resolve().parent
PDF = HERE / "Marabini_Moevs_1973_Roman_Thin_Walled_Pottery_Cosa.pdf"
TEXT = range(5, 295)  # PDF pages of text (the plates and the foldout follow)
# chapter title pages (PDF page → period, ware), from the titles printed on them
CHAPTERS = [
    (38, "Republican", "unglazed"), (81, "Republican", "black lacquered"),
    (86, "Augustan", "unglazed"), (105, "Augustan", "glazed"),
    (111, "Augustan", "metallic glaze"), (123, "Augustan", "proto-orange glaze"),
    (134, "Tiberian-early Claudian", "unglazed"),
    (152, "Tiberian-early Claudian", "metallic glaze"),
    (167, "Tiberian-early Claudian", "orange glaze"), (188, "Early Imperial", "gray ware"),
    (206, "Claudian-Neronian", "introduction"), (210, "Claudian-Neronian", "unglazed"),
    (214, "Claudian-Neronian", "pale clay"), (216, "Claudian-Neronian", "glazed"),
    (230, "catalogue", ""),
]
ROMAN = r"[IVXL]+"
HEAD = re.compile(r"(?mi)^\s*F\s*o\s*R\s*M\s+(" + ROMAN + r")\s*(bis)?\s*[:;.]")
DATE = re.compile(r"\(([^()]*?(?:B\.\s*C|A\.\s*D|century)[^()]*)\)")
NOS = re.compile(r"Nos?\.\s*(\d+(?:\s*-\s*\d+)?(?:\s*,\s*\d+(?:\s*-\s*\d+)?)*)")
# OCR: "P1." / "PI." / "Pls," for "Pl."/"Pls.", "Form 1" for "Form I"; a run "Nos. 64-68"; a vase
# of two forms "Form V-VI" / "Form IV, VII"; no form or no plates on some entries
_F = r"[IVXL1l]+(?:\s*bis)?"
CAT = re.compile(r"Nos?\.\s*(\d+)(?:\s*-\s*(\d+))?\s*,\s*"
                 r"(?:Form\s+(" + _F + r"(?:\s*[-,]\s*" + _F + r")*)\s*(\(\?\))?\s*,?\s*)?"
                 r"(?:P[l1I]s?[.,]\s*([\d,\s]+?)\s*[.,]\s*)?p\.\s*(\d+)")


def chapter(pdf: int) -> tuple[str, str]:
    cur = ("introduction", "")
    for p, period, ware in CHAPTERS:
        if pdf >= p:
            cur = (period, ware)
    return cur


def printed_pages(doc: fitz.Document) -> dict[int, int]:
    """PDF page → printed page: the number printed at the top or foot, else interpolated."""
    seen: dict[int, int] = {}
    for i in TEXT:
        lines = [ln.strip() for ln in doc[i - 1].get_text().splitlines() if ln.strip()]
        for ln in lines[:1] + lines[-1:]:
            if re.fullmatch(r"\d{1,3}", ln) and 0 <= int(ln) - i <= 40:
                seen[i] = int(ln)
                break
    out = {}
    keys = sorted(seen)
    for i in TEXT:
        if i in seen:
            out[i] = seen[i]
            continue
        before = max((k for k in keys if k < i), default=None)
        after = min((k for k in keys if k > i), default=None)
        if before is not None and (after is None or seen[after] - seen[before] == after - before):
            out[i] = seen[before] + (i - before)
        elif after is not None:
            out[i] = seen[after] - (after - i)
    return out


def read() -> tuple[dict[str, dict], list[dict]]:
    doc = fitz.open(PDF)
    pages = printed_pages(doc)
    forms: dict[str, dict] = {}
    cat: list[dict] = []
    for i in TEXT:
        text = doc[i - 1].get_text()
        if i < 230:
            for m in HEAD.finditer(text):
                blk = re.sub(r"-\s*\n\s*", "", text[m.start() : m.start() + 600])
                blk = re.sub(r"\s+", " ", blk)
                end = re.search(r"Pls?\.\s*[\d,\s\-]+\.", blk)
                blk = blk[: end.end()] if end else blk[:300]
                period, ware = chapter(i)
                f = m.group(1).upper() + (" bis" if m.group(2) else "")
                occ = {"pdf": i, "page": pages.get(i), "period": period, "ware": ware}
                if (dm := DATE.search(blk)) and period == "Republican":
                    occ["date"] = re.sub(r"\s+", " ", dm.group(1)).strip()
                if nm := NOS.search(blk):
                    occ["nos"] = re.sub(r"\s+", "", nm.group(1))
                forms.setdefault(f, {"form": f, "headings": []})["headings"].append(occ)
        else:
            flat = re.sub(r"\s+", " ", text)
            for m in CAT.finditer(flat):
                forms_ = [re.sub(r"\s*BIS", " bis", re.sub(r"[1l]", "I", x.strip()).upper())
                          for x in re.split(r"[-,]", m.group(3))] if m.group(3) else []
                last = int(m.group(2) or m.group(1))
                for no in range(int(m.group(1)), last + 1 if last - int(m.group(1)) < 20 else 0):
                    e = {"no": no, "forms": forms_,
                         "plates": [int(x) for x in re.findall(r"\d+", m.group(5) or "")],
                         "page": int(m.group(6)), "pdf": i}
                    if m.group(4):
                        e["uncertain"] = True
                    cat.append(e)
    return forms, cat


def _roman(s: str) -> int:
    v = {"I": 1, "V": 5, "X": 10, "L": 50}
    n = [v[c] for c in s.split()[0]]
    return sum(-a if i + 1 < len(n) and a < n[i + 1] else a for i, a in enumerate(n))


def main() -> None:
    forms, cat = read()
    ordered = sorted(forms.values(), key=lambda f: (_roman(f["form"]), f["form"]))
    head = ("# Marabini Moevs 1973 forms, from the OCR text layer (textlayer.py); do not edit by\n"
            "# hand. Every heading of a form: PDF page, printed page, chapter (period, ware), the\n"
            "# dated phrase of a Republican heading, the catalogue numbers it lists.\n")
    (HERE / "evidence").mkdir(exist_ok=True)
    (HERE / "evidence" / "forms.yaml").write_text(
        head + yaml.safe_dump({"forms": ordered}, allow_unicode=True, sort_keys=False, width=100),
        encoding="utf-8")
    (HERE / "evidence" / "catalogue.yaml").write_text(
        "# Marabini Moevs 1973 catalogue: vase number → form(s), plates, text page\n"
        "# (textlayer.py).\n"
        "catalogue:\n" + "".join(
            "- " + yaml.safe_dump(c, sort_keys=False, default_flow_style=True, width=200)
            for c in sorted(cat, key=lambda c: c["no"])), encoding="utf-8")
    nums = {_roman(f) for f in forms if " " not in f}
    missing = [n for n in range(1, 76) if n not in nums]
    print(f"{len(forms)} forms with headings; missing numbers: {missing}; "
          f"{len(cat)} catalogue entries ({len({c['no'] for c in cat})} numbers)")


if __name__ == "__main__":
    main()
