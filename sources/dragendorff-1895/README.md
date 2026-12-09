# Dragendorff 1895 — Terra sigillata, Taf. I-III (forms 1-55)

H. Dragendorff, "Terra sigillata. Ein Beitrag zur Geschichte der griechischen und römischen
Keramik", *Bonner Jahrbücher* 96 (1895) 18-155, Taf. I-VI (continued in BJb 97, 1896). Taf. I-III,
"Formen römischer Terra-sigillata-Gefässe", draw the 55 numbered forms that every later sigillata
typology cites as "Drag. n" / "Dragendorff n".

## Facts

- Taf. I: forms 1-16 (with 1a, a quarter of form 1's floor seen from above); Taf. II: 17-36;
  Taf. III: 37-55 (39 also drawn from above). Half section / half elevation for the open forms;
  the decorated closed forms (9, 10, 52-55) in elevation only.
- No ware, origin or date on the plates; the text treats the forms by period (I. Jh.: Italian,
  "Belgian", South Gaulish; later sigillata), with a list of potters per form (pp. 141-155).
- Taf. IV-VI are photographs of sherds, not forms: not used.
- Scan: the offprint (Bonn: Georgi, 1895; own pagination, journal pages in parentheses) in the
  MOM's "1001 TAP Salomon Reinach", 158 PDF pages, 400 dpi bilevel. Taf. I-III = PDF pp. 147,
  149, 151 (tissue/blank pages between). The journal's own copy at UB Heidelberg
  (journals.ub.uni-heidelberg.de, BJb 96) sits behind a bot check and was not used.

## Rights and image

`rights` (2026-12-06): `public-domain` (Dragendorff d. 1941; published 1895), `share: pages`. The
MOM describes the collection as "libres de droits" and freely downloadable; it names no formal
licence. Attribution: Bibliothèque de la MOM (Lyon), 1001 TAP Salomon Reinach.

## Encoding

- `records.yaml`: one record per form, `Dragendorff <n>`, ware `Sigillata, Dragendorff 1895` (the plates
  give no origin, and Dragendorff's groups cut across later ware codes; `id_with_ware: false`). Not plain "Terra sigillata": the retriever
  boosts a ware whose name appears in the triage's prose, and "terra sigillata" in any sigillata
  read lifted these 55 generic forms over SIG-SG/SIG-IT (seen on `sig_sg_dr29a`, 2026-12-06).
  `page_printed: 155` (the plates follow it), `page_pdf` 1-3 per plate, `figure_label`
  "Taf. I (after p. 155)". Generated from a small script (kept out of the repo): edit the YAML
  directly from now on.
- vessel_class, parts and description: ours, from the drawing, checked against the text (43 and
  45 are mortaria; 47-49 carry rouletting, not incised hatching; 41 is footless, cut decoration
  imitating cut glass; 34 has two handles on a sloping rim).
- From the text, in our words, with journal pages: `attributes["group (Dragendorff 1895)"]` —
  1-14 Arretine (p. 40-41), 15-30 first-century (p. 85), 31-55 later provincial (p. 110);
  `attributes["text (Dragendorff 1895)"]` — his find contexts, coins, technique notes per form.
- Dates: only where he makes a century statement, coarse and superseded, flagged in
  `attributes.dating`: 1-3 and 15-17 end by 100; 22, 23, 29, 30 AD 1-100; 37 from 70 (absent at
  Neuss, destroyed AD 70); the barbotine forms (35, 36, 39, 42-45, 50-55) from 50. 24 of 55 dated.
  Arretine start dates are not set: he gives none for the forms.
- Boxes: ink components of each drawing at 60 dpi (frame lines removed), padded 0.008 and
  extended 0.03 upward to take in the printed number; checked on a contact sheet. Form 1's box
  leaves out 1a (it overlaps form 3); 39 joins plan and section; 48's two halves joined.
- `fetch.sh` re-creates the three-page PDF (git-ignored) from the offprint.
- `cite_as: [Dragendorff, Drag.]`; `ref_key` already folds "Dragendorff" → "drag".

## Links (browser, `browse/index.py`)

- "Drag. 18/31", "Dragendorff 15/17", "24/25", "35/51": the slash names two forms (a vessel
  between them), so the reference links to both, not to the forms in between (unlike Dressel's
  ranges).
- "Dragendorff 46B", "Drag. 17 A": later sub-types; they also link to Dragendorff's own form.
- Test: `tests/test_browse.py::test_dragendorff_pairs_and_letters_link_to_both_forms`.

## Shapes

`iaccm shapes --source dragendorff-1895` (2026-12-06), `section_side: left` in `shapes.yaml`
(without it the decorated elevation halves were taken for the section). 44 of 55 modelled: 13
fails (interior leaks); 10 rejected in review (9, 10, 11, 12, 39, 41, 48, 52, 53, 54 — relief or
cut decoration traced as wall, plan view of 39, and 11 snapped to form 14's drawing). Reasons in
`shapes.yaml`.

## Eval

No real sherd of this source yet. `eval/cases/sig_sg_dr29a.yaml` (Tharros, Dr29a) now also
requires retrieval to surface Dragendorff 29, 30, 37 (static check passes).

## Open

- A real identification against a Dragendorff form as its own eval case.
- Form 13 shape; 11's snap to the wrong figure is a shape-pipeline issue (`figure_snapped`).
- Potter lists per form (pp. 141-155) not encoded.
