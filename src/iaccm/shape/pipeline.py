"""Catalogue form → crop from the user's PDF → profile → mesh, with QA artefacts.

Outputs (``config.shapes_path``, default ``index/shapes/``), per form:
  <source-slug>/<form>.profile.json   scale-independent half-section (models.Profile)
  <source-slug>/<form>.obj            revolved solid (height 1, axis = z)
  <source-slug>/<form>.png            section + render, drawn from the geometry only
  manifest.jsonl                      one line per attempted form: status, flags, paths
QA overlays (the crop with cavity/section/axis drawn on it) go to ``.cache/shapes/`` — they
contain plate pixels, so they stay in the git-ignored cache (docs/copyright.md).

Review: ``sources/<slug>/shapes.yaml`` lists forms whose extraction was judged unusable
(``rejected: {form id: reason}``). They are recorded as "rejected" in the manifest, never modelled,
and so never shown in the browser.

A form with further drawings (``FormRecord.drawings``) is traced from each, and the best profile
is modelled (``best_drawing``; the ranking is ``_score``). ``drawing: {form id: n}`` in shapes.yaml
pins the choice in review (0 = the main drawing, n = the n-th further one).
"""

from __future__ import annotations

import csv
import json
import random
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from ..catalog.models import FormRecord, SourcePointer
from ..catalog.store import CatalogStore
from ..config import get_settings
from ..ingest import pdf as pdfmod
from .models import Profile

if TYPE_CHECKING:
    from .extract import Extraction

CROP_DPI = 300


@dataclass
class ShapeResult:
    form_id: str
    status: str  # ok | failed | skipped
    reason: str = ""
    flags: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)


def _shapes_yaml(slug: str) -> dict[str, object]:
    import yaml

    path = get_settings().sources_path / slug / "shapes.yaml"
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def load_review(slug: str) -> dict[str, str]:
    """form id → reason, from ``sources/<slug>/shapes.yaml`` (absent file → nothing rejected)."""
    rej = _shapes_yaml(slug).get("rejected") or {}
    return {str(k): str(v) for k, v in rej.items()} if isinstance(rej, dict) else {}


def pinned_drawing(slug: str) -> dict[str, int]:
    """form id → drawing index chosen in review (``drawing:`` in shapes.yaml)."""
    pins = _shapes_yaml(slug).get("drawing") or {}
    return {str(k): int(v) for k, v in pins.items()} if isinstance(pins, dict) else {}


def no_handles(slug: str) -> dict[str, str]:
    """form id → reason, for models kept but whose handles were judged false in review
    (decoration, a rim flange or a knob taken for a handle): ``no_handles:`` in shapes.yaml."""
    nh = _shapes_yaml(slug).get("no_handles") or {}
    return {str(k): str(v) for k, v in nh.items()} if isinstance(nh, dict) else {}


def section_side(slug: str) -> str | None:
    """The side a source always draws its sections on (``section_side:`` in shapes.yaml)."""
    side = _shapes_yaml(slug).get("section_side")
    return str(side) if side in ("left", "right") else None


def source_ids(slug: str, ware: str = "") -> list[str]:
    """Catalogue ids, in catalogue order, of a source's records that have a drawing bbox
    (optionally only one ware)."""
    from ..ingest.profiles import PROFILES

    prof = PROFILES.get(slug)
    if prof is None:
        raise KeyError(f"no source profile {slug!r}")
    return [r.id for r in CatalogStore()
            if r.source and r.source.short_title == prof.short_title and r.source.bbox
            and (not ware or r.ware == ware)]


