"""Shape extraction on a synthetic drawing (no PDFs, no network): a filled bowl section left of
a thin axis, an exterior outline on the right — the publishing convention extract() expects."""

from __future__ import annotations

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("skimage")


def _bowl_drawing() -> tuple[object, float]:
    """A hemispherical-ish bowl, outer radius 200 px, height 160 px, wall 14 px; returns the
    image and the true max-diameter / height ratio."""
    from PIL import Image, ImageDraw

    w, h, ax, top = 700, 400, 350, 100
    im = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(im)
    outer = [(ax - 200 * np.cos(t), top + 160 * np.sin(t)) for t in np.linspace(0, np.pi / 2, 40)]
    inner = [(ax - 186 * np.cos(t), top + 146 * np.sin(t)) for t in np.linspace(0, np.pi / 2, 40)]
    d.polygon(outer + inner[::-1], fill=0)  # filled section, left of the axis
    d.line([(ax, top - 20), (ax, top + 180)], fill=0, width=2)  # axis
    d.line([(ax, top), (ax - 200, top)], fill=0, width=1)  # rim line across the interior
    ext = [(ax + 200 * np.cos(t), top + 160 * np.sin(t)) for t in np.linspace(0, np.pi / 2, 40)]
    d.line(ext, fill=0, width=2)  # exterior view, right of the axis
    return np.asarray(im), 2 * 200 / 160


def test_extract_and_normalise_bowl() -> None:
    from iaccm.shape.extract import extract, normalise

    img, aspect = _bowl_drawing()
    ex = extract(img)
    assert ex.ok, ex.reason
    assert ex.method == "section" and not ex.mirrored
    assert abs(ex.axis_x - 350) <= 3
    n = normalise(ex)
    zs = [z for _, z in n["polygon"]]  # type: ignore[union-attr]
    assert min(zs) == pytest.approx(0, abs=1e-6) and max(zs) == pytest.approx(1, abs=1e-6)
    assert n["aspect"] == pytest.approx(aspect, rel=0.08)


def test_extract_mirrored() -> None:
    from iaccm.shape.extract import extract

    img, _ = _bowl_drawing()
    ex = extract(img[:, ::-1].copy())
    assert ex.ok and ex.mirrored and "mirrored" in ex.flags


def test_revolve_topology() -> None:
    from iaccm.shape.revolve import revolve

    square = [(0.4, 0.0), (0.5, 0.0), (0.5, 1.0), (0.4, 1.0)]
    v, q = revolve(square, segments=12)
    assert v.shape == (4 * 12, 3) and q.shape == (4 * 12, 4)
    radii = np.hypot(v[:, 0], v[:, 1])
    assert radii.min() == pytest.approx(0.4) and radii.max() == pytest.approx(0.5)
    # closed surface: every edge is shared by exactly two quads
    edges: dict[tuple[int, int], int] = {}
    for a, b, c, d in q:
        for e in ((a, b), (b, c), (c, d), (d, a)):
            k = (min(e), max(e))
            edges[k] = edges.get(k, 0) + 1
    assert set(edges.values()) == {2}


def test_sample_from_grades(tmp_path) -> None:
    from iaccm.shape.pipeline import sample_from_grades

    sheet = tmp_path / "grades.csv"
    rows = ["n,source,id,grade,note"] + [
        f"{i},{'S' + str(i % 3)},f{i},{'A' if i % 4 else 'C'}," for i in range(1, 25)
    ]
    sheet.write_text("\n".join(rows), encoding="utf-8")
    ids = sample_from_grades(sheet, 5)
    assert len(ids) == 5 and len(set(ids)) == 5
    assert {i % 3 for i in (int(x[1:]) for x in ids[:3])} == {0, 1, 2}  # one per source first
    assert all(int(x[1:]) % 4 for x in ids)  # grade A only


def test_section_side_can_be_fixed_per_source() -> None:
    from iaccm.shape.extract import extract

    img, _ = _bowl_drawing()
    assert not extract(img, section_side="left").mirrored
    assert extract(img[:, ::-1].copy(), section_side="right").mirrored


def test_rotate_is_stored_only_when_set(tmp_path) -> None:
    from iaccm.catalog.models import FormRecord, SourcePointer
    from iaccm.catalog.store import CatalogStore

    def rec(i: str, rotate: int) -> FormRecord:
        return FormRecord(id=i, ware="W", vessel_class="plate", source=SourcePointer(
            short_title="T", page_printed=1, bbox=[0.1, 0.1, 0.5, 0.5], rotate=rotate))

    store = CatalogStore(tmp_path / "catalog.jsonl")
    store.save([rec("a", 0), rec("b", 270)])
    lines = (tmp_path / "catalog.jsonl").read_text().splitlines()
    assert '"rotate"' not in lines[0] and '"rotate":270' in lines[1]
    assert [r.source.rotate for r in store if r.source] == [0, 270]


