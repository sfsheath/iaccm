"""Drawing crop → half-section polygon (pixel coordinates).

Assumes the publishing convention for wheel-made pottery: a vertical axis, the section (filled
or as a single line) on one side, an exterior view on the other. Steps:

1. ink mask (Otsu), keep the drawing nearest the crop centre (crops often hold neighbours);
2. axis = the sharpest, longest thin vertical stroke;
3. section side = the side with more filled ink (mirror so it is on the left);
4. drop long thin horizontal lines (rim/level lines drawn across the interior), then flood the
   interior cavity from a seed beside the axis, closing the mouth with a horizontal line that is
   lowered until the flood stops leaking (handles or a lip can stand above the rim);
5. wall = ink within a thickness band of the cavity (strips handles and other exterior ink);
   section = the largest closed region of that wall → its contour is the polygon.

Every heuristic that can misfire raises a flag (``FLAGS``) rather than failing silently.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

FLAGS = {
    "figure_snapped": "crop snapped to the embedded figure image under the catalogue's drawing box",
    "mirrored": "section drawn right of the axis; mirrored before extraction",
    "outline": "wall drawn as a single line (no filled section); thickness is the line width",
    "mouth_lowered": "mouth line had to be lowered to stop a leak; rim tip may be clipped",
    "level_line_crossed": "a short line drawn across the interior (neck/shoulder join) was crossed "
    "to reach the neck and rim above it",
    "interior_line_dropped": "a line drawn across the interior (rim edge, level line) was not "
    "taken as wall",
    "rim_extended": "filled rim reaching beyond the usual wall band (a broad flange) kept",
    "handle_removed": "a handle joined to the wall was cut away from the body (beside its eye)",
    "handles_modelled": "handles traced from the drawing and added as tubes on opposite sides",
    "hairlines_removed": "thin strokes joined to the filled section (stamps, tool marks) dropped",
    "extra_ink": "much ink outside the wall band (handle, decoration, neighbour) was discarded",
    "open_base": "section does not reach the axis at the bottom (fragment or open toe)",
    "weak_axis": "axis stroke is short or faint; position may be off",
    "symmetry_axis": "no clear axis stroke; axis placed on the silhouette's mirror line",
    "deskewed": "crop rotated to make the axis vertical (skewed scan)",
    "best_drawing": "the form has several drawings; each was traced and the best profile kept",
    "drawing_pinned": "the drawing to model was chosen in review (shapes.yaml `drawing:`)",
    "other_half": "outline drawing: the other half was traced, as its handle could be followed",
    "handles_dropped": "handles judged false in review (shapes.yaml no_handles): none traced",
}


@dataclass
class Extraction:
    ok: bool
    reason: str = ""
    axis_x: int = 0  # in the ORIGINAL (unmirrored) crop
    mirrored: bool = False
    method: str = ""
    polygon_px: np.ndarray | None = None  # (x, y) in the original crop, closed, first != last
    cavity: np.ndarray | None = None  # bool masks in the original crop, for QA overlays
    section: np.ndarray | None = None
    flags: list[str] = field(default_factory=list)
    skew_deg: float = 0.0  # rotation applied to straighten the axis (scanned plates)
    gray: np.ndarray | None = None  # the (deskewed) crop the coordinates refer to
    # handles: {"path": (x, y) centreline px, "thickness": px in the drawing plane, "width": px
    # across it, "width_measured": bool}; modelled as two tubes on opposite sides
    handles: list[dict[str, object]] = field(default_factory=list)


def _disk(r: int) -> np.ndarray:
    import numpy as np

    y, x = np.ogrid[-r : r + 1, -r : r + 1]
    return x * x + y * y <= r * r


def _main_drawing(ink: np.ndarray) -> np.ndarray:
    """The ink component (after a small dilation) that is large and near the crop centre."""
    import numpy as np
    from scipy import ndimage as ndi

    lab, n = ndi.label(ndi.binary_dilation(ink, structure=_disk(4)))
    if n == 0:
        return ink
    h, w = ink.shape
    idx = np.arange(1, n + 1)
    counts = ndi.sum(ink, lab, idx)
    cy, cx = np.array(ndi.center_of_mass(ink, lab, idx)).T
    d = np.hypot((cy - h / 2) / h, (cx - w / 2) / w)
    k = int(idx[np.argmax(counts / (1 + 4 * d))])
    return ink & (lab == k)


def _axis(thin: np.ndarray, rows: tuple[int, int]) -> tuple[int, float]:
    """Column of the best long vertical thin stroke, and its vertical coverage (0-1).

    Sharpness (a 3-column count above its neighbourhood) is weighted by how evenly the drawing's
    ink falls either side of it, so a frame line or a straight wall at the edge loses to the axis
    of a whole-vessel drawing, while a half-drawing (axis at its edge) still finds its axis."""
    import numpy as np

    y0, y1 = rows
    span = max(1, y1 - y0)
    col = thin[y0:y1].sum(0).astype(float)
    c3 = np.convolve(col, np.ones(3), mode="same")
    total = np.cumsum(col)
    best, best_x = -1.0, 0
    for x in range(8, len(c3) - 8):
        local = np.concatenate([c3[max(0, x - 15) : x - 4], c3[x + 5 : x + 16]])
        sharp = c3[x] - (np.median(local) if local.size else 0.0)
        lft, rgt = total[x - 3], total[-1] - total[min(len(total) - 1, x + 3)]
        balance = min(lft, rgt) / max(lft, rgt, 1.0)
        score = sharp * (0.3 + balance)
        if score > best:
            best, best_x = score, x
    win = thin[y0:y1, max(0, best_x - 1) : best_x + 2].any(1)
    return best_x, float(win.sum()) / span


def _deskew(g: np.ndarray, light: np.ndarray) -> tuple[np.ndarray, float]:
    """Rotate so near-vertical straight strokes (axis, frame, page edge of a skewed scan) are
    vertical. Hough on vertical runs only, so curved walls do not vote."""
    import numpy as np
    from scipy import ndimage as ndi
    from skimage.transform import hough_line, hough_line_peaks, rotate

    vert = ndi.binary_opening(light, structure=np.ones((25, 1), bool))
    if vert.sum() < 50:
        return g, 0.0
    angles = np.deg2rad(np.linspace(-4, 4, 81))
    h, th, d = hough_line(vert, theta=angles)
    votes, peak_th, _ = hough_line_peaks(h, th, d, num_peaks=1)
    ys = np.nonzero(light.any(1))[0]
    if not len(peak_th) or votes[0] < 0.3 * (ys.max() - ys.min() + 1):
        return g, 0.0
    deg = float(np.rad2deg(peak_th[0]))
    if abs(deg) < 0.15:
        return g, 0.0
    return rotate(g, deg, resize=False, cval=1.0, order=1), deg


def _symmetry_axis(main: np.ndarray) -> int | None:
    """Axis from the outer silhouette's mirror symmetry (whole-vessel drawings): the median
    midpoint of the leftmost and rightmost ink per row, over rows near full width (robust to
    handles on one side)."""
    import numpy as np

    rows = np.nonzero(main.any(1))[0]
    if rows.size < 20:
        return None
    lft = np.array([np.argmax(main[y]) for y in rows])
    rgt = np.array([main.shape[1] - 1 - np.argmax(main[y, ::-1]) for y in rows])
    width = rgt - lft
    keep = width > 0.3 * width.max()
    return int(np.median((lft[keep] + rgt[keep]) / 2)) if keep.sum() >= 10 else None


def _masks(g: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(ink, light): ink at Otsu, light halfway to the paper tone (faint axes, scanned lines)."""
    import numpy as np
    from skimage.filters import threshold_otsu
    from skimage.morphology import remove_small_objects

    t = min(threshold_otsu(g), 0.75)
    paper = float(np.median(g))
    ink = remove_small_objects(g < t, 12)
    light = remove_small_objects(g < (t + paper) / 2, 12) | ink
    return ink, light


