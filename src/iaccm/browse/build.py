"""``iaccm browse --build``: the catalogue browser as a folder of static files, for hosting.

Writes ``build/browse/`` (git-ignored): one HTML file per record, source and ware, a home page, a
search page that filters ``search.json`` in the browser, and — only with ``drawings=True`` — one
cropped drawing per located drawing, as WebP, used both as the record's drawing and as its
thumbnail (one file, not two: Cloudflare Pages' free plan allows 20,000 files per site). Whole
pages only for a source whose profile shares them (``rights: share: pages``, a public-domain or
openly licensed book); never PDFs.

Hosting the crops is an owner's exception to the copyright firewall, for project members behind
an access login: see docs/copyright.md and docs/deploy-browser.md. Without ``drawings`` the build
is facts only and needs no exception."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..catalog.models import FormRecord, SourcePointer, resolve_drawing_form
from ..config import get_settings
from ..ingest import pdf as pdfmod
from ..report import _cite, _dates
from . import pages
from .index import BrowseIndex, Query
from .server import PdfResolver

CROP_DPI = 150
CROP_MAX = (1000, 1000)  # px: sharp on the record page and as a 5x hover-enlarged thumbnail
PAGE_MAX = (1600, 2200)  # px: a whole page of a shareable source, readable on screen
MAX_FILES = 20_000  # Cloudflare Pages, free plan
WEBP_QUALITY = 80
_HTML_DIRS = ("record", "source", "ware")


def fold(text: str) -> str:
    """Accents off ('Çandarlı' → 'Candarli'), for file names and search text."""
    text = text.replace("ı", "i")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def file_slug(text: str) -> str:
    """A file-name-safe, collision-free slug: readable part + a short hash of the exact text
    ('Form 2/3B' and 'Form 2-3B' differ)."""
    base = re.sub(r"[^a-z0-9]+", "-", fold(text).lower()).strip("-")[:60] or "x"
    return f"{base}-{hashlib.sha1(text.encode()).hexdigest()[:6]}"


def search_text(text: str) -> str:
    """Lower case, accents off, punctuation → space: what search.js matches query words in."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", fold(text).lower()).split())


@dataclass(frozen=True)
class Image:
    stem: str  # img/<stem>.webp
    form: FormRecord  # the record whose drawing it is (a sibling for an undrawn sub-form)
    page: str | None = None  # img/<page>.webp: the whole page, for a source that shares pages
    # the record's further drawings (FormRecord.drawings), in order: (crop stem, page stem); a
    # drawing that could not be rendered is (None, None), so positions match drawings' indices
    extras: tuple[tuple[str | None, str | None], ...] = ()


class StaticLinks(pages.Links):
    """File paths of the static build. Crops; whole pages only for sources that share them."""

    live = False
    home = "/"
    search_action = "/search.html"
    timeline_path = "/timeline.html"
    drawing_note = "Crop from the source book, shared with project members only."

    def __init__(self, images: dict[str, Image]) -> None:
        self.images = images

    def record(self, rec_id: str) -> str:
        return f"/record/{file_slug(rec_id)}.html"

    def source(self, slug: str) -> str:
        return f"/source/{slug}.html"

    def ware(self, ware: str) -> str:
        return f"/ware/{file_slug(ware)}.html"

    def search(self, **params: object) -> str:
        return pages.url(self.search_action, **params)

    def crop(self, rec_id: str, n: int = 0) -> str | None:
        im = self.images.get(rec_id)
        if im is None:
            return None
        stem = im.stem if not n else (im.extras[n - 1][0] if n <= len(im.extras) else None)
        return f"/img/{stem}.webp" if stem else None

    def thumb(self, rec_id: str) -> str | None:
        return self.crop(rec_id)  # the same file, shown small

    def page(self, rec_id: str, n: int = 0) -> str | None:
        im = self.images.get(rec_id)
        if im is None:
            return None
        stem = im.page if not n else (im.extras[n - 1][1] if n <= len(im.extras) else None)
        return f"/img/{stem}.webp" if stem else None


def _render_crop(doc: object, page_pdf: int, bbox: list[float]) -> bytes:
    """PNG bytes of a padded bbox crop, as ``ingest.pdf.render_region`` pads it, kept in memory
    (the build writes only its WebP files)."""
    import fitz

    page = doc[page_pdf - 1]  # type: ignore[index]
    r = page.rect
    pad = pdfmod._CROP_PAD  # noqa: SLF001 (the same margin as every other crop)
    x0, y0 = max(0.0, bbox[0] - pad), max(0.0, bbox[1] - pad)
    x1, y1 = min(1.0, bbox[2] + pad), min(1.0, bbox[3] + pad)
    clip = fitz.Rect(r.x0 + x0 * r.width, r.y0 + y0 * r.height,
                     r.x0 + x1 * r.width, r.y0 + y1 * r.height)
    return bytes(page.get_pixmap(dpi=CROP_DPI, clip=clip).tobytes("png"))


