# Oelmann 1914 — *Die Keramik des Kastells Niederbieber*

F. Oelmann, *Die Keramik des Kastells Niederbieber* (Materialien zur römisch-germanischen
Keramik 1), Frankfurt am Main 1914. Scan: Universitätsbibliothek Heidelberg,
<https://digi.ub.uni-heidelberg.de/diglit/oelmann1914>.

## Facts

- So far **one page**: printed p. 65 (Heidelberg image `oelmann1914:065`), Typus 77 and Abb. 47.
- Oelmann numbers his types ("Typus 77") and describes each in prose with figures on the same or
  a nearby page. Other books cite them as "Niederbieber 77" (`cite_as: Niederbieber`).
- Abb. 47: Fig. 1 a neck with both handles (1:8), Fig. 2 the hollow toe and Fig. 3 a handle (1:4).
  Only Fig. 1 is recorded (owner, 2026-12-06).

## Rights

`rights` in profile.yaml (owner, 2026-12-06): `public-domain-us`, `share: pages` — the whole page
is shown in IACCM, locally and in the hosted browser, with the scan's credit. No legal basis is
recorded in IACCM (owner's decision, for every source). `scan_licence` is to be copied from the
item page at Heidelberg. See docs/copyright.md.

## Encoding

- `fetch.sh` downloads the page from Heidelberg's IIIF server and makes the one-page PDF
  (`Oelmann_1914_Niederbieber_p065.pdf`, git-ignored like every source PDF).
- `records.yaml`: the record, written by hand in chat (no Torch run for one page); applied by
  `iaccm apply-rules oelmann-1914` / `iaccm rebuild-browser`. Description is our paraphrase.
- Drawing box measured from the page image (the ink of Fig. 1, handle section included, the
  figure number "1" left out).

## Decisions (2026-12-06)

- id `Niederbieber 77`; ware `A-ORI` (Oelmann states no origin; DICOCER files the type as eastern,
  A-ORI Kap2); undated (Oelmann gives no range for the type; his remark that the older type of
  Haltern 66 / Hofheim 73 lasted to at least the end of the 2nd c. is in the description's
  sources, not a date).
- cross_refs as printed: Pfünz ORL 73 Taf. XI A Fig. 25 (complete example), Haltern 66,
  Hofheim 73 (the older type it continues) — none of these is in the catalogue.
- Links: DICOCER A-ORI Kap2, Peacock & Williams Class 47 and Keay XII cite "Niederbieber 77" and
  link to it (Keay XII's "Neiderbieber" is read as Niederbieber). Equivalence with Kapitän II
  (and Sciallano's "Amphore orientale Kapitän 2") is a concordance question:
  docs/plans/concordance.md.

## Open

- `scan_licence` from Heidelberg's item page.
- More of the book (other types, other pages) if wanted: fetch the pages, then either more hand
  records or a Torch run with the profile's prompt.
