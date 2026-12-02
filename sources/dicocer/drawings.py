"""DICOCER's drawing boxes, read from the PDF's structure → evidence/drawings.yaml.

Every DICOCER drawing is an embedded image inside a thin vector frame (with the scale, "1 : 20",
in its corner), and the entry's heading ("CNT-LOR J2a") is printed just below the frame, in the
same column. So each entry's drawing can be located exactly, without a model: the frame directly
above its heading, and inside it the union of the embedded images (the frame line and the scale
left out), with a small margin. rules.py uses the file for ``source.bbox`` (and the page), in
place of the extracting model's estimate. Positions only: no image or text leaves the book.

    uv run python sources/dicocer/drawings.py      # needs the PDF in this folder
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import fitz  # PyMuPDF
import yaml

HERE = Path(__file__).resolve().parent
PDF = HERE / "Lattara_6_Dicocer_dictionnaire_des_ceram.pdf"
OFFSET = 2  # printed page + 2 = PDF page
FIRST, LAST = 15, 584  # catalogue pages (printed), as textlayer.py
GAP = 40  # pt: the heading sits this close below its frame (measured: 10-25)
PAD = 2.0  # pt around the drawing


def _ids() -> dict[int, set[str]]:
    """Printed page → the entry ids printed on it (evidence/entries.yaml)."""
    data = yaml.safe_load((HERE / "evidence" / "entries.yaml").read_text(encoding="utf-8"))
    out: dict[int, set[str]] = {}
    for e in data["entries"]:
        out.setdefault(e["page"], set()).add(e["id"])
    return out


def frames(page: fitz.Page) -> list[fitz.Rect]:
    """The drawing frames: vector rectangles of drawing size (duplicates, drawn twice, merged)."""
    out: list[fitz.Rect] = []
    for g in page.get_drawings():
        for item in g["items"]:
            if item[0] != "re":
                continue
            r = fitz.Rect(item[1])
            if r.width < 60 or r.height < 25 or r.width > page.rect.width * 0.6:
                continue  # rules, text boxes, the running-head band
            if not any(abs(r.x0 - o.x0) < 3 and abs(r.y0 - o.y0) < 3
                       and abs(r.x1 - o.x1) < 3 and abs(r.y1 - o.y1) < 3 for o in out):
                out.append(r)
    return out


def headings(page: fitz.Page, ids: set[str]) -> list[tuple[str, fitz.Rect]]:
    """(id, position) of each entry heading on the page, matched to the printed ids."""
    by_text = {re.sub(r"\s+", " ", i): i for i in ids}
    out = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            text = "".join(s["text"] for s in line["spans"]).replace("฀", " ")
            text = re.sub(r"\s+", " ", re.sub(r"/\s+", "/", text)).strip()
            if text in by_text:
                out.append((by_text[text], fitz.Rect(line["bbox"])))
    return out


def drawing(page: fitz.Page, frame: fitz.Rect) -> fitz.Rect:
    """The drawing inside a frame: its embedded images, clipped to the frame, with a margin;
    the frame's inside if it holds no image (a vector drawing)."""
    box = fitz.Rect()
    for info in page.get_image_info():
        r = fitz.Rect(info["bbox"]) & frame
        if not r.is_empty and r.get_area() > 20:
            box |= r
    if box.is_empty:
        return frame + (2, 2, -2, -2)
    return (box + (-PAD, -PAD, PAD, PAD)) & frame


def read() -> tuple[list[dict], list[str], list[dict], Counter[str]]:
    """(drawings located, ids printed with no drawing, frames no heading claimed, counts)."""
    doc = fitz.open(PDF)
    ids = _ids()
    rows, bare, unclaimed, stats = [], [], [], Counter()
    for printed in range(FIRST, LAST + 1):
        page = doc[printed + OFFSET - 1]
        W, H = page.rect.width, page.rect.height
        fr = frames(page)
        heads = headings(page, ids.get(printed, set()))
        used: set[int] = set()
        no_frame: list[str] = []
        for rid, h in heads:
            cx = (h.x0 + h.x1) / 2
            cands = [(h.y0 - f.y1, k) for k, f in enumerate(fr)
                     if 0 <= h.y0 - f.y1 < GAP and f.x0 - 5 <= cx <= f.x1 + 5]
            if not cands:
                no_frame.append(rid)
                continue
            _, k = min(cands)
            if k in used:
                stats["frame claimed twice"] += 1
                continue
            used.add(k)
            d = drawing(page, fr[k])
            rows.append({
                "id": rid, "page_pdf": printed + OFFSET, "page": printed,
                "bbox": [round(d.x0 / W, 4), round(d.y0 / H, 4),
                         round(d.x1 / W, 4), round(d.y1 / H, 4)],
            })
            stats["located"] += 1
        left = [f for k, f in enumerate(fr) if k not in used]
        for f in left:
            unclaimed.append({"page_pdf": printed + OFFSET, "page": printed, "frame": [
                round(f.x0 / W, 4), round(f.y0 / H, 4), round(f.x1 / W, 4), round(f.y1 / H, 4)]})
        # a heading with no frame above it prints no drawing (a series heading such as "A-GRE
        # Cor0") — unless a frame on the page went unclaimed, which may be its drawing
        (stats.update({"heading with no frame, frame left on page": len(no_frame)}) if left
         else bare.extend(no_frame))
        stats["headings found"] += len(heads)
    stats["printed with no drawing"] = len(bare)
    stats["frames not claimed"] = len(unclaimed)
    return rows, bare, unclaimed, stats


def main() -> None:
    rows, bare, unclaimed, stats = read()
    seen = Counter(r["id"] for r in rows)
    head = (
        "# DICOCER drawing boxes: generated by drawings.py from the PDF's frames, embedded\n"
        "# images and entry headings; do not edit by hand. id, PDF page, printed page, bbox\n"
        "# (fractions of the page: x0, y0, x1, y1). An id printed twice has two rows (rules.py\n"
        "# takes the first). no_drawing: entries printed with no drawing (no frame above the\n"
        "# heading, none left on the page). unclaimed: frames no heading claimed (review).\n"
    )
    body = "drawings:\n" + "".join(
        "- " + yaml.safe_dump(r, allow_unicode=True, sort_keys=False, default_flow_style=True,
                              width=10_000)
        for r in rows
    )
    body += "no_drawing: " + yaml.safe_dump(sorted(bare), allow_unicode=True,
                                            default_flow_style=True, width=100)
    body += "unclaimed:\n" + "".join(
        "- " + yaml.safe_dump(u, sort_keys=False, default_flow_style=True, width=10_000)
        for u in unclaimed
    )
    (HERE / "evidence" / "drawings.yaml").write_text(head + body, encoding="utf-8")
    print(f"{len(rows)} drawings located; " + "; ".join(f"{k}: {v}" for k, v in stats.items()))
    twice = [i for i, n in seen.items() if n > 1]
    if twice:
        print("  printed twice:", ", ".join(twice))


if __name__ == "__main__":
    main()
