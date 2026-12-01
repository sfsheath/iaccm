"""PDF ingest. Render plate pages and read them with the model to produce one structured
``FormRecord`` per published form.

IMPORTANT (CLAUDE.md rule 2): extraction is **visual-first**. We render every plate page in the
requested range and read it; we never decide a ware "has no form of type X" from the text layer
alone — a wrapped or mis-OCR'd line would silently drop the right candidate. The founding bug
lived exactly here.

Rendering uses PyMuPDF (``fitz``) — no ``poppler`` needed. Rendered pages/crops are transient and
git-ignored (``*.plate.png`` under ``.cache/``); they are derived from copyrighted source and are
never committed or exported (docs/copyright.md). Sending a page to the model for identification is
acceptable (owner's call: fair use); the *exported* artifact is facts + pointers only.
"""

from __future__ import annotations

import base64
import hashlib
import os
import time
from collections.abc import Callable, Iterable, Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, model_validator

from ..catalog.archetypes import ARCHETYPES
from ..catalog.models import FormRecord, PartType, SourcePointer
from ..catalog.vessel_class import normalize_vessel_class
from ..config import get_settings
from ..log import get_logger
from ..model import ModelClient, get_model_client
from ..model.base import json_schema_instruction, parse_json_response
from .profiles import SourceProfile, build_plate_prompt, build_prompt, is_plate_caption
from .source_rules import get_rules
from .windows import ClassWindow, class_windows

log = get_logger("iaccm.ingest")

# --- locator + extraction schema (what the model returns per page) -------------------------

class FormBBox(BaseModel):
    """Normalized box (0–1) around one form's profile drawing on the rendered page."""

    x0: float
    y0: float
    x1: float
    y1: float

    @model_validator(mode="before")
    @classmethod
    def _from_list(cls, v: object) -> object:
        """Accept ``[x0, y0, x1, y1]`` — the shape the prompt shows, and what open models return —
        as well as the object form (a whole page was lost to this once: DICOCER p.196)."""
        if isinstance(v, (list, tuple)) and len(v) == 4:
            return dict(zip(("x0", "y0", "x1", "y1"), v, strict=True))
        return v


class ExtractedForm(BaseModel):
    ware: str  # running header / ware, e.g. "CLAIR-C"
    form_id: str  # printed catalogue number for this form, e.g. "Dn 9.11"
    vessel_class: str  # printed shape word(s); normalized to canonical English in _to_record
    part_types: list[str] = Field(default_factory=list)  # mapped to PartType downstream
    description: str = ""  # our paraphrase of the diagnostic attributes
    origin: str | None = None  # production origin/region
    contents: str | None = None  # transported product
    date_start: int | None = None  # negative = BCE
    date_end: int | None = None
    archetype_ids: list[str] = Field(default_factory=list)  # 1–2 ids from the vocabulary
    cross_refs: list[str] = Field(default_factory=list)  # printed equivalences, e.g. "Hayes 50B"
    figure_label: str | None = None  # plate/figure label as printed
    item_label: str | None = None  # item number within the plate
    bbox: FormBBox | None = None  # box of this form's drawing; None if not drawn on this page
    bbox_image_index: int | None = None  # multi-image (class-window) only: which attached image
    #                                      (0-based) the bbox is on; ignored for single-image pages


class PageForms(BaseModel):
    forms: list[ExtractedForm] = Field(default_factory=list)


# --- checksum ------------------------------------------------------------------------------

