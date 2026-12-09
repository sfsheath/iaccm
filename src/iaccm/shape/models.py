"""The scale-independent profile record."""

from __future__ import annotations

from pydantic import BaseModel, Field

PROFILE_VERSION = 2  # 2: smoothed polygon with corner points (shape.smooth)


class Handle(BaseModel):
    """One handle, as drawn on the section side: its centreline in the same normalised (r, z)
    frame as the section, running into the wall at both ends. Modelled as an oval tube swept along
    the centreline, once at each side of the vessel (amphorae have two, opposite)."""

    path: list[tuple[float, float]]
    thickness: float  # in the drawing plane (normalised)
    width: float  # across it
    width_measured: bool = False  # from the drawn handle cross-section; else a default


class Profile(BaseModel):
    """One form's half-section as a closed polygon in a normalised (r, z) frame.

    r is the distance from the vessel axis, z the height above the lowest point of the section;
    both are divided by the section's height, so z runs 0 → 1 and shapes compare regardless of the
    plate's scale or of whether the plate states one. ``aspect`` (max diameter / height) is
    therefore ``2 * max(r)``. Facts about the vessel's geometry — no plate pixels.
    """

    form_id: str
    source: str  # catalogue short title, e.g. "DICOCER (Lattara 6)"
    source_slug: str  # sources/<slug>/
    page_pdf: int | None = None
    bbox: list[float] | None = None  # the catalogue bbox the crop came from
    drawing: int = 0  # which of the form's drawings: 0 its main one, n its n-th further one
    method: str  # "section" (filled section) | "outline" (single-line wall)
    mirrored: bool = False  # section was drawn right of the axis
    polygon: list[tuple[float, float]]  # closed (r, z), counter-clockwise, first != last
    # indices into ``polygon`` of the outline's real corners (rim edges, feet, carinations, where
    # it meets the axis): kept exactly by the smoothing, and where shading breaks (version 2)
    corners: list[int] = Field(default_factory=list)
    rim_radius: float  # r at the top of the section (normalised)
    max_radius: float
    aspect: float  # max diameter / height
    complete_to_axis: bool  # the section reaches the axis at its base (closed floor/toe)
    handles: list[Handle] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)  # QA warnings; see extract.FLAGS
    px_height: int = 0  # section height in crop pixels (resolution diagnostic only)
    version: int = PROFILE_VERSION
