"""Static catalogue build (``iaccm browse --build``): pages, links, search data, and that drawings
appear only with ``drawings=True`` — as crops, never whole pages. Offline, with a generated PDF."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from iaccm import config
from iaccm.browse.build import build, file_slug
from iaccm.catalog.models import FormRecord, SourcePointer
from iaccm.catalog.store import CatalogStore

TITLE = "DICOCER (Lattara 6)"


def rec(i: str, bbox: list[float] | None, **kw) -> FormRecord:
    return FormRecord(
        id=i, ware="A-AFR", vessel_class="amphora",
        source=SourcePointer(short_title=TITLE, page_printed=1, page_pdf=1,
                             source_file="book.pdf", bbox=bbox), **kw,
    )


@pytest.fixture
def root(tmp_path, monkeypatch, copy_source):
    import fitz

    d = copy_source(tmp_path, "dicocer")
    doc = fitz.open()
    page = doc.new_page()
    page.draw_rect(fitz.Rect(100, 100, 300, 400), color=(0, 0, 0), width=3)
    doc.save(d / "book.pdf")
    monkeypatch.setenv("IACCM_ROOT", str(tmp_path))
    monkeypatch.setenv("IACCM_LOG_TO_FILE", "false")
    config.get_settings.cache_clear()
    from iaccm.ingest.profiles import load_profiles

    load_profiles.cache_clear()
    CatalogStore().save([
        rec("A-AFR 2", [0.1, 0.1, 0.5, 0.6]),
        rec("A-AFR 2b", None, cross_refs=["Keay XXV B"], date_start=-50, date_end=10),
        rec("A-AFR 3/5", [0.5, 0.5, 0.4, 0.6]),  # an unusable box: skipped, not fatal
        rec("A-AFR 9", None),
    ])
    yield tmp_path
    config.get_settings.cache_clear()
    load_profiles.cache_clear()


def html_files(out: Path) -> dict[str, str]:
    return {str(p.relative_to(out)): p.read_text() for p in out.rglob("*.html")}


def test_build_with_drawings(root) -> None:
    out = build(root / "build" / "browse", drawings=True, say=lambda _: None)
    imgs = sorted((out / "img").iterdir())
    assert len(imgs) == 1 and imgs[0].suffix == ".webp"  # one drawing; 3/5's box is unusable
    pages = html_files(out)
    assert f"record/{file_slug('A-AFR 2b')}.html" in pages
    # the sub-form without its own drawing shows its type's; the form without any has none
    assert f"/img/{imgs[0].name}" in pages[f"record/{file_slug('A-AFR 2b')}.html"]
    assert "No drawing located" in pages[f"record/{file_slug('A-AFR 9')}.html"]
    for name, text in pages.items():
        assert "/crop" not in text and ">whole page</a>" not in text, name  # crops only
        assert "data:image" not in text and "base64" not in text, name
        for link in re.findall(r"(?:href|src)=[\"']([^\"'#?]+)", text):
            if link.startswith("/") and link != "/":
                assert (out / link.lstrip("/")).exists(), (name, link)
    data = json.loads((out / "search.json").read_text())
    by_id = {r["i"]: r for r in data["records"]}
    assert by_id["A-AFR 2b"]["th"] == f"/img/{imgs[0].name}" and by_id["A-AFR 9"]["th"] is None
    assert (out / "search.js").exists() and (out / "_headers").exists()
    tl = {r["i"]: r for r in json.loads((out / "timeline.json").read_text())["records"]}
    assert tl["A-AFR 2b"]["th"] == f"/img/{imgs[0].name}" and "th" not in tl["A-AFR 9"]
    assert (out / "timeline.js").exists() and "timeline.js" in pages["timeline.html"]
    assert not list(out.rglob("*.pdf")) and not list(out.rglob("*.png"))


def test_facts_only_build_removes_earlier_drawings(root) -> None:
    out = root / "build" / "browse"
    build(out, drawings=True, say=lambda _: None)
    build(out, drawings=False, say=lambda _: None)
    assert not (out / "img").exists()
    for name, text in html_files(out).items():
        assert "/img/" not in text, name
    assert all(r["th"] is None for r in json.loads((out / "search.json").read_text())["records"])


def test_build_shares_whole_pages_only_for_a_source_that_allows_it(root) -> None:
    """profile.yaml ``rights: share: pages`` (a public-domain book): the build carries the whole
    page too, with the scan's credit; an in-copyright source never does (test above)."""
    prof = root / "sources" / "dicocer" / "profile.yaml"
    prof.write_text(prof.read_text() + (
        "rights:\n  status: public-domain-us\n  share: pages\n"
        "  scan: https://example.org/scan\n  attribution: Example Library\n"))
    from iaccm.ingest.profiles import load_profiles

    load_profiles.cache_clear()
    out = build(root / "build" / "browse", drawings=True, say=lambda _: None)
    pages_ = sorted(p.name for p in (out / "img").iterdir() if p.name.startswith("page-"))
    assert len(pages_) == 1
    page = html_files(out)[f"record/{file_slug('A-AFR 2')}.html"]
    assert f"/img/{pages_[0]}" in page and ">whole page</a>" in page
    assert "Public domain (US)" in page and "Example Library" in page
