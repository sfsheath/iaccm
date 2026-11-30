"""First look at a typology PDF before writing its profile (stage 0 of docs/adding-a-typology.md).

Produces, under the git-ignored ``index/survey/<pdf-stem>/`` (renders stay local — copyright
firewall):

- ``sheet-NN.png``  contact sheets of every page, labelled with the 1-based PDF page number, for
  spotting the book's parts (front matter, text, plates, spreads, back matter) at a glance;
- ``pages.tsv``     per page: text-layer characters, words, landscape flag, first text line;
- ``hits.tsv``      per page: matches of ``--pattern`` (e.g. a type-header regex), if given.

It reads nothing with a model and decides nothing: the output is for a person (or a chat session
with the PDF) to settle layout, id convention and page ranges, recorded in sources/<slug>/README.md.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_SHEET_PAGES = 96  # pages per contact sheet (12 × 8)
_SHEET_COLS = 12


@dataclass
class PageInfo:
    page: int  # 1-based PDF page
    chars: int
    words: int
    landscape: bool
    first_line: str


@dataclass
class Survey:
    pdf: Path
    out_dir: Path
    pages: list[PageInfo]
    sheets: list[Path]
    hits: dict[int, list[str]]

    @property
    def text_pages(self) -> int:
        return sum(1 for p in self.pages if p.chars > 200)

    @property
    def landscape_pages(self) -> int:
        return sum(1 for p in self.pages if p.landscape)


def _ranges(nums: list[int]) -> str:
    out: list[str] = []
    for n in sorted(nums):
        if out and int(out[-1].split("-")[-1]) == n - 1:
            out[-1] = f"{out[-1].split('-')[0]}-{n}"
        else:
            out.append(str(n))
    return ", ".join(out)


def survey_pdf(
    pdf: Path, out_dir: Path, pattern: str | None = None, dpi: int = 16
) -> Survey:
    import fitz  # PyMuPDF, as in ingest/pdf.py
    from PIL import Image, ImageDraw

    out_dir.mkdir(parents=True, exist_ok=True)
    rx = re.compile(pattern, re.MULTILINE) if pattern else None
    doc = fitz.open(str(pdf))
    infos: list[PageInfo] = []
    hits: dict[int, list[str]] = {}
    thumbs: list[tuple[int, Image.Image]] = []
    for i in range(1, doc.page_count + 1):
        page = doc.load_page(i - 1)
        text = page.get_text()
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        r = page.rect
        infos.append(PageInfo(i, len(text.strip()), len(text.split()), r.width > r.height, first))
        if rx:
            found = [m.group(0).strip() for m in rx.finditer(text)]
            if found:
                hits[i] = found
        pix = page.get_pixmap(dpi=dpi)
        thumbs.append((i, Image.frombytes("RGB", (pix.width, pix.height), pix.samples)))

    sheets: list[Path] = []
    for s in range(0, len(thumbs), _SHEET_PAGES):
        chunk = thumbs[s : s + _SHEET_PAGES]
        w = max(t.width for _, t in chunk)
        h = max(t.height for _, t in chunk)
        rows = (len(chunk) + _SHEET_COLS - 1) // _SHEET_COLS
        sheet = Image.new("RGB", (_SHEET_COLS * w, rows * h), "white")
        draw = ImageDraw.Draw(sheet)
        for k, (n, t) in enumerate(chunk):
            x, y = (k % _SHEET_COLS) * w, (k // _SHEET_COLS) * h
            sheet.paste(t, (x, y))
            draw.text((x + 2, y + 2), str(n), fill="red")
        path = out_dir / f"sheet-{len(sheets) + 1:02d}.png"
        sheet.save(path)
        sheets.append(path)

    with (out_dir / "pages.tsv").open("w", encoding="utf-8") as fh:
        fh.write("page\tchars\twords\tlandscape\tfirst_line\n")
        for p in infos:
            fh.write(f"{p.page}\t{p.chars}\t{p.words}\t{int(p.landscape)}\t{p.first_line[:80]}\n")
    if rx:
        with (out_dir / "hits.tsv").open("w", encoding="utf-8") as fh:
            fh.write("page\tmatches\n")
            for n, found in sorted(hits.items()):
                fh.write(f"{n}\t{' | '.join(found)}\n")
    return Survey(pdf, out_dir, infos, sheets, hits)


def summary(s: Survey) -> str:
    n = len(s.pages)
    low = [p.page for p in s.pages if p.chars <= 200]
    lines = [
        f"{s.pdf.name}: {n} PDF pages",
        f"  text layer: {s.text_pages}/{n} pages with >200 chars"
        + (" — NONE: extraction is purely visual" if s.text_pages == 0 else ""),
        f"  landscape pages: {s.landscape_pages}/{n}"
        + (" — likely two-page spreads" if s.landscape_pages > n / 2 else ""),
        f"  little/no text (plates? blanks?): {_ranges(low) or '-'}",
    ]
    if s.hits:
        lines.append(f"  pattern hits on {len(s.hits)} pages: {_ranges(list(s.hits))}")
    lines.append(f"  contact sheets: {', '.join(str(p) for p in s.sheets)}")
    return "\n".join(lines)