def checksum(pdf_path: Path) -> str:
    """Content hash that binds a shared index bundle to the user's own local PDF."""
    h = hashlib.sha256()
    with Path(pdf_path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def local_pdfs() -> list[Path]:
    """Every source PDF on this machine: ``sources/*/*.pdf``, then any loose in ``corpus/``."""
    s = get_settings()
    return sorted(s.sources_path.glob("*/*.pdf")) + sorted(s.corpus_path.glob("*.pdf"))


def local_pdf(name: str) -> Path | None:
    """A source PDF by file name (as a run spec or catalog pointer names it)."""
    return next((p for p in local_pdfs() if p.name == name), None)


def find_source_pdf(
    target_checksum: str | None, source_file: str | None = None
) -> Path | None:
    """Resolve a catalog pointer to a local PDF (``local_pdfs``), so a distributed bundle works
    against a recipient's own drop-in copy. Tries, in order: exact content checksum (same file),
    then the original filename, then — if there is exactly one PDF — that file."""
    pdfs = local_pdfs()
    if target_checksum:
        for pdf in pdfs:
            if checksum(pdf) == target_checksum:
                return pdf
    if source_file:
        for pdf in pdfs:
            if pdf.name == source_file:
                return pdf
    return pdfs[0] if len(pdfs) == 1 else None


# --- rendering (fitz) ----------------------------------------------------------------------

def _cache_dir() -> Path:
    d = get_settings().root / ".cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def render_page(pdf_path: Path, page_pdf: int, dpi: int = 200) -> Path:
    """Render a 1-based PDF page to a transient PNG under the ignored cache dir."""
    import fitz  # PyMuPDF, lazy import

    pdf_path = Path(pdf_path)
    with fitz.open(pdf_path) as doc:
        page = doc[page_pdf - 1]
        pix = page.get_pixmap(dpi=dpi)
        out = _cache_dir() / f"{pdf_path.stem}_p{page_pdf}.plate.png"
        pix.save(out)
    return out


_CROP_PAD = 0.035  # margin added to every side of a bbox crop, as a fraction of the page


def turn_upright(png: Path, rotate: int) -> None:
    """Turn a rendered crop ``rotate`` degrees counter-clockwise, in place (sideways plates:
    ``SourcePointer.rotate``)."""
    if rotate % 360 == 0:
        return
    from PIL import Image

    with Image.open(png) as im:
        turned = im.rotate(rotate % 360, expand=True)
    turned.save(png)


def render_region(
    pdf_path: Path, page_pdf: int, bbox: list[float] | None, dpi: int = 200, rotate: int = 0
) -> Path:
    """Render a normalized-bbox crop of a page, or the whole page when ``bbox`` is None; a crop
    is turned ``rotate`` degrees counter-clockwise (the whole page never is)."""
    import fitz

    pdf_path = Path(pdf_path)
    with fitz.open(pdf_path) as doc:
        page = doc[page_pdf - 1]
        if bbox is None:
            return render_page(pdf_path, page_pdf, dpi=dpi)
        r = page.rect
        # Pad the box: model-located boxes are rough and a box that starts a few percent low cuts
        # the RIM off a profile — the most diagnostic part. A little neighbouring drawing in the
        # crop is far cheaper than a missing rim.
        x0, y0, x1, y1 = (
            max(0.0, bbox[0] - _CROP_PAD), max(0.0, bbox[1] - _CROP_PAD),
            min(1.0, bbox[2] + _CROP_PAD), min(1.0, bbox[3] + _CROP_PAD),
        )
        clip = fitz.Rect(
            r.x0 + x0 * r.width, r.y0 + y0 * r.height,
            r.x0 + x1 * r.width, r.y0 + y1 * r.height,
        )
        pix = page.get_pixmap(dpi=dpi, clip=clip)
        tag = "-".join(str(int(round(v * 1000))) for v in bbox)  # unique per crop region
        if rotate % 360:
            tag += f"-r{rotate % 360}"
        out = _cache_dir() / f"{pdf_path.stem}_p{page_pdf}_{tag}.crop.plate.png"
        pix.save(out)
        turn_upright(out, rotate)
    return out


def render_candidate_crops(
    forms: list[FormRecord], n: int, *, dpi: int = 200
) -> list[tuple[Path, str]]:
    """Render the profile-drawing crops of up to ``n`` candidate forms, for visual comparison.

    Per form: resolve its source PDF (``find_source_pdf``) and render its ``bbox`` crop
    (``render_region``); a form with no bbox falls back to its whole page; a form whose PDF cannot
    be resolved is skipped (stays a text-only candidate). Deduped by (source_file, page_pdf, bbox);
    input order preserved, capped at ``n``. Crops land in the git-ignored cache. Returns
    ``(png_path, form_id)`` pairs so the caller can key images→forms in the prompt."""
    out: list[tuple[Path, str]] = []
    seen: set[tuple[str | None, int, tuple[float, ...] | None]] = set()
    for f in forms:
        src = f.source
        if src is None or src.page_pdf is None:
            continue
        key = (src.source_file, src.page_pdf, tuple(src.bbox) if src.bbox else None)
        if key in seen:
            continue
        pdf = find_source_pdf(src.checksum, src.source_file)
        if pdf is None:
            continue
        seen.add(key)
        out.append((render_region(pdf, src.page_pdf, src.bbox, dpi=dpi, rotate=src.rotate), f.id))
        if len(out) >= n:
            break
    return out


def page_has_vector_art(pdf_path: Path, page_pdf: int, threshold: int = 20) -> bool:
    """Heuristic probe: are the plates vector line art (many drawing paths) or raster scans?
    Picks the eventual high-precision bbox method; for v1 we localize via the model regardless."""
    import fitz

    with fitz.open(Path(pdf_path)) as doc:
        return len(doc[page_pdf - 1].get_drawings()) >= threshold


# --- extraction ----------------------------------------------------------------------------

_PART_VALUES = {p.value: p for p in PartType}


def _to_part_types(values: Iterable[str]) -> list[PartType]:
    out: list[PartType] = []
    for v in values:
        p = _PART_VALUES.get(str(v).strip().lower())
        if p and p not in out:
            out.append(p)
    return out or [PartType.UNKNOWN]


_ARCH_IDS = {a.id for a in ARCHETYPES}


def _to_record(
    ef: ExtractedForm,
    short_title: str,
    source_file: str,
    printed: int,
    page_pdf: int,
    cs: str,
    ware_override: str | None = None,
    extracted_by: str | None = None,
    id_with_ware: bool = True,
    default_ware: str | None = None,
    rules: Callable[[FormRecord], FormRecord] | None = None,
) -> FormRecord:
    """Map one model-extracted form to a stored ``FormRecord`` (shared by live + batch paths).

    ``ware_override`` forces the ware (and hence the id prefix) for books whose ware is a section
    that never appears on the page and repeats across sections (e.g. Hayes: ARS Form 8 vs Late
    Roman C Form 8) — the caller supplies it per page-range segment via ``--ware``."""
    ware = (ware_override or "").strip() or ef.ware.strip() or default_ware or short_title
    ident = ef.form_id.strip()
    if not id_with_ware:
        full_id = ident
    else:
        full_id = ident if ident.startswith(ware) else f"{ware} {ident}".strip()
    bbox = [ef.bbox.x0, ef.bbox.y0, ef.bbox.x1, ef.bbox.y1] if ef.bbox else None
    rec = FormRecord(
        id=full_id,
        ware=ware,
        vessel_class=normalize_vessel_class(ef.vessel_class),  # printed term → canonical English
        part_types=_to_part_types(ef.part_types),
        description=ef.description.strip(),
        # keyed by page so a multi-page entry accumulates its pieces in order (FormRecord.union)
        description_by_page={page_pdf: ef.description.strip()} if ef.description.strip() else {},
        origin=(ef.origin.strip() or None) if ef.origin else None,
        contents=(ef.contents.strip() or None) if ef.contents else None,
        date_start=ef.date_start,
        date_end=ef.date_end,
        archetype_ids=[a for a in ef.archetype_ids if a in _ARCH_IDS],
        cross_refs=[c.strip() for c in ef.cross_refs if c.strip()],
        source=SourcePointer(
            short_title=short_title,
            source_file=source_file,
            page_printed=printed,
            page_pdf=page_pdf,
            checksum=cs,
            figure_label=ef.figure_label,
            item_label=ef.item_label,
            bbox=bbox,
        ),
        extracted_by=[extracted_by] if extracted_by else [],
    )
    return rules(rec) if rules else rec


def _window_record(
    ef: ExtractedForm,
    profile: SourceProfile,
    source_file: str,
    w: ClassWindow,
    cs: str,
    extracted_by: str | None = None,
) -> FormRecord:
    """Map one class-window form to a ``FormRecord``, pointing the citation at the page that
    actually carries the drawing (resolved from ``bbox_image_index`` over the window's page list),
    so ``show``/``render_region`` crop the right page. Falls back to the header page."""
    idx = ef.bbox_image_index
    if ef.bbox is not None and idx is not None and 0 <= idx < len(w.pages_pdf):
        page_pdf = w.pages_pdf[idx]
    else:
        page_pdf = w.pages_pdf[0]
    printed = page_pdf - profile.page_offset
    return _to_record(
        ef, profile.short_title, source_file, printed, page_pdf, cs, extracted_by=extracted_by
    )


# A unit of extraction (a page, or a class window), tagged with a printed page and a resume key
# (the resolved PDF page for page layouts; the class number for class-window). The resume key is
# what the caller records in the .done sidecar and matches against ``skip_page_pdfs``.
PageResult = tuple[int, int, list[FormRecord]]


# --- resume progress (drop-resilience) -----------------------------------------------------
# Field deployments are low-bandwidth with connections that drop. We checkpoint after every page
# (see CatalogStore.merge) and record which PDF pages are done in a sidecar under the git-ignored
# index dir, so a re-run skips finished pages — including the empty/divider pages that yield no
# records — and only re-spends model calls on pages that never completed.

def progress_path(profile_slug: str, cs: str) -> Path:
    d = get_settings().index_path
    d.mkdir(parents=True, exist_ok=True)
    return d / f"ingest.{profile_slug}.{cs[:12]}.done"


def load_done_pages(path: Path) -> set[int]:
    if not path.exists():
        return set()
    return {int(ln) for ln in path.read_text().split() if ln.strip().isdigit()}


def mark_page_done(path: Path, page_pdf: int) -> None:
    """Append one finished PDF page, fsync'd, so progress survives an abrupt kill."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"{page_pdf}\n")
        fh.flush()
        os.fsync(fh.fileno())


def extract_forms(
    pdf_path: Path,
    profile: SourceProfile,
    printed_pages: Iterable[int] | None = None,
    *,
    client: ModelClient | None = None,
    dpi: int | None = None,
    skip_page_pdfs: set[int] | None = None,
    ware_override: str | None = None,
    workers: int = 1,
) -> Iterator[PageResult]:
    """Read each requested printed page and yield ``(printed_page, page_pdf, records)`` as soon as
    that page is done — so the caller can checkpoint immediately (resilient to dropped connections).

    ``workers > 1`` runs that many model calls concurrently (for a batching server such as vLLM, or
    to speed up a live Claude run). Rendering stays on this thread (PyMuPDF is not thread-safe) and
    results are yielded here as they complete — completion order, not page order — so the caller
    remains the single writer of the catalog and the resume sidecar.

    ``profile.page_offset`` converts a printed page to its 1-based PDF page (DICOCER: +2). Pages
    whose resolved PDF page is in ``skip_page_pdfs`` are not rendered or sent — that is how a re-run
    resumes an interrupted ingest without re-spending. A page that errors is skipped (not yielded),
    so the run continues and the page is retried on the next run (breadth).
    """
    if printed_pages is None:
        raise ValueError("printed_pages is required — pass a page range (no whole-book scan).")

    pdf_path = Path(pdf_path)
    client = client or get_model_client()
    dpi = dpi if dpi is not None else profile.dpi
    skip = skip_page_pdfs or set()
    cs = checksum(pdf_path)

    tag = client.tag
    units: Iterator[_Unit]
    if profile.layout == "class-window":
        # One multi-image call per class; ``skip`` and the yielded key are class numbers, not pages.
        units = _window_units(pdf_path, profile, list(printed_pages), skip, dpi, cs, tag)
    else:
        units = _page_units(pdf_path, profile, printed_pages, skip, dpi, cs, tag, ware_override)

    def run(u: _Unit) -> PageResult | None:
        try:
            page_forms = client.parse(u.prompt, PageForms, images=u.images)
        except Exception as e:  # one bad page/class must not abort the run (breadth)
            log.warning("%s extraction failed: %s: %s", u.label, type(e).__name__, e)
            return None
        return u.printed, u.key, [u.to_record(ef) for ef in page_forms.forms]

    if workers <= 1:
        for u in units:
            res = run(u)
            if res is not None:
                yield res
        return

    from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait

    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending: set[Future[PageResult | None]] = set()
        for u in units:  # render on this thread; keep at most 2×workers calls in flight
            pending.add(pool.submit(run, u))
            if len(pending) >= 2 * workers:
                done, pending = wait(pending, return_when=FIRST_COMPLETED)
                yield from (r for f in done if (r := f.result()) is not None)
        while pending:
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            yield from (r for f in done if (r := f.result()) is not None)


class _Unit:
    """One model call's worth of work: prompt + rendered images, its resume key, and how to map an
    extracted form to a stored record."""

    def __init__(
        self,
        label: str,
        printed: int,
        key: int,
        prompt: str,
        images: list[Path],
        to_record: Callable[[ExtractedForm], FormRecord],
    ) -> None:
        self.label, self.printed, self.key = label, printed, key
        self.prompt, self.images, self.to_record = prompt, images, to_record


def _window_units(
    pdf_path: Path,
    profile: SourceProfile,
    printed_pages: list[int],
    skip: set[int],
    dpi: int,
    cs: str,
    tag: str,
) -> Iterator[_Unit]:
    for w in class_windows(pdf_path, profile, printed_pages):
        if w.key in skip:
            log.info("class %s: already done — skipping", w.key)
            continue
        imgs = [render_page(pdf_path, p, dpi=dpi) for p in w.pages_pdf]

        def rec(ef: ExtractedForm, w: ClassWindow = w) -> FormRecord:
            return _window_record(ef, profile, pdf_path.name, w, cs, extracted_by=tag)

        yield _Unit(
            f"class {w.key} (pp.pdf {w.pages_pdf})",
            w.header_printed, w.key, build_prompt(profile, w.header_printed), imgs, rec,
        )


@lru_cache(maxsize=16)
def _page_count(pdf_path: Path) -> int:
    import fitz

    with fitz.open(Path(pdf_path)) as doc:
        return int(doc.page_count)


def _context_pages(
    pdf_path: Path, profile: SourceProfile, page_pdf: int
) -> tuple[int | None, int | None]:
    """The previous / next PDF page attached as context for this page (None = not attached)."""
    prev = page_pdf - 1 if profile.prev_page_context and page_pdf > 1 else None
    nxt = None
    if profile.next_page_context and page_pdf < _page_count(pdf_path):
        nxt = page_pdf + 1
    return prev, nxt


def _page_images(
    pdf_path: Path, profile: SourceProfile, page_pdf: int, dpi: int
) -> list[Path]:
    """This page first (bboxes are relative to it), then the context pages the profile asks for:
    the previous page, then the next page. Order matches the prompt's CONTEXT IMAGE notes."""
    prev, nxt = _context_pages(pdf_path, profile, page_pdf)
    imgs = [render_page(pdf_path, page_pdf, dpi=dpi)]
    imgs += [render_page(pdf_path, p, dpi=dpi) for p in (prev, nxt) if p is not None]
    return imgs


def _page_prompt(
    pdf_path: Path, profile: SourceProfile, printed: int, page_pdf: int, ware: str | None
) -> str:
    prev, nxt = _context_pages(pdf_path, profile, page_pdf)
    return build_prompt(
        profile, printed, ware=ware, with_prev=prev is not None, with_next=nxt is not None
    )


def _page_units(
    pdf_path: Path,
    profile: SourceProfile,
    printed_pages: Iterable[int],
    skip: set[int],
    dpi: int,
    cs: str,
    tag: str,
    ware_override: str | None,
) -> Iterator[_Unit]:
    for printed in printed_pages:
        page_pdf = printed + profile.page_offset
        if page_pdf in skip:
            log.info("page %s (pdf %s): already done — skipping", printed, page_pdf)
            continue
        caption = is_plate_caption(profile, page_pdf)
        if caption is False:
            continue  # a drawing page: read with its caption page
        if caption:
            yield _plate_unit(pdf_path, profile, printed, page_pdf, dpi, cs, tag, ware_override)
            continue
        imgs = _page_images(pdf_path, profile, page_pdf, dpi)

        def rec(ef: ExtractedForm, printed: int = printed, page_pdf: int = page_pdf) -> FormRecord:
            return _to_record(
                ef, profile.short_title, pdf_path.name, printed, page_pdf, cs, ware_override,
                extracted_by=tag, id_with_ware=profile.id_with_ware,
                default_ware=profile.default_ware, rules=get_rules(profile.slug),
            )

        yield _Unit(
            f"page {printed} (pdf {page_pdf})",
            printed, page_pdf,
            _page_prompt(pdf_path, profile, printed, page_pdf, ware_override), imgs, rec,
        )


def _plate_unit(
    pdf_path: Path,
    profile: SourceProfile,
    printed: int,
    page_pdf: int,
    dpi: int,
    cs: str,
    tag: str,
    ware_override: str | None,
) -> _Unit:
    """A plate: caption page + facing drawing page in one call; records point at the drawing page
    (the boxes are on it). The resume key stays the caption page."""
    drawing = page_pdf + 1
    imgs = [render_page(pdf_path, page_pdf, dpi=dpi), render_page(pdf_path, drawing, dpi=dpi)]

    def rec(ef: ExtractedForm) -> FormRecord:
        return _to_record(
            ef, profile.short_title, pdf_path.name, drawing - profile.page_offset, drawing, cs,
            ware_override, extracted_by=tag, id_with_ware=profile.id_with_ware,
            default_ware=profile.default_ware, rules=get_rules(profile.slug),
        )

    return _Unit(
        f"plate pdf {page_pdf}+{drawing}", printed, page_pdf,
        build_plate_prompt(profile, printed, ware=ware_override), imgs, rec,
    )


def extract_forms_batch(
    pdf_path: Path,
    profile: SourceProfile,
    printed_pages: Iterable[int] | None = None,
    *,
    client: ModelClient | None = None,
    dpi: int | None = None,
    poll_seconds: int = 20,
    batch_size: int = 40,
    skip_page_pdfs: set[int] | None = None,
    ware_override: str | None = None,
) -> Iterator[PageResult]:
    """Same extraction as ``extract_forms`` but via the Batch API — ~50% cheaper, asynchronous.

    Pages are submitted in chunks of ``batch_size`` (each its own batch) to stay under the Batch
    API's 256 MB payload limit — essential for large/scanned books. Each chunk is polled to
    completion; results are yielded per page so the caller checkpoints after each chunk. Pages in
    ``skip_page_pdfs`` are not submitted (resume). Requires the Anthropic backend.
    """
    if printed_pages is None:
        raise ValueError("printed_pages is required — pass a page range (no whole-book scan).")

    from ..model.anthropic_client import AnthropicClient

    client = client or get_model_client()
    if not isinstance(client, AnthropicClient):
        raise RuntimeError(
            "Batch ingest requires the Anthropic backend (set IACCM_MODEL_PROVIDER=anthropic)."
        )
    dpi = dpi if dpi is not None else profile.dpi
    short_title = profile.short_title
    skip = skip_page_pdfs or set()
    sdk = client._client
    pdf_path = Path(pdf_path)
    cs = checksum(pdf_path)
    json_instr = json_schema_instruction(PageForms)

    if profile.plates is not None:
        raise NotImplementedError("plate pairs are not supported by the Batch API path yet")
    if profile.layout == "class-window":
        windows = [
            w for w in class_windows(pdf_path, profile, list(printed_pages)) if w.key not in skip
        ]
        yield from _extract_windows_batch(
            sdk, client, pdf_path, profile, windows, cs, json_instr, poll_seconds, batch_size
        )
        return

    pages = [p for p in printed_pages if (p + profile.page_offset) not in skip]
    if not pages:
        return

    errored = 0
    # Byte-bounded chunks, as for class windows: a page request carries its own scan plus (with
    # prev_page_context) the previous page's, so 40 full-page scans can exceed the 256 MB limit.
    page_bytes = {
        p: sum(im.stat().st_size for im in _page_images(
            pdf_path, profile, p + profile.page_offset, dpi)) * 4 // 3
        for p in pages
    }
    chunks: list[list[int]] = []
    cur: list[int] = []
    cur_bytes = 0
    for p in pages:
        if cur and (cur_bytes + page_bytes[p] > MAX_BATCH_B64_BYTES or len(cur) >= batch_size):
            chunks.append(cur)
            cur, cur_bytes = [], 0
        cur.append(p)
        cur_bytes += page_bytes[p]
    if cur:
        chunks.append(cur)
    nchunks = len(chunks)
    for ci, chunk in enumerate(chunks):
        requests: list[dict[str, Any]] = []
        page_by_id: dict[str, tuple[int, int]] = {}
        for printed in chunk:
            page_pdf = printed + profile.page_offset
            imgs = _page_images(pdf_path, profile, page_pdf, dpi)
            cid = f"p{printed}"
            page_by_id[cid] = (printed, page_pdf)
            content: list[dict[str, Any]] = [
                {
                    "type": "image",
                    "source": {
                        "type": "base64", "media_type": "image/png",
                        "data": base64.standard_b64encode(im.read_bytes()).decode(),
                    },
                }
                for im in imgs
            ]
            content.append(
                {
                    "type": "text",
                    "text": _page_prompt(pdf_path, profile, printed, page_pdf, ware_override)
                    + json_instr,
                }
            )
            requests.append(
                {
                    "custom_id": cid,
                    "params": {
                        "model": client.model_name,
                        "max_tokens": 16000,
                        "thinking": {"type": "adaptive"},
                        "messages": [{"role": "user", "content": content}],
                    },
                }
            )
        log.info(
            "chunk %d/%d: submitting %d page(s) (pp. %s–%s; ≈50%% pricing)…",
            ci + 1, nchunks, len(requests), chunk[0], chunk[-1],
        )
        batch = sdk.messages.batches.create(requests=requests)  # type: ignore[arg-type]
        log.info("batch %s submitted; polling every %ss…", batch.id, poll_seconds)
        while sdk.messages.batches.retrieve(batch.id).processing_status != "ended":
            time.sleep(poll_seconds)
        for result in sdk.messages.batches.results(batch.id):
            printed, page_pdf = page_by_id.get(result.custom_id, (0, 0))
            if result.result.type != "succeeded":
                errored += 1
                continue
            text = "".join(b.text for b in result.result.message.content if b.type == "text")
            try:
                page_forms = parse_json_response(text, PageForms)
            except Exception:
                errored += 1
                continue
            recs = [
                _to_record(
                    ef, short_title, pdf_path.name, printed, page_pdf, cs, ware_override,
                    extracted_by=client.tag, id_with_ware=profile.id_with_ware,
                    default_ware=profile.default_ware, rules=get_rules(profile.slug),
                )
                for ef in page_forms.forms
            ]
            yield printed, page_pdf, recs
        log.info("chunk %d done", ci + 1)

    if errored:
        log.warning("%d page request(s) errored or unparsable (will retry on next run)", errored)


# The Batch API rejects any request over 256 MB. A class-window request carries a whole multi-page
# entry (1–9 page images), so we pack windows into chunks by estimated base64 payload, not by count.
# 180 MB leaves headroom under the hard cap for the JSON envelope + prompt text atop the images.
MAX_BATCH_B64_BYTES = 180 * 1024 * 1024


def _pack_windows_by_bytes(
    windows: list[ClassWindow], page_path: dict[int, Path], batch_size: int
) -> list[list[ClassWindow]]:
    """Greedily group windows so each chunk's estimated base64 image payload stays under the API
    cap. Estimate = rendered PNG size × 4/3 (base64 expansion). A new chunk starts when the next
    window would breach the byte budget or the count cap; a single oversized window still ships
    alone (one class's span is far under the cap)."""
    chunks: list[list[ClassWindow]] = []
    cur: list[ClassWindow] = []
    cur_bytes = 0
    for w in windows:
        wbytes = sum(page_path[p].stat().st_size * 4 // 3 for p in w.pages_pdf)
        if cur and (cur_bytes + wbytes > MAX_BATCH_B64_BYTES or len(cur) >= batch_size):
            chunks.append(cur)
            cur, cur_bytes = [], 0
        cur.append(w)
        cur_bytes += wbytes
    if cur:
        chunks.append(cur)
    return chunks


def _extract_windows_batch(
    sdk: Any,
    client: Any,
    pdf_path: Path,
    profile: SourceProfile,
    windows: list[ClassWindow],
    cs: str,
    json_instr: str,
    poll_seconds: int,
    batch_size: int,
) -> Iterator[PageResult]:
    """Batch-API path for class-window layouts: one request per class, each carrying the window's
    full multi-image span. ``custom_id`` is the class key so results map back to their window; the
    yielded resume key is the class number (parallel to the page path's PDF page)."""
    if not windows:
        return
    dpi = profile.dpi
    errored = 0
    # Render each needed page once (cached on disk, shared pages deduped), then pack windows into
    # byte-bounded chunks so no single batch request exceeds the API's 256 MB limit.
    page_path: dict[int, Path] = {}
    for w in windows:
        for p in w.pages_pdf:
            if p not in page_path:
                page_path[p] = render_page(pdf_path, p, dpi=dpi)
    chunks = _pack_windows_by_bytes(windows, page_path, batch_size)
    nchunks = len(chunks)

    for ci, chunk in enumerate(chunks):
        requests: list[dict[str, Any]] = []
        win_by_id: dict[str, ClassWindow] = {}
        chunk_bytes = 0
        for w in chunk:
            content: list[dict[str, Any]] = []
            for p in w.pages_pdf:
                img_b64 = base64.standard_b64encode(page_path[p].read_bytes()).decode()
                chunk_bytes += len(img_b64)
                content.append(
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": "image/png", "data": img_b64},
                    }
                )
            content.append(
                {"type": "text", "text": build_prompt(profile, w.header_printed) + json_instr}
            )
            cid = f"c{w.key}"
            win_by_id[cid] = w
            requests.append(
                {
                    "custom_id": cid,
                    "params": {
                        "model": client.model_name,
                        "max_tokens": 16000,
                        "thinking": {"type": "adaptive"},
                        "messages": [{"role": "user", "content": content}],
                    },
                }
            )
        mb = chunk_bytes // (1024 * 1024)
        log.info(
            "chunk %d/%d: submitting %d class(es) (Class %s–%s; ~%d MB; ≈50%% pricing)…",
            ci + 1, nchunks, len(requests), chunk[0].key, chunk[-1].key, mb,
        )
        batch = sdk.messages.batches.create(requests=requests)  # type: ignore[arg-type]
        log.info("batch %s submitted; polling every %ss…", batch.id, poll_seconds)
        while sdk.messages.batches.retrieve(batch.id).processing_status != "ended":
            time.sleep(poll_seconds)
        for result in sdk.messages.batches.results(batch.id):
            win = win_by_id.get(result.custom_id)
            if win is None:
                continue
            if result.result.type != "succeeded":
                errored += 1
                continue
            text = "".join(b.text for b in result.result.message.content if b.type == "text")
            try:
                page_forms = parse_json_response(text, PageForms)
            except Exception:
                errored += 1
                continue
            recs = [
                _window_record(ef, profile, pdf_path.name, win, cs, extracted_by=client.tag)
                for ef in page_forms.forms
            ]
            yield win.header_printed, win.key, recs
        log.info("chunk %d done", ci + 1)

    if errored:
        log.warning("%d class request(s) errored or unparsable (will retry on next run)", errored)
