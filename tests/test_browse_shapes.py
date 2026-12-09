"""Generated 3D shapes in the catalogue browser: models page, list column, record page, always
labelled as automatically generated. Offline; no PDFs."""

from __future__ import annotations

from iaccm.browse import pages
from iaccm.browse.index import BrowseIndex
from iaccm.shape.models import Profile

from .test_browse import ARS, PROFILES, RECORDS

MODELLED = f"{ARS} Form 50A"
SHAPE = Profile(
    form_id=MODELLED, source="Hayes 1972 Late Roman Pottery", source_slug="hayes-1972",
    method="section", polygon=[(0.4, 0.0), (0.5, 0.0), (0.5, 1.0), (0.45, 1.0)],
    rim_radius=0.5, max_radius=0.5, aspect=1.0, complete_to_axis=False, flags=["open_base"],
)


def _ix() -> BrowseIndex:
    stray = SHAPE.model_copy(update={"form_id": "not in the catalogue"})
    return BrowseIndex(RECORDS, PROFILES, shapes={MODELLED: SHAPE, stray.form_id: stray})


def test_index_keeps_only_catalogued_shapes() -> None:
    assert set(_ix().shapes) == {MODELLED}


def test_home_counts_the_models_without_a_page_of_them() -> None:
    html = pages.home(_ix(), {}, crops=True)
    assert "1 automatically generated 3D model " in html  # the count, in the stats line
    assert "canvas class=m3d" not in html and "/models" not in html  # no page of all models


def test_list_column_and_badge_beside_the_type() -> None:
    ix = _ix()
    html = pages.ware_page(ix, ARS)
    assert "<th title=" in html and ">3D</th>" in html
    assert html.count("canvas class=m3d") == 1 and "3D · auto" in html
    assert ">3D</th>" not in pages.ware_page(ix, "A-AFR")  # no models there: no column


def test_record_page_live_model_with_notes() -> None:
    ix = _ix()
    html = pages.record_page(ix, ix.by_id[MODELLED], pages.Drawing("disabled"))
    assert "id=model" in html and "id='m3d-main'" in html and "data-obj=m3d-main" in html
    assert "Automatically generated 3D model." in html
    assert "does not reach the axis" in html  # the open_base flag, in words
    other = pages.record_page(ix, ix.by_id[f"{ARS} Form 3A"], pages.Drawing("disabled"))
    assert "canvas class=m3d" not in other
