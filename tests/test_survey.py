"""``iaccm survey`` (stage 0): contact sheets + text-layer stats + header hits, no model."""

from __future__ import annotations

from iaccm.ingest.survey import summary, survey_pdf


def test_survey_finds_headers_and_flags_imageless_pages(tmp_path) -> None:
    import pymupdf

    pdf = tmp_path / "book.pdf"
    doc = pymupdf.open()
    body = "Some running text about amphorae. " * 10
    for text in ("Front matter\n" + body, "TYPE XXV\n" + body, "", "TYPE XXVI\n" + body):
        page = doc.new_page()
        if text:
            page.insert_textbox(page.rect + (50, 50, -50, -50), text)
    doc.save(str(pdf))

    s = survey_pdf(pdf, tmp_path / "out", pattern=r"^TYPE [IVXL]+$")
    assert len(s.pages) == 4
    assert sorted(s.hits) == [2, 4]
    assert s.sheets and s.sheets[0].exists()
    assert (tmp_path / "out" / "pages.tsv").exists()
    out = summary(s)
    assert "4 PDF pages" in out and "little/no text (plates? blanks?): 3" in out
