# Marabini Moevs 1973 — *The Roman Thin Walled Pottery from Cosa*

M. T. Marabini Moevs, *The Roman Thin Walled Pottery from Cosa (1948-1954)* (MAAR 32), Rome 1973.
PDF: JSTOR scan, `Marabini_Moevs_1973_Roman_Thin_Walled_Pottery_Cosa.pdf` (405 pp., git-ignored;
p. 1 is the JSTOR cover). In copyright: crops only (default `rights`).

## Facts

- 76 forms, I-LXXV plus XLII bis (one-handled XLII). Each is introduced by a heading
  "FORM XV: <short description>. Nos. ..., Pls. ..." in each period chapter where it occurs.
- Chapters (PDF page of the title): Republican unglazed 38, Republican black lacquered 81,
  Augustan 86/105/111/123, Tiberian-early Claudian 134/152/167, Early Imperial gray ware 188,
  Claudian-Neronian 206/210/214/216, catalogue 230. Foldout of profiles: PDF 400-405 (1:3).
- Printed page = PDF page + 5 to +31 (drift through the scan). `textlayer.py` maps them.
- The text layer is OCR, often wrong ("P1.", "Form 1", "FoRm"); form labels on the foldout were
  read on the page images, not the OCR.

## Evidence (`evidence/`, made by `textlayer.py` and review)

- `forms.yaml`: per form, every heading (pdf, printed page, period chapter, ware, date phrase).
- `catalogue.yaml`: 491 of 492 catalogue numbers with form(s) and plate(s). Primary evidence for
  which numbers belong to a form (heading "Nos." sometimes runs into the next heading).
- `foldout.yaml`: one box per form on the foldout. The strips overlap; the copy chosen is the one
  whose profile (left of the axis) is whole. 14 are cut at the page edge on every copy: IV, VIII,
  XV, XXIX, XXXII, XXXV, XXXVIII, XLI, XLIV, LXI, LXIV, LXVII, LXX, LXXIII.

## Records (`records.yaml`)

- id `Marabini <numeral>`, ware Thin-walled; drawing = the foldout box (page_printed = PDF page,
  figure "Foldout"). Descriptions are our paraphrase (Marabini's headings are not copied).
- attributes: `periods` (chapters the form appears in), `text_page` (printed page of the first
  heading), `catalogue` (vase numbers).
- Dates:
  - Republican forms: Marabini's date phrase, read as years (e.g. "second quarter of the II c.
    B.C. to end of third quarter of the I c. B.C." = -175..-25; "I c. B.C." = -100..-1).
  - Later chapters have no per-form dates; we use **conventional ranges** for the chapter:
    Augustan -27..14, Tiberian-early Claudian 14..50, Claudian-Neronian 41..68. A form's range is
    the union of its Republican date and its chapters. "From the beginning of the I c. B.C."
    with no later chapter ends at -27.
  - Undated: II, XXIX, XXX (no date phrase, Republican only) and the gray-ware-only headings.
- Atlante citations by catalogue number ("MARABINI 1973 ... n. 90") are resolved to the form
  through `evidence/catalogue.yaml`.