def _valid_bbox(b: list[float] | None) -> bool:
    return bool(b) and len(b) == 4 and b[2] > b[0] and b[3] > b[1]  # type: ignore[index,arg-type]


def render_images(
    ix: BrowseIndex, img_dir: Path, say: Callable[[str], None] = print
) -> dict[str, Image]:
    """One crop per located drawing (a record without its own uses its type's, as
    the live browser does). Files are named by the drawing's form and box, so an unchanged
    drawing is not re-rendered and a corrected box gets a new file; files no longer used are
    removed."""
    import io

    import fitz
    from PIL import Image as PILImage

    img_dir.mkdir(parents=True, exist_ok=True)
    pdfs = PdfResolver()
    docs: dict[Path, fitz.Document] = {}
    out: dict[str, Image] = {}
    made = reused = missing = 0
    bad: list[str] = []

    def doc_for(src: SourcePointer) -> fitz.Document | None:
        pdf = pdfs.find(src)
        if pdf is None:
            return None
        if pdf not in docs:
            docs[pdf] = fitz.open(pdf)
        return docs[pdf]

    def render_one(form_id: str, src: SourcePointer) -> str | None:
        """The crop file of one drawing (rendered once; reused while its box is unchanged)."""
        nonlocal made, reused, missing
        assert src.bbox is not None and src.page_pdf is not None
        turn = f"|r{src.rotate}" if src.rotate else ""  # a turned drawing is a new image
        key = hashlib.sha1(
            f"{src.source_file}|{src.page_pdf}|{src.bbox}{turn}".encode()
        ).hexdigest()[:8]
        stem = f"{file_slug(form_id)}-{key}"
        crop = img_dir / f"{stem}.webp"
        if crop.exists():
            reused += 1
            return stem
        doc = doc_for(src)
        if doc is None:
            missing += 1
            return None
        try:
            png = _render_crop(doc, src.page_pdf, src.bbox)
        except Exception as e:  # a bad page number or box must not stop the build
            bad.append(f"{form_id} ({e})")
            return None
        with PILImage.open(io.BytesIO(png)) as im:
            img = im.convert("RGB")
        if src.rotate % 360:  # a plate printed sideways: turn the drawing upright
            img = img.rotate(src.rotate % 360, expand=True)
        img.thumbnail(CROP_MAX)
        img.save(crop, "WEBP", quality=WEBP_QUALITY, method=6)
        made += 1
        return stem

    def render_page(src: SourcePointer) -> str | None:
        """The whole-page file, for a public-domain / open source that shares pages."""
        assert src.page_pdf is not None
        where = f"{src.source_file}|{src.page_pdf}".encode()
        page_stem = f"page-{hashlib.sha1(where).hexdigest()[:10]}"
        page_file = img_dir / f"{page_stem}.webp"
        if page_file.exists():
            return page_stem
        doc = doc_for(src)
        if doc is None:
            return None
        whole = doc[src.page_pdf - 1].get_pixmap(dpi=CROP_DPI).tobytes("png")
        with PILImage.open(io.BytesIO(whole)) as im:
            img = im.convert("RGB")
        img.thumbnail(PAGE_MAX)
        img.save(page_file, "WEBP", quality=WEBP_QUALITY, method=6)
        return page_stem

    for n, rec in enumerate(ix.records, 1):
        form = resolve_drawing_form(rec, ix.wares.get(rec.ware, []))
        src = form.source if form else None
        if form is None or src is None or not src.bbox or src.page_pdf is None:
            continue
        if not _valid_bbox(src.bbox):
            bad.append(form.id)
            continue
        stem = render_one(form.id, src)
        if stem is None:
            continue
        share = ix.rights_of(form).share == "pages"
        page_stem = render_page(src) if share else None
        extras: list[tuple[str | None, str | None]] = []
        if form.id == rec.id:  # a record's further drawings are its own, never a sibling's
            for dr in rec.drawings:
                ok = dr.bbox and dr.page_pdf is not None and _valid_bbox(dr.bbox)
                st = render_one(rec.id, dr) if ok else None
                extras.append((st, render_page(dr) if st and share else None))
        out[rec.id] = Image(stem, form, page_stem, tuple(extras))
        if n % 200 == 0:
            say(f"  drawings: {n}/{len(ix.records)} records")
    keep = {f"{im.stem}.webp" for im in out.values()} | {
        f"{im.page}.webp" for im in out.values() if im.page} | {
        f"{st}.webp" for im in out.values() for pair in im.extras for st in pair if st}
    stale = [p for p in img_dir.iterdir() if p.name not in keep]
    for p in stale:
        p.unlink()
    for d in docs.values():
        d.close()
    say(f"  drawings: {len({im.stem for im in out.values()})} images for {len(out)} records "
        f"({made} rendered, {reused} reused, {len(stale)} stale removed, "
        f"{missing} with no local PDF, {len(bad)} unusable boxes)")
    for b in sorted(set(bad))[:20]:
        say(f"    unusable drawing box: {b}")
    return out


