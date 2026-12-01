"""Profile → mesh: spin the closed (r, z) half-section about the z axis.

Pure numpy, no mesh library. A closed section polygon revolves to a closed solid (genus-1 surface,
pinched where the section touches the axis), so the walls have real thickness.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

    from .models import Handle


def revolve(
    polygon: list[tuple[float, float]], segments: int = 96
) -> tuple[np.ndarray, np.ndarray]:
    """Return ``(vertices[N*segments, 3], quads[M, 4])`` (0-based) for a closed (r, z) polygon."""
    import numpy as np

    poly = np.asarray(polygon, dtype=float)
    n = len(poly)
    t = np.linspace(0.0, 2 * np.pi, segments, endpoint=False)
    r, z = np.clip(poly[:, 0], 0.0, None), poly[:, 1]
    verts = np.stack(
        [np.outer(r, np.cos(t)), np.outer(r, np.sin(t)), np.repeat(z[:, None], segments, 1)],
        axis=-1,
    ).reshape(-1, 3)
    i = np.arange(n)[:, None]
    j = np.arange(segments)[None, :]
    a = i * segments + j
    b = ((i + 1) % n) * segments + j
    c = ((i + 1) % n) * segments + (j + 1) % segments
    d = i * segments + (j + 1) % segments
    quads = np.stack([a, b, c, d], axis=-1).reshape(-1, 4)
    return verts, quads


def handle_tube(
    path: list[tuple[float, float]], thickness: float, width: float, side: int = 1,
    segments: int = 12,
) -> tuple[np.ndarray, np.ndarray]:
    """An oval tube swept along a handle centreline in the plane y = 0, at x = side * r.
    ``thickness`` is the oval's extent in that plane, ``width`` across it (along y). Quads face
    outward; the ends are left open (they sit inside the wall)."""
    import numpy as np

    c = np.asarray(path, float)
    c = np.stack([side * c[:, 0], np.zeros(len(c)), c[:, 1]], axis=1)
    tan = np.gradient(c, axis=0)
    tan /= np.linalg.norm(tan, axis=1, keepdims=True) + 1e-12
    across = np.array([0.0, 1.0, 0.0])
    inplane = np.cross(across, tan)  # perpendicular to the tangent, within the drawing plane
    phi = np.linspace(0, 2 * np.pi, segments, endpoint=False)
    a, b = thickness / 2, width / 2
    verts = (c[:, None, :] + a * np.cos(phi)[None, :, None] * inplane[:, None, :]
             + b * np.sin(phi)[None, :, None] * across[None, None, :]).reshape(-1, 3)
    n = len(c)
    quads = []
    for i in range(n - 1):
        for j in range(segments):
            j2 = (j + 1) % segments
            quads.append([i * segments + j, (i + 1) * segments + j,
                          (i + 1) * segments + j2, i * segments + j2])
    q = np.array(quads, int)
    # orient outward: the first quad's normal must point away from the centreline
    p0, p1, p2, p3 = verts[q[0]]
    normal = np.cross(p2 - p0, p3 - p1)
    if np.dot(normal, (p0 + p2) / 2 - c[0] / 2 - c[1] / 2) < 0:
        q = q[:, ::-1]
    return verts, q


def vessel_mesh(
    polygon: list[tuple[float, float]], handles: Sequence[Handle] | None = None, segments: int = 96
) -> tuple[np.ndarray, np.ndarray]:
    """The revolved body plus each handle as a pair of opposite tubes."""
    import numpy as np

    verts, quads = revolve(polygon, segments)
    parts_v, parts_q, off = [verts], [quads], len(verts)
    for h in handles or []:
        for side in (1, -1):
            v, q = handle_tube(h.path, h.thickness, h.width, side)
            parts_v.append(v)
            parts_q.append(q + off)
            off += len(v)
    return np.vstack(parts_v), np.vstack(parts_q)


def write_obj(path: Path, verts: np.ndarray, quads: np.ndarray, comment: str = "") -> None:
    """Wavefront OBJ (1-based indices); opens in Blender, MeshLab, macOS Preview/Quick Look."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for line in comment.splitlines():
            fh.write(f"# {line}\n")
        for x, y, z in verts:
            fh.write(f"v {x:.5f} {y:.5f} {z:.5f}\n")
        for q in quads + 1:
            fh.write(f"f {q[0]} {q[1]} {q[2]} {q[3]}\n")


def write_preview(
    path: Path,
    polygon: list[tuple[float, float]],
    title: str = "",
    handles: Sequence[Handle] | None = None,
) -> None:
    """PNG with the normalised section (left) and a shaded render of the solid (right). Drawn
    from the extracted geometry only — no plate pixels."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.colors import LightSource

    poly = np.asarray(polygon + polygon[:1])
    fig = plt.figure(figsize=(8, 4.2), dpi=110)
    ax = fig.add_subplot(1, 2, 1)
    ax.fill(-poly[:, 0], poly[:, 1], color="#222")
    ax.plot(poly[:, 0], poly[:, 1], color="#888", lw=0.8)
    ax.axvline(0, color="#999", lw=0.6, ls="-.")
    for h in handles or []:
        hp = np.asarray(h.path)
        ax.plot(-hp[:, 0], hp[:, 1], color="#b5560f", lw=2)
        ax.plot(hp[:, 0], hp[:, 1], color="#b5560f", lw=1, alpha=0.5)
    ax.set_aspect("equal")
    ax.set_title("section (normalised, height = 1)", fontsize=8)
    ax.tick_params(labelsize=7)
    verts, _ = revolve(polygon, segments=72)
    n = len(polygon)
    X, Y, Z = (verts[:, k].reshape(n, 72) for k in range(3))
    X, Y, Z = (np.concatenate([m, m[:, :1]], axis=1) for m in (X, Y, Z))  # close the seam
    ax3 = fig.add_subplot(1, 2, 2, projection="3d")
    ls = LightSource(azdeg=315, altdeg=35)
    rgb = ls.shade(Z, cmap=plt.cm.copper, vert_exag=1, blend_mode="soft")
    ax3.plot_surface(X, Y, Z, facecolors=rgb, linewidth=0, antialiased=True, shade=False)
    m = max(float(np.abs(verts[:, :2]).max()), 0.5)
    for h in handles or []:
        for side in (1, -1):
            hv, _ = handle_tube(h.path, h.thickness, h.width, side)
            k = len(h.path)
            HX, HY, HZ = (hv[:, i].reshape(k, 12) for i in range(3))
            HX, HY, HZ = (np.concatenate([m, m[:, :1]], axis=1) for m in (HX, HY, HZ))
            hrgb = ls.shade(HZ, cmap=plt.cm.copper, vert_exag=1, blend_mode="soft")
            ax3.plot_surface(HX, HY, HZ, facecolors=hrgb, linewidth=0, shade=False)
        m = max(m, float(np.abs(np.asarray(h.path)[:, 0]).max()) + h.width)
    ax3.set_xlim(-m, m)
    ax3.set_ylim(-m, m)
    ax3.set_zlim(0, max(1.0, 2 * m))
    ax3.set_box_aspect((1, 1, max(1.0, 2 * m) / (2 * m)))
    ax3.view_init(elev=18, azim=-60)
    ax3.set_axis_off()
    fig.suptitle(title, fontsize=9)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)
