"""Smoothing traced sections (shape.smooth) and the smooth-shaded OBJ (shape.revolve): pixel
staircases go, real corners stay exactly where they were traced."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("skimage")

from iaccm.shape.revolve import smooth_body, write_obj  # noqa: E402
from iaccm.shape.smooth import smooth_section  # noqa: E402


def _dist_to_poly(pts: np.ndarray, poly: np.ndarray) -> np.ndarray:
    a, b = poly, np.roll(poly, -1, axis=0)
    ab = b - a
    t = np.clip(((pts[:, None, :] - a[None]) * ab[None]).sum(-1) / ((ab**2).sum(-1) + 1e-12), 0, 1)
    proj = a[None] + t[..., None] * ab[None]
    return np.linalg.norm(pts[:, None, :] - proj, axis=-1).min(1)


def test_box_corners_are_kept_exactly() -> None:
    box = np.array([[0, 0], [60, 0], [60, 200], [50, 200], [50, 10], [0, 10]], float)
    out, corners = smooth_section(box)
    for c in box[1:]:  # every corner off the axis, and where it meets the axis
        assert np.min(np.hypot(*(out - c).T)) < 1e-9, c
    assert all(np.min(np.hypot(*(box - out[i]).T)) < 1e-9 for i in corners)
    assert (out[:, 0] >= 0).all()


def test_staircase_is_smoothed_and_stays_close() -> None:
    # a shallow floor drawn in pixels: rises 1 px every 5 px, then a wall and the axis
    steps = [(0.0, 0.0)]
    for k in range(40):
        steps += [(5.0 * (k + 1), float(k)), (5.0 * (k + 1), float(k + 1))]
    poly = np.array(steps + [(200.0, 60.0), (0.0, 60.0)], float)
    out, corners = smooth_section(poly)
    # the floor is now one even slope (1 in 5), within half a pixel of the staircase's centre
    # line, instead of alternating flat and vertical steps
    floor = out[(out[:, 1] < 39.5) & (out[:, 0] > 0)]
    pairs = zip(floor[:-1], floor[1:], strict=True)
    dense = np.concatenate([np.linspace(a, b, 20) for a, b in pairs])
    inner = dense[(dense[:, 0] > 15) & (dense[:, 0] < 185)]
    assert np.abs(inner[:, 1] - (inner[:, 0] / 5 - 0.5)).max() < 0.6
    assert (np.diff(inner[:, 1]) >= -1e-9).all()  # rises steadily, no zigzag
    assert _dist_to_poly(out, poly).max() < 2.0  # within 2 px of the trace
    assert len(corners) <= 6  # the staircase's 80 turns are not corners


def test_obj_normals_are_outward_and_split_at_corners(tmp_path) -> None:
    sq = [(0.4, 0.0), (0.5, 0.0), (0.5, 1.0), (0.4, 1.0)]
    v, q, n = smooth_body(sq, corners=[0, 1, 2, 3], segments=8)
    assert len(v) == len(n) == 8 * 8  # every corner ring doubled
    radial = np.stack([v[:, 0], v[:, 1]], 1) / np.hypot(v[:, 0], v[:, 1])[:, None]
    outer = np.isclose(np.hypot(v[:, 0], v[:, 1]), 0.5) & (np.abs(n[:, 2]) < 1e-6)
    assert ((radial * n[:, :2]).sum(1)[outer] > 0.99).all()  # outer wall faces out
    write_obj(tmp_path / "m.obj", v, q, normals=n)
    text = (tmp_path / "m.obj").read_text()
    assert text.count("\nvn ") == len(n) and "//" in text