def _amphora_with_handle(slit: bool = False) -> object:
    """A closed jar: filled half-section left of the axis, a filled handle loop from neck to
    shoulder (leaving an eye), its cross-section drawn beside it, an exterior outline right."""
    from PIL import Image, ImageDraw

    w, h, ax = 600, 700, 300
    im = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(im)
    outer = [(ax - 40, 60), (ax - 40, 200), (ax - 150, 330), (ax - 150, 520), (ax - 20, 640),
             (ax, 640)]
    inner = [(ax, 626), (ax - 14, 626), (ax - 136, 515), (ax - 136, 335), (ax - 26, 205),
             (ax - 26, 60)]
    d.polygon(outer + inner, fill=0)
    if slit:  # a narrow handle hugging the neck: its eye is a slit ~6 px wide (DICOCER at 150 dpi)
        d.line([(ax - 40, 100), (ax - 50, 100), (ax - 50, 225)], fill=0, width=8)
    else:
        d.line([(ax - 40, 100), (ax - 110, 100), (ax - 110, 260)], fill=0, width=16,
               joint="curve")
    d.ellipse([(ax - 230, 150), (ax - 200, 165)], fill=0)  # the handle's cross-section
    d.line([(ax, 40), (ax, 660)], fill=0, width=2)
    d.line([(ax + 40, 60), (ax + 40, 200), (ax + 150, 330), (ax + 150, 520), (ax + 20, 640)],
           fill=0, width=2)
    return np.asarray(im)


def test_handles_are_traced_and_meshed() -> None:
    from iaccm.shape.extract import extract, normalise
    from iaccm.shape.models import Handle
    from iaccm.shape.revolve import revolve, vessel_mesh

    ex = extract(_amphora_with_handle())
    assert ex.ok, ex.reason
    assert len(ex.handles) == 1 and "handles_modelled" in ex.flags
    n = normalise(ex)
    (hd,) = n["handles"]  # type: ignore[misc]
    rs = [r for r, _ in hd["path"]]
    assert max(rs) > 0.15  # the handle stands out from the neck
    assert hd["width_measured"] and hd["width"] > hd["thickness"]  # from the drawn oval
    handle = Handle.model_validate(hd)
    v_body, _ = revolve(n["polygon"])  # type: ignore[arg-type]
    v, q = vessel_mesh(n["polygon"], [handle])  # type: ignore[arg-type]
    assert len(v) > len(v_body) and q.max() < len(v)
    assert (np.abs(v[len(v_body):, 1]) <= hd["width"] / 2 + 1e-6).all()  # tubes lie in the plane


def _jar_with_neck_line(top_wall: bool = False) -> object:
    """A jar drawn in outline: neck (60 px wide) on a wide body, a thin line drawn across the
    neck where it meets the shoulder (as many amphora drawings have). With ``top_wall`` that
    line is instead a filled wall: a closed top, as on a flask."""
    from PIL import Image, ImageDraw

    w, h, ax = 600, 700, 300
    im = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(im)
    left = [(ax - 30, 60), (ax - 30, 200), (ax - 150, 330), (ax - 150, 520), (ax - 20, 640),
            (ax, 640)]
    d.line(left, fill=0, width=10, joint="curve")  # the wall, a heavy line
    d.line([(ax - 40, 60), (ax - 20, 60)], fill=0, width=10)  # lip
    if top_wall:
        d.rectangle([(ax - 30, 196), (ax, 210)], fill=0)
    else:
        d.line([(ax - 30, 200), (ax, 200)], fill=0, width=2)  # the neck line
    d.line([(ax, 40), (ax, 660)], fill=0, width=2)  # axis
    d.line([(ax + 30, 60), (ax + 30, 200), (ax + 150, 330), (ax + 150, 520), (ax + 20, 640)],
           fill=0, width=2)  # exterior view
    return np.asarray(im)


def test_a_line_across_the_neck_does_not_end_the_interior() -> None:
    from iaccm.shape.extract import extract

    ex = extract(_jar_with_neck_line())
    assert ex.ok, ex.reason
    assert "level_line_crossed" in ex.flags
    assert ex.cavity is not None
    assert np.nonzero(ex.cavity.any(1))[0].min() < 120  # the interior reaches up the neck


def test_a_filled_top_wall_still_closes_the_interior() -> None:
    from iaccm.shape.extract import extract

    ex = extract(_jar_with_neck_line(top_wall=True))
    assert ex.ok, ex.reason
    assert "level_line_crossed" not in ex.flags


