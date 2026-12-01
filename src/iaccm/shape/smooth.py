"""Traced section → smooth profile that keeps its corners.

A section traced from a raster drawing is a pixel contour: it steps one pixel at a time, and on a
shallow wall (a plate floor) those steps become rings on the revolved model. This module smooths
the contour on the scale of a few drawing-pixels while keeping every real corner (rim edge, foot,
carination, the point where the section meets the axis) exactly where it was traced:

1. resample the contour every pixel;
2. corners = points where the outline turns by more than ``CORNER_DEG`` within ±``CORNER_PX``
   pixels (a pixel staircase never does: over a few pixels its steps average out), plus every
   point where the outline joins or leaves the axis;
3. Gaussian smoothing (σ = ``SIGMA_PX``) of each stretch between corners, never across one;
   corner points do not move and axis points keep r = 0;
4. thin the result where it is straight (Douglas-Peucker, ``TOL_PX``), stretch by stretch, so
   corners survive.

Pure numpy (plus scikit-image's polygon approximation). Units are drawing pixels; the caller
normalises afterwards.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

CORNER_PX = 6
CORNER_DEG = 35.0
SIGMA_PX = 4.0
TOL_PX = 0.25


def _resample(p: np.ndarray, axis: np.ndarray, step: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """Closed polyline → points every ``step`` along it, plus an on-axis flag per point (a point
    is on the axis if it lies on a segment whose ends are both on it, or is such an end)."""
    import numpy as np

    out: list[tuple[float, float]] = []
    flags: list[bool] = []
    n = len(p)
    carry = 0.0
    for i in range(n):
        a, b = p[i], p[(i + 1) % n]
        seg_axis = bool(axis[i] and axis[(i + 1) % n])
        length = float(np.hypot(*(b - a)))
        t = carry
        if t == 0.0:
            out.append((float(a[0]), float(a[1])))
            flags.append(bool(axis[i]))
            t = step
        while t < length:
            f = t / length
            out.append((float(a[0] + (b[0] - a[0]) * f), float(a[1] + (b[1] - a[1]) * f)))
            flags.append(seg_axis)
            t += step
        carry = t - length
    return np.asarray(out, float), np.asarray(flags, bool)


def _corners(p: np.ndarray, w: int = CORNER_PX, deg: float = CORNER_DEG) -> list[int]:
    """Indices where the closed outline turns by more than ``deg`` over ±``w`` points (the
    sharpest point of each turn)."""
    import numpy as np

    n = len(p)
    if n < 4 * w:
        return []
    u = p - np.roll(p, w, axis=0)
    v = np.roll(p, -w, axis=0) - p
    cos = (u * v).sum(1) / (np.linalg.norm(u, axis=1) * np.linalg.norm(v, axis=1) + 1e-12)
    limit = np.cos(np.radians(deg))
    out = []
    for i in np.nonzero(cos < limit)[0]:
        window = cos[[(i + j) % n for j in range(-w, w + 1)]]
        # the sharpest point of the turn; ties go to the first
        if cos[i] == window.min() and int(np.argmin(window)) == w:
            out.append(int(i))
    return out


def _smooth(p: np.ndarray, on_axis: np.ndarray, fixed: set[int], sigma: float) -> np.ndarray:
    """Gaussian smoothing along the closed outline that never reaches across a fixed point."""
    import numpy as np

    n = len(p)
    k = max(1, int(np.ceil(3 * sigma)))
    w = np.exp(-(np.arange(k + 1) ** 2) / (2 * sigma * sigma))
    out = p.copy()
    for i in range(n):
        if i in fixed:
            continue
        acc = p[i] * w[0]
        tot = w[0]
        for d in (1, -1):
            for j in range(1, k + 1):
                m = (i + d * j) % n
                acc = acc + p[m] * w[j]
                tot += w[j]
                if m in fixed:  # a corner ends the stretch
                    break
        out[i] = acc / tot
        if on_axis[i]:
            out[i, 0] = 0.0
    out[:, 0] = np.clip(out[:, 0], 0.0, None)
    return out


def smooth_section(rz: np.ndarray, axis_eps: float = 1e-9) -> tuple[np.ndarray, list[int]]:
    """``rz``: closed (r, z) outline in drawing pixels, r = 0 on the axis. Returns the smoothed,
    thinned outline and the indices of its corner points (in the returned array)."""
    import numpy as np
    from skimage.measure import approximate_polygon

    rz = np.asarray(rz, float)
    pts, on_axis = _resample(rz, rz[:, 0] <= axis_eps)
    n = len(pts)
    fixed = set(_corners(pts))
    for i in range(n):  # where the outline joins or leaves the axis
        if on_axis[i] != on_axis[(i + 1) % n]:
            fixed.add(i if on_axis[i] else (i + 1) % n)
    sm = _smooth(pts, on_axis, fixed, SIGMA_PX)
    anchors = sorted(fixed) or [0]
    out: list[np.ndarray] = []
    corners: list[int] = []
    for c, start in enumerate(anchors):
        end = anchors[c + 1] if c + 1 < len(anchors) else anchors[0] + n
        idx = np.arange(start, end + 1) % n
        piece = approximate_polygon(sm[idx], tolerance=TOL_PX)  # keeps both ends
        if start in fixed:
            corners.append(len(out))
        out.extend(piece[:-1])  # the end is the next stretch's start
    return np.asarray(out, float), corners