def safe_name(form_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", form_id).strip("_")


def sample_from_grades(grades_csv: Path, n: int, grade: str = "A", seed: int = 1130) -> list[str]:
    """``n`` form ids of the given grade from a grading sheet (n, source, id, grade, note),
    stratified: one per source first, then random fill."""
    by_src: dict[str, list[str]] = defaultdict(list)
    with Path(grades_csv).open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row["grade"] == grade:
                by_src[row["source"]].append(row["id"])
    rng = random.Random(seed)
    picked: list[str] = []
    for src in sorted(by_src):
        rng.shuffle(by_src[src])
        if len(picked) < n:
            picked.append(by_src[src].pop())
    rest = [i for ids in by_src.values() for i in ids]
    rng.shuffle(rest)
    return picked + rest[: max(0, n - len(picked))]


def _pdf_for(src: SourcePointer | None) -> Path | None:
    if src is None:
        return None
    for p in pdfmod.local_pdfs():  # file name first: hashing every PDF is slow
        if src.source_file and p.name == src.source_file:
            return p
    return pdfmod.find_source_pdf(src.checksum, src.source_file)


def render_crop(
    pdf: Path, page_pdf: int, bbox: list[float], dpi: int = CROP_DPI, rotate: int = 0
) -> object:
    """Grayscale crop as a numpy array, rendered in memory (same padding as the rest of the app,
    ``pdf._CROP_PAD``), turned ``rotate`` degrees counter-clockwise — nothing written to disk."""
    import fitz
    import numpy as np

    pad = pdfmod._CROP_PAD
    with fitz.open(pdf) as doc:
        page = doc[page_pdf - 1]
        r = page.rect
        x0, y0 = max(0.0, bbox[0] - pad), max(0.0, bbox[1] - pad)
        x1, y1 = min(1.0, bbox[2] + pad), min(1.0, bbox[3] + pad)
        clip = fitz.Rect(r.x0 + x0 * r.width, r.y0 + y0 * r.height,
                         r.x0 + x1 * r.width, r.y0 + y1 * r.height)
        pix = page.get_pixmap(dpi=dpi, clip=clip, colorspace=fitz.csGRAY, alpha=False)
        arr = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, : pix.width]
        return np.ascontiguousarray(np.rot90(arr, (rotate % 360) // 90))


SNAP_SLACK = 0.03  # page fraction a catalogue drawing box is widened by when snapping
SNAP_MAX_GROWTH = 2.0  # an image larger than this × the drawing box is a plate, not a figure


def snap_to_figure(pdf: Path, page_pdf: int, bbox: list[float]) -> list[float] | None:
    """The bbox of the embedded raster figure under a drawing box, normalised to the page, or
    None. Sources whose plates are embedded drawings (DICOCER) place each drawing as its own
    image: its bbox is the drawing's exact extent, where the catalogue box is an estimate that can
    cut the rim or land on the caption. Whole-page scans (one image filling the page) never snap.
    The box is widened by ``SNAP_SLACK`` (catalogue boxes are often a little low, starting below
    the rim); the image must then lie partly under it (≥ 15 % of its area) and is the one with
    most overlap.
    """
    import fitz

    with fitz.open(pdf) as doc:
        page = doc[page_pdf - 1]
        r = page.rect
        k = SNAP_SLACK
        box0 = fitz.Rect(r.x0 + bbox[0] * r.width, r.y0 + bbox[1] * r.height,
                         r.x0 + bbox[2] * r.width, r.y0 + bbox[3] * r.height)
        box = fitz.Rect(r.x0 + (bbox[0] - k) * r.width, r.y0 + (bbox[1] - k) * r.height,
                        r.x0 + (bbox[2] + k) * r.width, r.y0 + (bbox[3] + k) * r.height)
        best, best_area = None, 0.0
        for info in page.get_image_info():
            im = fitz.Rect(info["bbox"]) & r
            if (im.is_empty or im.get_area() > SNAP_MAX_GROWTH * box0.get_area()
                    or min(info["width"], info["height"]) < 32):  # 1×1 patches: masks, not figures
                continue
            inter = (im & box).get_area()
            if inter >= 0.15 * im.get_area() and inter > best_area:
                best, best_area = im, inter
        if best is None:
            return None
        return [round((best.x0 - r.x0) / r.width, 4), round((best.y0 - r.y0) / r.height, 4),
                round((best.x1 - r.x0) / r.width, 4), round((best.y1 - r.y0) / r.height, 4)]


def _slug(pdf: Path, short_title: str) -> str:
    sources = get_settings().sources_path.resolve()
    if pdf.resolve().parent.parent == sources:
        return pdf.resolve().parent.name
    return safe_name(short_title).lower()


def _qa_overlay(path: Path, gray: object, ex: object) -> None:
    import numpy as np
    from PIL import Image

    g = np.asarray(gray, dtype=float)
    g = g / 255.0 if g.max() > 1.5 else g
    rgb = np.stack([g, g, g], -1)
    rgb[ex.cavity] = rgb[ex.cavity] * 0.6 + np.array([0.2, 0.45, 1.0]) * 0.4  # type: ignore[attr-defined]
    rgb[ex.section] = rgb[ex.section] * 0.3 + np.array([1.0, 0.1, 0.1]) * 0.7  # type: ignore[attr-defined]
    rgb[:, max(0, ex.axis_x - 1) : ex.axis_x + 2] = [0.1, 0.75, 0.2]  # type: ignore[attr-defined]
    img = Image.fromarray((rgb * 255).clip(0, 255).astype("uint8"))
    from PIL import ImageDraw

    draw = ImageDraw.Draw(img)
    for hd in getattr(ex, "handles", []):  # handle centrelines, drawn at their traced thickness
        pts = [(float(x), float(y)) for x, y in hd["path"]]
        draw.line(pts, fill=(255, 140, 0), width=max(2, int(hd["thickness"])))
        draw.line(pts, fill=(120, 40, 0), width=2)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)


def build(
    form_ids: list[str],
    out_dir: Path | None = None,
    qa: bool = True,
    segments: int = 96,
    say: Callable[[str], object] = print,
) -> list[ShapeResult]:
    """Extract, normalise and revolve each form; write outputs and upsert the manifest."""
    from .extract import normalise
    from .revolve import vessel_mesh_smooth, write_obj, write_preview

    s = get_settings()
    out = Path(out_dir) if out_dir else s.shapes_path
    qa_dir = s.root / ".cache" / "shapes"
    wanted = set(form_ids)
    recs: dict[str, FormRecord] = {}
    for r in CatalogStore():
        if r.id in wanted and r.id not in recs and r.source and r.source.bbox:
            recs[r.id] = r
    results: list[ShapeResult] = []
    for fid in form_ids:
        rec = recs.get(fid)
        if rec is None or rec.source is None or rec.source.bbox is None:
            results.append(ShapeResult(fid, "skipped", "no catalogue record with a drawing bbox"))
            continue
        pdf = _pdf_for(rec.source)
        if pdf is None or rec.source.page_pdf is None:
            results.append(ShapeResult(fid, "skipped", "source PDF not found locally"))
            continue
        slug = _slug(pdf, rec.source.short_title)
        stem = safe_name(fid)
        rejected = load_review(slug).get(fid)
        if rejected is not None:  # judged unusable in review: never modelled
            results.append(ShapeResult(fid, "rejected", f"review: {rejected}"))
            continue
        drawings = [d for d in rec.all_drawings() if d.page_pdf is not None]
        pin = pinned_drawing(slug).get(fid)
        tried: list[tuple[int, SourcePointer, list[float], Extraction]] = []
        for i, src in enumerate(drawings):
            if pin is not None and i != pin:
                continue
            dpdf = pdf if src.source_file == rec.source.source_file else _pdf_for(src)
            if dpdf is None:
                continue
            false_handles = fid in no_handles(slug)
            bbox, gray, ex = _trace(dpdf, src, slug, handles=not false_handles)
            if false_handles:  # handles judged false in review: none were looked for
                ex.flags.append("handles_dropped")
            if qa and ex.cavity is not None:
                shown = ex.gray if ex.gray is not None else gray  # deskewed crop if rotated
                name = stem if i == 0 else f"{stem}.d{i}"
                _qa_overlay(qa_dir / slug / f"{name}.qa.png", shown, ex)
            tried.append((i, src, bbox, ex))
        if not tried:
            results.append(ShapeResult(fid, "skipped", f"no drawing {pin} to trace"))
            continue
        ok = [t for t in tried if t[3].ok]
        if not ok:
            ex = tried[0][3]
            results.append(ShapeResult(fid, "failed", ex.reason, ex.flags))
            say(f"  ✗ {fid}: {ex.reason}")
            continue
        scored = [(t, normalise(t[3])) for t in ok]
        (idx, src, bbox, ex), norm = max(scored, key=lambda tn: _score(tn[1], tn[0][3]))
        if len(tried) > 1:
            ex.flags.append("best_drawing")
        if pin is not None:
            ex.flags.append("drawing_pinned")
        prof = Profile(
            form_id=fid, source=rec.source.short_title, source_slug=slug,
            page_pdf=src.page_pdf, bbox=bbox, drawing=idx, method=ex.method,
            mirrored=ex.mirrored, flags=ex.flags, **norm,  # type: ignore[arg-type]
        )
        d = out / slug
        d.mkdir(parents=True, exist_ok=True)
        pj, obj, png = d / f"{stem}.profile.json", d / f"{stem}.obj", d / f"{stem}.png"
        pj.write_text(prof.model_dump_json(indent=1), encoding="utf-8")
        verts, quads, normals = vessel_mesh_smooth(prof.polygon, prof.corners, prof.handles,
                                                   segments=segments)
        write_obj(obj, verts, quads, comment=f"IACCM shape v{prof.version}: {fid} "
                  f"({prof.source}). Height normalised to 1; axis = z.", normals=normals)
        write_preview(png, prof.polygon, title=f"{fid} — {prof.source}", handles=prof.handles)
        files = [str(p.relative_to(s.root)) if p.is_relative_to(s.root) else str(p)
                 for p in (pj, obj, png)]
        results.append(ShapeResult(fid, "ok", "", ex.flags, files))
        say(f"  ✓ {fid}: {prof.method}, aspect {prof.aspect:.2f}"
            + (f", from drawing {idx} of {len(drawings)} (0 = main)" if len(drawings) > 1 else "")
            + (f"  [{', '.join(ex.flags)}]" if ex.flags else ""))
    _upsert_manifest(out / "manifest.jsonl", results)
    return results


def _trace(
    pdf: Path, src: SourcePointer, slug: str, handles: bool = True
) -> tuple[list[float], object, Extraction]:
    """Crop one drawing and trace its profile: (bbox used, grayscale crop, Extraction)."""
    import numpy as np

    from .extract import extract

    assert src.bbox is not None and src.page_pdf is not None
    bbox = snap_to_figure(pdf, src.page_pdf, src.bbox) or src.bbox
    gray = np.asarray(render_crop(pdf, src.page_pdf, bbox, rotate=src.rotate))
    side = section_side(slug)
    ex = extract(gray, side, find_handles=handles)
    # (not when review found this drawing's handles false: the other half would be chosen only
    # for the false handle)
    if handles and ex.ok and "outline" in ex.flags and not ex.handles and side is None:
        # an outline drawing has two equal halves: if this one's handle could not be
        # followed (its eye flooded, a faint line), the other half's may be
        alt = extract(gray, "left" if ex.mirrored else "right")
        if alt.ok and alt.handles:
            alt.flags.append("other_half")
            ex = alt
    if bbox is not src.bbox:
        ex.flags.insert(0, "figure_snapped")
    return bbox, gray, ex


# Flags that mark a doubtful trace: used to rank a form's drawings against each other.
_DOUBTFUL = frozenset({"symmetry_axis", "weak_axis", "mouth_lowered", "extra_ink",
                       "interior_line_dropped", "other_half"})


def _score(norm: dict[str, object], ex: Extraction) -> tuple[bool, bool, bool, int, float]:
    """Rank of a traced drawing among a form's drawings, best highest:
    1. plausible: at most two handles (more are hatching or a neighbour read as handles) and a
       drawn axis (not one guessed from the silhouette);
    2. a section reaching the axis at its base (a whole profile; a broken fragment can pass this
       too, which is why it does not come first);
    3. traced handles;
    4. fewer doubtful flags;
    5. the taller section."""
    plausible = len(ex.handles) <= 2 and "symmetry_axis" not in ex.flags
    px = norm.get("px_height")
    return (plausible, bool(norm.get("complete_to_axis")), bool(ex.handles),
            -len(_DOUBTFUL.intersection(ex.flags)),
            float(px) if isinstance(px, (int, float)) else 0.0)


def _upsert_manifest(path: Path, results: list[ShapeResult]) -> None:
    rows: dict[str, dict[str, object]] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                rows[d["form_id"]] = d
    for r in results:
        rows[r.form_id] = r.__dict__
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(v, ensure_ascii=False) + "\n" for v in rows.values()),
                    encoding="utf-8")
