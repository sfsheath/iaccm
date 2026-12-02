# DICOCER (Lattara 6) — source dossier

Status: **all categories extracted (2026-11-30); checked against the text layer; not yet merged** ·
slug `dicocer` · kind dictionary · PDF in this folder (git-ignored)

The typological dictionary of Mediterranean ceramics (Py et al. 1993); the catalogue's ware codes
(A-AFR, CLAIR-C …) come from it. Category index and printed start pages: `docs/SOURCES.md` →
Dicocer.

## Facts

- 624 PDF pages; printed page + 2 = PDF page. Catalogue: printed 15–584, 99 categories in the
  book's alphabetical order; 585– is the index by shape, then the bibliography.
- **A good text layer.** Every entry is printed in one fixed form: heading `<CODE> <id>` (the
  separator is sometimes U+0E00, not a space; "3/5" sometimes comes out "3/ 5"), a class word
  ("coupe"), `Class. ref.` / `Equiv.` / `Cf.` citations, a description, `Utilisation:`, and
  `Chrono.: <start>/<end>` (negative = BCE; "?" marks an uncertain bound). Each entry's drawing is
  beside it on the same page; there are no separate plates.
- 4,179 entries (`textlayer.py`); 62 have no Chrono. (mostly DOLIUM rim sub-types). Two ids
  are printed twice with different dates (CL-MAS 712, GREC-OR Am4).
- About 1 page in 5 ends mid-entry: the heading is on one page, the rest (description, Chrono.)
  on the next.
- Each category opens with an introduction page, often with a chart of forms (labelled by other
  typologies' names: "Hayes 58", "Dressel 20", "forme 1") that are **not** entries.
- 138 entries cite Hayes 1972 in `Class. ref.` (CLAIR-A/C/D, AF-CUI, LATE-C); A-AFR cites Keay
  1984.

## Decisions

- id `<CODE> <id>` exactly as printed (`CLAIR-A 3a`, `A-AFR 3/5`, `CLAIR-D At46.1`).
- Ware = the category code (the running header).
- Facts that are printed in the text layer are taken from it, not from the model (see Encoding).
- `next_page_context` on (2026-11-30), for the entries that run over a page.

## Encoding

- `profile.yaml`: `forms-per-page`, `next_page_context: true`, the prompt.
- `textlayer.py` → `evidence/entries.yaml`: every entry's id, printed page, class word, Chrono.,
  `Class. ref.` citation and the Hayes form it names. Facts only. Re-run if the parser changes.
- `drawings.py` → `evidence/drawings.yaml`: each entry's drawing box and page, from the PDF's
  vector frames and embedded images (positions only). Entries printed with no drawing; frames
  no heading claimed.
- `rules.py` (applied at ingest, fetch and `apply-rules`): printed id, ware and class word;
  printed Chrono.; `Hayes N` in cross_refs for entries citing Hayes; drawing box and page from
  `drawings.yaml` (none for entries with no drawing); drops records that are not printed entries.
- `concordance.py` → `evidence/hayes-concordance.yaml`: each DICOCER entry citing Hayes, the
  Hayes record it maps to, and both date ranges.
- `run.yaml`: `African wares` (AF-CUI, CLAIR-A/C/D, LATE-C) and `Remaining` (everything else not
  in the seed, incl. A-TAR).

## Runs

- Seed (before this dossier; Claude): printed 16–189, but only the amphorae and CLAIR-C came
  out (417 records). Checked against the text layer: 402 are printed entries with the right id;
  13 lacked a date that is printed; 15 were not entries (A-MAS "forme 1–6" from the p.60 chart,
  8 A-BET names from the p.23 table, A-AFR 27a) — all handled by `rules.py`.
- 2026-11-30, `African wares`, Qwen 3.5-122B on Torch, without next-page context: 191 records.
  Against the text layer: 169 entries matched; **58 AD dates read as BCE** ("325/400" → −325)
  and some dates missed at page breaks — both corrected from the text layer by `rules.py`;
  21 records were not entries (the CLAIR-D introduction chart, p.190: "CLAIR-D Hayes 58" …);
  p.196 (13 CLAIR-D entries) failed on a bbox format and is being redone.
- 2026-11-30, `Remaining` (477 pages, next-page context) and the p.196 redo, Qwen 3.5-122B,
  2 jobs, finished 07:38 UTC. Both sections: 3,872 raw records → 3,807 after `rules.py`.
  Against the text layer: **3,809 of 3,815 entries found (99.8%)**. The model wrote some ware
  codes wrongly ("FUMIGÉE FUMIGEE B12", "ETRUCOR", "CEL T") and misspelled 62 class words
  (oinochoé, cratérique, coupe-canthere; a lid as a jug) — all corrected by `rules.py`; 48 raw
  records were not entries (introduction charts) and are dropped. Drawing box on 92%.

## Concordance with Hayes 1972

138 entries cite Hayes: 130 map to the exact Hayes form, 6 to a form Hayes divides into lettered
types (CLAIR-A 5 → Hayes 5A–C), 2 to nothing in the catalogue (CLAIR-D 12 → Hayes 120, which the
Hayes ingest lacks; AF-CUI 19/194). Three entries cite a Hayes form with another number than
their own id (CLAIR-D 12 → 120, CLAIR-D 59 → 58B, CLAIR-D 67 → 64): recorded as printed.
Dates: of 124 pairs, 33 differ by more than 25 years at the start or 50 at the end — DICOCER
(1993) often follows later work (Atlante 1981, Tortorella), so a difference is not by itself an
error in either; to be reviewed.

## Open

- Not extracted (6): CL-REC 13 (p.237), CNT-ALP 2b (252), CNT-LOC A3 (275), CNT-LOR U3 (300),
  ETRU-PEINTE Sl1 (427), GREC-OR Pl4 (444).
- Drawing boxes: from the PDF since 2026-12-01 (`drawings.py` → `evidence/drawings.yaml`: the
  vector frame above each heading, the embedded images inside it). 3,813 located; 352 entries
  print no drawing (series headings) and have no box; 18 frames unclaimed and 8 records still on
  the model's box (see `corrections.yaml` → open). Before: half the model's boxes cut the drawing,
  13% spilled into neighbours, and 761 records were a page early.
- Descriptions are the model's paraphrase and have not been reviewed.
- The class-word canonicalizer (`catalog/vessel_class.py`) leaves Greek shape names in French
  (oenochoé, pyxis, cratérisque, plémochoé, alabastre); add them to its vocabulary.
- The class word is kept as the model read it (canonicalized to English downstream); the printed
  word is in `evidence/entries.yaml` for a check.
- Date differences with Hayes: most are ordinary scholarly drift and are kept (owner, 2026-11-30).
  Extreme ones (no overlap, or ends >100 years apart), for a look: CLAIR-D 58B1 450-550 vs Hayes
  58B 290-375 (p.191); CLAIR-D 95 400-450 vs Hayes 95 500-550, Hayes "first half of sixth
  century" (p.194). Near misses, not flagged: AF-CUI 193 1-100 vs Hayes "predominantly first
  century B.C." (adjacent); CLAIR-D 89 450-520 cites 89A and B (89B 440-525 agrees).