def _longest_path(skel: np.ndarray) -> np.ndarray:
    """(row, col) pixels of the longest geodesic path through a skeleton (two BFS passes)."""
    from collections import deque

    import numpy as np

    pts = {(int(r), int(c)) for r, c in zip(*np.nonzero(skel), strict=True)}
    if not pts:
        return np.zeros((0, 2), int)

    Px = tuple[int, int]

    def bfs(start: Px) -> tuple[Px, dict[Px, Px]]:
        prev: dict[Px, Px] = {start: start}
        q, last = deque([start]), start
        while q:
            p = q.popleft()
            last = p
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    n = (p[0] + dr, p[1] + dc)
                    if n in pts and n not in prev:
                        prev[n] = p
                        q.append(n)
        return last, prev

    a, _ = bfs(next(iter(pts)))
    b, prev = bfs(a)
    path = [b]
    while path[-1] != a:
        path.append(prev[path[-1]])
    return np.array(path)


def _handle(
    eye: np.ndarray, side_ink: np.ndarray, section: np.ndarray, ink_side: np.ndarray, radius: int
) -> dict[str, object] | None:
    """A handle beside ``eye``: its centreline from wall to wall, in-plane thickness, and width
    across the plane — from the separately drawn handle cross-section (a small oval beside it)
    when there is one, else a round-ish default."""
    import numpy as np
    from scipy import ndimage as ndi
    from skimage.morphology import skeletonize

    ey, ex_ = np.nonzero(eye)
    ew, eh = ex_.max() - ex_.min() + 1, ey.max() - ey.min() + 1
    near_body = ndi.binary_dilation(section, structure=_disk(radius + 2))
    cand = side_ink & ~near_body
    box = np.zeros_like(cand)
    box[max(0, ey.min() - eh) : ey.max() + eh + 1, max(0, int(ex_.min() - 0.8 * ew)) :] = True
    cand &= box
    lab, n = ndi.label(cand)
    if n == 0:
        return None
    touch = np.unique(lab[ndi.binary_dilation(eye, structure=_disk(radius + 3)) & (lab > 0)])
    body = np.isin(lab, touch[touch > 0])
    body = ndi.binary_fill_holes(ndi.binary_closing(body, structure=_disk(2)))
    if body.sum() < 60:
        return None
    path = _longest_path(skeletonize(body))
    if len(path) < 8:
        return None
    dt = ndi.distance_transform_edt(body)
    thick = 2.0 * float(np.median(dt[path[:, 0], path[:, 1]])) + 1.0
    # run both ends into the wall, so the tube joins the body
    sy, sx = np.nonzero(section)
    ends = []
    for end in (path[0], path[-1]):
        d = np.hypot(sy - end[0], sx - end[1])
        i = int(np.argmin(d))
        ends.append((sy[i], sx[i]) if d[i] < 4 * thick else None)
    pts = path.astype(float)
    if ends[0] is not None:
        pts = np.vstack([np.array(ends[0], float), pts])
    if ends[1] is not None:
        pts = np.vstack([pts, np.array(ends[1], float)])
    # resample evenly (~2 thicknesses apart, 12-40 points) and smooth
    seg = np.hypot(*np.diff(pts, axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    k = int(np.clip(s[-1] / max(thick, 1.0) * 1.5, 12, 40))
    t = np.linspace(0, s[-1], k)
    pts = np.stack([np.interp(t, s, pts[:, 0]), np.interp(t, s, pts[:, 1])], axis=1)
    pts[1:-1] = (pts[:-2] + 2 * pts[1:-1] + pts[2:]) / 4
    # the handle's cross-section, drawn beside it: a small compact blob, left of the handle
    width, measured = 1.25 * thick, False
    by, bx = np.nonzero(body)
    lab2, n2 = ndi.label(ink_side & ~ndi.binary_dilation(body | section, structure=_disk(3)))
    best = None
    for j, sl in enumerate(ndi.find_objects(lab2), start=1):
        if sl is None:
            continue
        comp = lab2[sl] == j
        h_, w_ = comp.shape
        area = comp.sum()
        if not (0.15 * thick**2 <= area <= 8 * thick**2) or area < 0.55 * h_ * w_:
            continue
        if max(h_, w_) > 4 * min(h_, w_) or (sl[1].stop > bx.min()):
            continue  # too elongated, or not left of the handle
        cy = (sl[0].start + sl[0].stop) / 2
        if not (by.min() - (by.max() - by.min()) <= cy <= by.max() + (by.max() - by.min())):
            continue
        dist = bx.min() - sl[1].stop
        if best is None or dist < best[0]:
            best = (dist, h_, w_)
    if best is not None:
        _, h_, w_ = best
        ratio = float(np.clip(max(h_, w_) / max(1, min(h_, w_)), 1.0, 3.5))
        width, measured = thick * ratio, True
    xy = np.stack([pts[:, 1], pts[:, 0]], axis=1)  # (x, y)
    return {"path": xy, "thickness": thick, "width": width, "width_measured": measured}


def _join_above(
    cavity: np.ndarray, barrier: np.ndarray, y_mouth: int, xr: int, radius: int,
    filled: np.ndarray,
) -> tuple[np.ndarray, bool]:
    """Join interior that a short line drawn across it cut off. A line across the neck where it
    meets the shoulder (too short for the horizontal-line filter) stops the flood: the body is
    found, the neck and rim above it are not. A closed region of the interior directly above the
    cavity, beside the axis, separated from it by no more than a thin stroke, and not leaking to
    the outside, is interior too — unless the stroke between them is filled ink: that is a wall
    (the closed top of a flask), not a line drawn across the interior. Repeated, for more than
    one such line."""
    import numpy as np
    from scipy import ndimage as ndi

    free = np.zeros_like(barrier)
    free[y_mouth + 1 :] = ~barrier[y_mouth + 1 :]  # the mouth stays closed at the rim, as above
    lab, _ = ndi.label(free)
    crossed = False
    for _ in range(4):
        rows = np.nonzero(cavity.any(1))[0]
        top = int(rows.min())
        joined = False
        for dx in (4, 8, 14):
            x = xr - dx
            if x < 1:
                break
            col = np.nonzero(free[:top, x])[0]
            if col.size == 0:
                continue
            yb = int(col.max())  # the lowest free pixel above the cavity in this column
            if top - yb > 2 * radius + 8:
                continue  # more than a thin stroke between them
            reg = lab == lab[yb, x]
            if reg[:, 0].any() or reg[-1].any() or reg.sum() < 50 or (reg & cavity).any():
                continue  # leaks to the outside, too small, or already interior
            bridge = np.zeros_like(cavity)
            for c in np.nonzero(reg.any(0) & cavity.any(0))[0]:  # the stroke itself
                y1 = int(np.nonzero(reg[:, c])[0].max())
                y2 = int(np.nonzero(cavity[:, c])[0].min())
                if y1 < y2:
                    bridge[y1:y2, c] = True
            x0 = max(0, xr - 24)  # beside the axis, where a line across the interior runs
            near_axis = bridge[:, x0:]
            if (near_axis & filled[:, x0:]).sum() > 0.2 * max(1, int(near_axis.sum())):
                continue  # a filled wall, not a hairline: the interior really ends here
            cavity, joined, crossed = cavity | reg | bridge, True, True
            break
        if not joined:
            break
    return cavity, crossed


def extract(
    gray: np.ndarray, section_side: str | None = None, find_handles: bool = True
) -> Extraction:
    """Extract the half-section from a grayscale crop (float 0-1 or uint8, ink dark).

    ``section_side`` ("left"/"right") fixes the side when a source always draws it the same way
    (sources/<slug>/shapes.yaml); None decides from the drawing. ``find_handles=False`` (review
    found this drawing's handles false: shapes.yaml no_handles) leaves every hole as it is."""
    import numpy as np
    from scipy import ndimage as ndi
    from skimage import measure

    g = np.asarray(gray, dtype=float)
    if g.max() > 1.5:
        g = g / 255.0
    flags: list[str] = []
    ink, light = _masks(g)
    region = ndi.binary_dilation(_main_drawing(light), structure=_disk(6))
    g, skew = _deskew(g, light & region)
    if skew:
        ink, light = _masks(g)
    main = _main_drawing(light)
    if main.sum() < 200:
        return Extraction(False, "no drawing found")
    dark = ink & main
    ys, xs = np.nonzero(main)
    rows = (int(ys.min()), int(ys.max()) + 1)

    solid = ndi.binary_opening(dark, structure=_disk(3))  # filled areas only
    thin = main & ~ndi.binary_dilation(solid, iterations=1)
    axis, cover = _axis(thin, rows)
    if cover < 0.5:  # faint or dotted axis: fall back on the silhouette's symmetry
        sym = _symmetry_axis(main)
        if sym is not None and abs(sym - axis) > 6:
            axis = sym
            cover = float(thin[rows[0] : rows[1], max(0, sym - 2) : sym + 3].any(1).mean())
            flags.append("symmetry_axis")
            cover = max(cover, 0.5)
    if cover < 0.25:
        return Extraction(False, f"no axis (best stroke covers {cover:.0%})")
    if cover < 0.5:
        flags.append("weak_axis")

    # section side: more filled ink, counting only wall-like fills — a broad shaded exterior
    # (stippled/grey half of a decorated beaker) is far thicker than any wall
    lab_s, n_s = ndi.label(solid)
    walls = solid.copy()
    if n_s:
        dt_s = ndi.distance_transform_edt(solid)
        deep = ndi.maximum(dt_s, lab_s, range(1, n_s + 1))
        too_thick = 1 + np.nonzero(np.asarray(deep) > max(8.0, 0.05 * (rows[1] - rows[0])))[0]
        walls &= ~np.isin(lab_s, too_thick)
    left, right = walls[:, :axis].sum(), walls[:, axis + 1 :].sum()
    mirrored = section_side == "right" if section_side else bool(right > 1.2 * left)
    W = main.shape[1]
    if mirrored:
        flags.append("mirrored")
        main, solid, thin = main[:, ::-1], solid[:, ::-1], thin[:, ::-1]
        ax = W - 1 - axis
    else:
        ax = axis
    xr = max(1, ax - 3)  # section region: columns [0, xr)

    horiz = ndi.binary_opening(thin, structure=np.ones((1, 31), bool))
    # without long thin horizontals (rim/level lines drawn across the interior). Keeping them as
    # a fallback was tried and closed plates off at the rim line: not done.
    cavity, y_mouth, radius = None, 0, 0
    for keep_level_lines in (False,):
        wall_ink = (main if keep_level_lines else main & ~horiz)[:, :xr]
        if wall_ink.sum() < 50:
            return Extraction(False, "nothing on the section side of the axis", axis_x=axis)
        wy = np.nonzero(wall_ink.any(1))[0]
        ytop, ybot = int(wy.min()), int(wy.max())
        y_mouth = ytop
        for radius in (2, 3, 4, 6, 9, 12):  # widen the barrier until broken lines hold
            barrier = ndi.binary_dilation(wall_ink, structure=_disk(radius))
            # snap floors that stop just short of the axis (common at restored/dashed centres)
            lower = ytop + int(0.6 * (ybot - ytop))
            for y in range(lower, ybot + 1):
                hit = np.nonzero(barrier[y, max(0, xr - 12) : xr])[0]
                if hit.size:
                    barrier[y, max(0, xr - 12) + hit[-1] : xr] = True
            y_mouth = ytop
            while y_mouth < ybot - 8:
                free = ~barrier[y_mouth + 1 : ybot + 1]
                lab, _ = ndi.label(free)
                seed_lab = 0
                for dx in (4, 8, 14, 22):
                    x = xr - dx
                    if x < 1:
                        break
                    ok = np.nonzero(free[:, x])[0]
                    if ok.size >= 4:
                        seed_lab = int(lab[ok[min(len(ok) - 1, len(ok) // 4)], x])
                        break
                if seed_lab:
                    reg = lab == seed_lab
                    leak = reg[:, 0].any() or reg[-1].any() or reg.sum() > 0.9 * reg.size
                    if not leak and reg.sum() >= 50:
                        cavity = np.zeros_like(wall_ink)
                        cavity[y_mouth + 1 : ybot + 1] = reg
                        break
                y_mouth += 2
            if cavity is not None:
                break
        if cavity is not None:
            break
    if cavity is None:
        return Extraction(False, "interior could not be closed (leaks)", axis_x=axis,
                          mirrored=mirrored)
    if y_mouth - ytop > 6:
        flags.append("mouth_lowered")
    cavity, crossed = _join_above(cavity, barrier, y_mouth, xr, radius, solid[:, :xr])
    # the mirror case: a line drawn across the mouth stopped the flood in the thin band above
    # it, and the bowl itself, below the line, was left out. Only when the interior found is a
    # sliver of the vessel's height (a footed bowl's foot-ring space is never joined: its floor
    # is a real wall, and the interior above it is not a sliver)
    cav_rows = np.nonzero(cavity.any(1))[0]
    if cav_rows.max() - cav_rows.min() < 0.35 * (ybot - ytop):
        flipped, joined_below = _join_above(cavity[::-1], barrier[::-1], -1, xr, radius,
                                            solid[::-1, :xr])
        if joined_below:
            cavity = flipped[::-1].copy()
            crossed = True
    if crossed:
        flags.append("level_line_crossed")

    # wall thickness band: twice the deepest point of the filled section touching the cavity,
    # else a thin-line default
    near = ndi.binary_dilation(cavity, iterations=radius + 2)
    sol_lab, _ = ndi.label(solid[:, :xr])
    touching = np.unique(sol_lab[near & (sol_lab > 0)])
    comp = np.isin(sol_lab, touching) if touching.size else np.zeros_like(cavity)
    d_cav = ndi.distance_transform_edt(~cavity)  # distance from the interior
    cav_bottom = int(np.nonzero(cavity.any(1))[0].max())
    # handles: a filled handle joined to the wall encloses a hole (the handle's eye). Beside
    # each hole, everything farther from the interior than the hole's near edge is handle.
    # the eye is enclosed by the handle and the wall, filled or drawn as a single line
    lines = ndi.binary_closing(wall_ink, structure=_disk(2))
    base = comp | lines | cavity | ((d_cav > 0) & (d_cav <= radius + 1.5))
    # seal hairline gaps at the attachments; a strong closing also fills a slit eye (a narrow
    # handle drawn close to the neck, at low resolution: DICOCER), so a light closing's holes are
    # added where the strong one found none
    strong = ndi.binary_closing(base, structure=_disk(5))
    found = ndi.binary_fill_holes(strong) & ~strong
    light = ndi.binary_closing(base, structure=_disk(1))
    slits, ns = ndi.label(ndi.binary_fill_holes(light) & ~light)
    for k in range(1, ns + 1):
        slit = slits == k
        sy, sx = np.nonzero(slit)
        h_slit = sy.max() - sy.min() + 1
        tall = h_slit >= 2 * (sx.max() - sx.min() + 1)  # a slit, not a gap
        sized = h_slit >= 0.04 * (ybot - ytop)  # a handle's eye, not a hole in decoration
        upper = sy.mean() < ytop + 0.4 * (ybot - ytop)  # beside the neck or upper body
        if tall and sized and upper and not (slit & ndi.binary_dilation(found, iterations=3)).any():
            found |= slit
    holes, nh = ndi.label(found)
    # the interior without narrow strips: in an outline drawing (no section) a handle is drawn as
    # a hollow band that opens into the body, so the flood also fills the band around the eye
    band_r = max(3, int(0.012 * (ybot - ytop)))
    core = ndi.binary_opening(cavity, structure=_disk(band_r))
    # drawn in outline (no filled section): the band the flood fills around an eye is not interior
    lined = solid[:, :xr].sum() < 0.4 * max(1, int(wall_ink.sum()))
    handle = np.zeros_like(cavity)
    eyes: list[np.ndarray] = []  # each handle's eye (the hole between handle and wall)
    side_ink = wall_ink.copy()  # section-side ink before the handles are cut away
    for k in range(1, nh + 1 if find_handles else 1):
        hole = holes == k
        if hole.sum() < 30:
            continue
        hy, hx = np.nonzero(hole)
        cy = float(hy.mean())
        if cy > ytop + 0.6 * (ybot - ytop) or cy > cav_bottom:
            continue  # handles sit on the upper body, beside the interior
        # outside the wall, row by row: an amphora's handle comes down onto the shoulder, which
        # is wider than the neck, so over its lowest rows the interior reaches past the eye —
        # the eye must lie outside the interior on most of its rows, not on all of them
        outside = inside = 0
        for y in range(int(hy.min()), int(hy.max()) + 1):
            row_cav = np.nonzero(core[y])[0]
            if row_cav.size == 0:  # a neck narrower than a handle band: the interior itself
                row_cav = np.nonzero(cavity[y])[0]
            row_eye = hx[hy == y]
            if row_cav.size == 0 or row_eye.size == 0:
                continue
            if np.median(row_eye) < row_cav.min():
                outside += 1
            else:
                inside += 1
        if outside == 0 or outside < 2 * inside:
            continue  # not outside the wall
        # above and below the eye only the handle's own arcs: a quarter of the eye's height (a
        # handle often joins just under the rim and on the shoulder; a wider cut takes the lip
        # and the shoulder wall with it)
        m = max(radius + 6, (hy.max() - hy.min()) // 4)
        rows_ = slice(max(0, hy.min() - m), hy.max() + m + 1)
        cut = np.zeros_like(cavity)
        cut[rows_] = True
        if lined:
            band = cavity & ~core & cut & (np.arange(cavity.shape[1])[None, :] < hx.max())
            if band.any():  # the handle's hollow band, flooded from the body: not interior
                cavity &= ~band
                d_cav = ndi.distance_transform_edt(~cavity)
        handle |= cut & (d_cav > d_cav[hole].min()) & (comp | wall_ink)
        eyes.append(hole)
    if handle.any():
        flags.append("handle_removed")
        comp &= ~handle
        wall_ink = wall_ink & ~handle
    upper = comp.copy()
    upper[cav_bottom + 1 :] = False  # toes/feet are added separately below
    if upper.any():
        dt = ndi.distance_transform_edt(comp)
        band = int(min(2 * dt[upper].max() + radius + 4, 0.3 * (ybot - ytop) + 5))
    else:
        band = radius + 6
    shell = (d_cav > 0) & (d_cav <= band)
    ring = (d_cav > 0) & (d_cav <= radius + 1.5)
    wall = (ndi.binary_closing(wall_ink, structure=_disk(2)) & shell) | ring
    # filled parts BELOW the interior (toes, feet, solid bases) belong to the vessel however far
    # they reach; beside the interior, distance from it is what separates a handle from the wall
    below = comp.copy()
    below[: cav_bottom + 1] = False
    wall |= below
    # a filled rim can reach far from the interior (a broad flange): filled ink joined to the
    # section in the rim zone belongs to the vessel however far it reaches, like toes below
    cav_top = int(np.nonzero(cavity.any(1))[0].min())
    rim = comp.copy()
    rim[cav_top + int(0.15 * (cav_bottom - cav_top)) + 1 :] = False
    if eyes:  # never a handle's arc: nothing near a handle or its eye is rim
        near_handle = handle.copy()
        for e in eyes:
            near_handle |= e
        rim &= ~ndi.binary_dilation(near_handle, iterations=band)
    if (rim & ~wall).sum() > 20:
        flags.append("rim_extended")
    wall |= rim
    # a line drawn across the interior (the rim's inner edge, a level line) has interior just
    # above and just below it: it is a drawing convention, not clay
    k = radius + 10  # lines up to ~20 px thick; real wall never has interior on both sides
    up, down = np.zeros_like(cavity), np.zeros_like(cavity)
    for sh in range(1, k + 1):
        up[sh:] |= cavity[:-sh]
        down[:-sh] |= cavity[sh:]
    across = wall & up & down
    # in a filled section, a thin pen line at the top of the interior with interior below it is
    # the same convention (the line across the mouth at the rim's inner edge): the rim itself is
    # filled ink, the line is not
    if (solid[:, :xr] & wall).sum() > 0.4 * max(1, int(wall.sum())):
        pen = wall & ~ndi.binary_dilation(solid[:, :xr], iterations=2)
        pen[cav_top + 2 * k :] = False
        across |= pen & down
    if across.sum() > 20:
        flags.append("interior_line_dropped")
        wall &= ~across
        cavity = cavity | across
    section = ndi.binary_fill_holes(wall & ~cavity)
    section[: y_mouth + 1] = False
    lab, n = ndi.label(section)
    if n == 0:
        return Extraction(False, "no wall around the interior", axis_x=axis, mirrored=mirrored)
    section = lab == (1 + int(np.argmax(ndi.sum(section, lab, range(1, n + 1)))))
    # second pass for solid toes/feet that touch the wall but not the interior (thin-line wall
    # ending in a filled toe, as in many amphora drawings)
    touch = np.unique(sol_lab[ndi.binary_dilation(section, iterations=radius + 2) & (sol_lab > 0)])
    if touch.size:
        extra = np.isin(sol_lab, touch)
        extra[: cav_bottom + 1] = False
        extra &= ~handle
        if extra.any():
            joined = ndi.binary_closing(section | extra, structure=_disk(radius + 2))
            joined = ndi.binary_fill_holes(joined) & ~cavity
            lab, n = ndi.label(joined)
            section = lab == (1 + int(np.argmax(ndi.sum(joined, lab, range(1, n + 1)))))

    # a filled section: strip thin strokes joined to it (stamp outlines, rouletting and tool
    # marks drawn on the floor, hairlines) — real walls are far thicker than a pen line
    if (solid[:, :xr] & section).sum() > 0.4 * section.sum():
        opened = ndi.binary_opening(section, structure=_disk(3))
        lab, n = ndi.label(opened)
        if n:
            biggest = lab == (1 + int(np.argmax(ndi.sum(opened, lab, range(1, n + 1)))))
            if biggest.sum() > 0.8 * section.sum():
                # a thin stroke that runs up to the rim zone over a good part of the vessel's
                # height is wall drawn in a finer line (a neck in outline above a body in
                # solid), not a hairline: keep it. Lines on a floor never reach the rim zone.
                thin_parts, m = ndi.label(section & ~biggest)
                tall, rim_zone = 0.1 * (ybot - ytop), ytop + 0.1 * (ybot - ytop)
                for k, sl in enumerate(ndi.find_objects(thin_parts), 1):
                    if (sl is not None and sl[0].stop - sl[0].start > tall
                            and sl[0].start <= rim_zone and sl[1].stop < xr - 6):  # not on axis
                        biggest |= thin_parts == k
                if biggest.sum() < 0.98 * section.sum():
                    flags.append("hairlines_removed")
                section = ndi.binary_fill_holes(biggest)
    outside = (wall_ink & ~ndi.binary_dilation(section, iterations=3)).sum()
    if outside > 0.5 * section.sum():
        flags.append("extra_ink")
    method = "section" if (solid[:, :xr] & section).sum() > 0.4 * section.sum() else "outline"
    if method == "outline":
        flags.append("outline")
    sy, sx = np.nonzero(section)
    bottom = sy >= sy.max() - max(3, 0.05 * (sy.max() - sy.min()))
    if not (sx[bottom] >= xr - 6).any():
        flags.append("open_base")

    ink_side = (ink[:, ::-1] if mirrored else ink)[:, :xr]
    handles = [h for h in (_handle(e, side_ink, section, ink_side, radius) for e in eyes) if h]

    padded = np.pad(section, 1)
    contours = measure.find_contours(padded.astype(float), 0.5)
    c = max(contours, key=len) - 1  # (row, col), undo pad
    # keep the full contour: it is smoothed later, corner by corner (shape.smooth); thinning it
    # here would lock the pixel staircase into the profile
    c = measure.approximate_polygon(c, tolerance=0.05)[:-1]
    poly = np.stack([c[:, 1], c[:, 0]], axis=1)  # (x, y)

    full_sec = np.zeros(main.shape, bool)
    full_sec[:, :xr] = section
    full_cav = np.zeros(main.shape, bool)
    full_cav[:, :xr] = cavity
    if mirrored:
        poly[:, 0] = W - 1 - poly[:, 0]
        full_sec, full_cav = full_sec[:, ::-1], full_cav[:, ::-1]
        for hd in handles:
            hp = np.asarray(hd["path"])
            hp[:, 0] = W - 1 - hp[:, 0]
            hd["path"] = hp
    if handles:
        flags.append("handles_modelled")
    if skew:
        flags.append("deskewed")
    return Extraction(True, "", axis, mirrored, method, poly, full_cav, full_sec, flags,
                      skew_deg=skew, gray=g, handles=handles)


def normalise(ex: Extraction) -> dict[str, object]:
    """Pixel polygon → smoothed, scale-independent (r, z) polygon (height = 1), its corner
    points, and summary metrics. Smoothing keeps corners (``shape.smooth``)."""
    import numpy as np

    from .smooth import smooth_section

    assert ex.polygon_px is not None
    p = ex.polygon_px.astype(float)
    r = np.abs(p[:, 0] - ex.axis_x)
    r = np.where(r < 2.5, 0.0, r)  # snap the axis-side edge onto the axis
    y = p[:, 1]
    rz = np.stack([r, y.max() - y], axis=1)  # drawing pixels, z up
    area = 0.5 * np.sum(rz[:, 0] * np.roll(rz[:, 1], -1) - np.roll(rz[:, 0], -1) * rz[:, 1])
    if area < 0:
        rz = rz[::-1]  # counter-clockwise
    rz, corners = smooth_section(rz)
    z0 = float(rz[:, 1].min())
    h = max(float(rz[:, 1].max()) - z0, 1.0)
    pts = np.stack([rz[:, 0] / h, (rz[:, 1] - z0) / h], axis=1)
    top = pts[:, 1] >= 0.97
    handles = []
    for hd in ex.handles:
        hp = np.asarray(hd["path"], float)
        handles.append({
            "path": [(round(float(abs(x - ex.axis_x) / h), 5),
                      round(float((y.max() - yy - z0) / h), 5)) for x, yy in hp],
            "thickness": round(float(hd["thickness"]) / h, 5),  # type: ignore[arg-type]
            "width": round(float(hd["width"]) / h, 5),  # type: ignore[arg-type]
            "width_measured": bool(hd["width_measured"]),
        })
    return {
        "handles": handles,
        "polygon": [(round(float(a), 5), round(float(b), 5)) for a, b in pts],
        "corners": corners,
        "rim_radius": round(float(pts[top, 0].max()), 5),
        "max_radius": round(float(pts[:, 0].max()), 5),
        "aspect": round(float(2 * pts[:, 0].max()), 5),
        "complete_to_axis": "open_base" not in ex.flags,
        "px_height": int(h),
    }
