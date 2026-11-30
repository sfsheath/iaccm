# Hayes 1972, *Late Roman Pottery* — source dossier

Status: **ingested and under review** (2026-11-30) · slug `hayes-1972` · kind monograph ·
PDF `Hayes_1972_Late Roman Pottery.pdf` (this folder, git-ignored)

The fuller description (ware sections, why the ware is forced) is in `docs/SOURCES.md` → Hayes 1972.
This dossier records what is specific to the ingest; it was written at the migration to
`sources/` from the decisions and review made in chat.

## Facts

- 527 PDF pages, fully scanned, **no text layer**: read visually. Printed page = PDF page − 26
  (checked at printed 14, 112, 210, 324).
- Text catalogue pages: bold `FORM N` headers, a description, a numbered list of dated specimens,
  often a "Suggested date" at the end — which can fall on the **next** page when the specimen list
  runs over. Figure plates, interspersed, label drawings `FORM N`.
- The **ware is a section**, never printed on the page; **form numbers repeat across wares**
  (ARS Form 8 ≠ Late Roman C Form 8).

## Decisions

- id `<ware> Form N[letter]` ("African Red Slip Ware Form 8A"); sub-types fused ("Form 3F");
  "var." one spelling; Hayes's own combined headings kept (14/17, 27/31, 32/58, 50A/B, 50B/64,
  2/3B, 183/184 checked on the page).
- Ware forced per section (`run.yaml`). ARS decoration/stamps (printed 211–302) excluded.
- Gaulish Terra Sigillata Grise and Other Late Roman Wares: no numbered forms → no records
  (owner's decision, 2026-11-30); their sections stay in `run.yaml` but yield nothing kept.
- Specimens are summarized into one date range per form, never emitted as forms.

## Encoding

- `profile.yaml`: `forms-per-page`, `prev_page_context` (specimen lists run over pages with no
  header) and `next_page_context` (the date often follows on the next page — added 2026-11-30).
- `rules.py`: printed page from the PDF page; specimen ids (`Form 12.1`) folded into the form;
  `Form 3 Type F` → `Form 3F`; `var.`.

## Run

- 2026-11-29/30: re-ingest with claude-opus-4-8 via the Batch API (a one-off script, `ingest_hayes.sh`, removed after use — in git history; staged then
  swapped in): 466 records. A one-off — Claude is not the default extractor.
- 2026-11-30: African Red Slip Ware re-run on Torch with Qwen 3.5-122B and next-page context
  (`iaccm hpc run hayes-1972 --section "African Red Slip Ware" --redo`) to recover dates; results
  to be compared with the Claude records before anything is merged.

## Review

See `corrections.yaml` (method, 10 verified date fills, open items) and `catalogue.md`.
Open: 127 undated form records; 91B/C, 103A/B, 104A/B unchecked; Tripolitanian dating; ARS
drawing coverage not sampled.