@pytest.mark.parametrize("width", [2, 5])
def test_a_line_across_the_mouth_is_not_wall(width: int) -> None:
    """Hayes draws a line across the bowl at the rim's inner edge, thin or heavy: it is a
    drawing convention, not clay, so the section must not carry a ledge along it. (Known limit:
    a filled line much heavier than this, with the flood starting below it, is kept as wall —
    the same rule keeps a flask's filled top as wall.)"""
    from PIL import Image, ImageDraw

    from iaccm.shape.extract import extract

    im, _ = _bowl_drawing()
    pic = Image.fromarray(np.asarray(im).copy())
    d = ImageDraw.Draw(pic)
    ax, y = 350, 125  # 25 px below the rim, across the interior to the axis
    d.line([(ax - 192, y), (ax, y)], fill=0, width=width)
    ex = extract(np.asarray(pic))
    assert ex.ok, ex.reason
    assert ex.section is not None
    assert not ex.section[y - 3 : y + 4, ax - 120 : ax - 20].any()  # no ledge into the bowl
    assert "interior_line_dropped" in ex.flags


def test_snap_to_figure(tmp_path):
    """A drawing box near an embedded figure snaps to it; plates and 1×1 masks never do."""
    fitz = pytest.importorskip("fitz")
    from iaccm.shape.pipeline import snap_to_figure

    def png(w, h):
        pix = fitz.Pixmap(fitz.csGRAY, fitz.IRect(0, 0, w, h), False)
        pix.clear_with(255)
        return pix.tobytes("png")

    doc = fitz.open()
    page = doc.new_page(width=600, height=800)
    whole = {"keep_proportion": False}
    page.insert_image(fitz.Rect(60, 80, 120, 240), stream=png(110, 320), **whole)  # a figure
    page.insert_image(fitz.Rect(300, 300, 310, 310), stream=png(1, 1))  # a mask patch
    page.insert_image(fitz.Rect(320, 400, 600, 800), stream=png(400, 500), **whole)  # a plate
    pdf = tmp_path / "t.pdf"
    doc.save(pdf)
    # catalogue box starting below the rim (as DICOCER's often do) → the figure's own extent
    assert snap_to_figure(pdf, 1, [0.08, 0.15, 0.22, 0.35]) == [0.1, 0.1, 0.2, 0.3]
    assert snap_to_figure(pdf, 1, [0.49, 0.37, 0.53, 0.4]) is None  # only the 1×1 patch
    assert snap_to_figure(pdf, 1, [0.6, 0.55, 0.75, 0.7]) is None  # inside a plate image


def test_slit_eye_is_found() -> None:
    """A handle whose eye is a narrow slit (filled by the strong closing) is still found."""
    from iaccm.shape.extract import extract

    ex = extract(_amphora_with_handle(slit=True))
    assert ex.ok, ex.reason
    assert len(ex.handles) == 1 and "handle_removed" in ex.flags


def _outline_amphora_hollow_handles() -> object:
    """An amphora drawn in outline only (Dressel's table): no section, no axis, each handle a
    hollow band (outer and inner line) whose space opens into the body where it meets the
    shoulder, so a flood from the interior fills the band around the eye."""
    from PIL import Image, ImageDraw

    w, h, ax = 600, 760, 300
    im = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(im)
    for s in (-1, 1):
        def x(dx: int, s: int = s) -> int:
            return ax + s * dx
        d.line([(x(40), 60), (x(40), 210)], fill=0, width=3)  # neck
        d.line([(x(50), 60), (x(30), 60)], fill=0, width=3)  # lip
        # shoulder and body, interrupted between the handle's two lines (the band opens here)
        d.line([(x(40), 210), (x(88), 262)], fill=0, width=3)
        d.line([(x(112), 288), (x(150), 330), (x(150), 560), (x(20), 690), (x(0), 700)],
               fill=0, width=3)
        # the handle arches up from the neck (slanted, not a level line) and down to the shoulder
        d.line([(x(40), 100), (x(112), 70), (x(112), 288)], fill=0, width=3)  # outside
        d.line([(x(40), 120), (x(92), 98), (x(92), 262)], fill=0, width=3)  # inside
        d.line([(x(88), 262), (x(92), 262)], fill=0, width=3)
    return np.asarray(im)


def test_outline_handles_with_hollow_bands_are_found() -> None:
    """The eye is outside the interior on most of its rows even when the flood fills the handle's
    band (Dressel 2-4 at first lost every handle this way)."""
    from iaccm.shape.extract import extract

    ex = extract(_outline_amphora_hollow_handles())
    assert ex.ok, ex.reason
    assert "outline" in ex.flags and len(ex.handles) == 1, ex.flags