def search_data(ix: BrowseIndex, lk: StaticLinks) -> dict[str, object]:
    """What search.js filters: one compact entry per record, in catalogue order. ``x`` holds every
    word a query may match — the record's text and the names it is cited by ('hayes 50b')."""
    recs = []
    for r in ix.records:
        names = sorted(ix._keys(r.id, r))  # noqa: SLF001 (the index's own name keys)
        hay = " ".join([
            r.id, r.ware, r.vessel_class, r.description, r.origin or "", r.contents or "",
            *r.cross_refs, *(f"{k} {v}" for k, v in r.attributes.items()), *names,
        ])
        recs.append({
            "i": r.id, "u": lk.record(r.id), "s": ix.slug_of(r), "w": r.ware,
            "v": r.vessel_class, "p": [p.value for p in r.part_types], "o": r.origin or "",
            "a": r.archetype_ids, "d0": r.date_start, "d1": r.date_end,
            "c": int(bool(r.corrections)), "dt": _dates(r), "ci": _cite(r),
            "th": lk.thumb(r.id), "m": int(r.id in ix.shapes), "x": search_text(hay),
        })
    return {"sources": {k: s.title for k, s in ix.sources.items()}, "records": recs}


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build(
    out: Path | None = None, drawings: bool = False, say: Callable[[str], None] = print
) -> Path:
    out = out or get_settings().root / "build" / "browse"
    ix = BrowseIndex.load()
    say(f"browse build: {len(ix.records)} records → {out}"
        + (" (with drawings)" if drawings else " (facts only)"))
    for sub in _HTML_DIRS:  # pages are cheap: rewrite them all, so removed records disappear
        if (out / sub).exists():
            shutil.rmtree(out / sub)
    (out / "models.html").unlink(missing_ok=True)  # the page of all models (removed: too heavy)
    if drawings:
        images = render_images(ix, out / "img", say)
    else:
        images = {}
        if (out / "img").exists():
            shutil.rmtree(out / "img")  # a facts-only build must not carry earlier crops
    lk = StaticLinks(images)
    with pages.use_links(lk):
        _write(out / "index.html", pages.home(ix, {}, crops=drawings))
        for slug, s in ix.sources.items():
            _write(lk_path(out, lk.source(slug)), pages.source_page(ix, s, False, thumbs=drawings))
        for w in ix.wares:
            _write(lk_path(out, lk.ware(w)), pages.ware_page(ix, w, thumbs=drawings))
        for r in ix.records:
            im = images.get(r.id)
            d = (pages.Drawing("ok", im.form) if im
                 else pages.Drawing("none" if drawings else "disabled"))
            _write(lk_path(out, lk.record(r.id)), pages.record_page(ix, r, d))
        _write(out / "search.html", pages.search_page(ix, Query(), None, thumbs=drawings))
        _write(out / "404.html", pages.not_found("No such page in the catalogue."))
        _write(out / "timeline.html", pages.timeline_page(ix))
        _write(out / "timeline.json", json.dumps(pages.timeline_data(ix, thumbs=drawings),
                                                 ensure_ascii=False, separators=(",", ":")))
    _write(out / "search.json",
           json.dumps(search_data(ix, lk), ensure_ascii=False, separators=(",", ":")))
    for js in ("search.js", "shape3d.js", "timeline.js"):
        shutil.copy(Path(__file__).with_name(js), out / js)
    # Cloudflare Pages headers: keep the site out of search engines
    _write(out / "_headers", "/*\n  X-Robots-Tag: noindex, nofollow\n")
    n_files = sum(1 for p in out.rglob("*") if p.is_file())
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    say(f"browse build: {n_files} files, {size / 1e6:.0f} MB in {out}")
    if n_files > 0.9 * MAX_FILES:
        say(f"⚠  {n_files} files: Cloudflare Pages' free plan allows {MAX_FILES:,} per site "
            "(paid plans 100,000; see docs/deploy-browser.md).")
    return out


def lk_path(out: Path, link: str) -> Path:
    """The file a root-relative link of the build points at."""
    return out / link.lstrip("/")


def deploy(out: Path, project: str) -> int:
    """Upload a build to Cloudflare Pages (``npx wrangler pages deploy``); returns its exit code.
    Wrangler uploads only files that changed since the last deploy."""
    cmd = ["npx", "wrangler", "pages", "deploy", str(out), "--project-name", project,
           "--branch", "main"]
    print("$ " + " ".join(cmd))
    return subprocess.call(cmd)
