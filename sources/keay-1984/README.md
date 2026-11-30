# Keay 1984, *Late Roman Amphorae in the Western Mediterranean* — source dossier

Status: **merged** (2026-11-23) · slug `keay-1984` · file
`sources/keay-1984/Keay_1984_Late Roman amphorae in the Western Mediterranean.pdf` (BAR International Series
196, 2 parts in one PDF)

## Facts (stage 0, verified by inspection)

- 563 PDF pages, **scanned two-page spreads**. A poor OCR text layer exists (521 pages with text;
  e.g. "numbe~", "betwen") — not reliable for identity; extraction is visual.
- Parts (PDF pages):
  - 1–54: front matter, introduction, history of research, site plans, site-code key (T/1, E/P …).
  - **55–63: overview plates** — whole-vessel drawings labelled "TYPE XXV.B", "TYPE XXIIIBis"…
  - **64–213: typology** — per type: "TYPE N" heading (Roman numeral), "Variant A/B…" sub-headings,
    sections Rim / Foot / Fabric / Epigraphy / Origin and content / Dating Evidence; figure pages
    headed "TYPE XXVA" (numeral + variant letter fused) with numbered specimen drawings and a caption
    of find codes ("1. B/2/9; 2. T/1/239 … FIG. 77").
  - **214–217: summary table** — type → date → origin, Types I to XCII.
  - 219–563: Part II — economic analysis, distribution tables, find catalogue, photo plates.
- Types I–XCII; some with many variants (Type XXV: A–Z.4), some with "bis" (XXIIIBis).
- Already cited across the catalogue (Peacock, Sciallano, Hayes cross_refs) in mixed spellings:
  "Keay XXVB", "Keay XXV.B", "Keay XXX B", "Keay LXII.A", "Keay 1984 type LIII"; recent literature
  also uses Arabic numerals ("Keay 25B").

## Decisions (stage 0)

- **id**: `Keay <Roman> <variant>`, e.g. `Keay XXV B`; no-variant types `Keay XXV`; extra
  markers kept (`Keay XXV Z.3`, `Keay XXIII bis`). The id carries **no ware prefix**
  (`id_with_ware=False`): the same spelling on text, figure, overview and table pages so all four
  merge into one record per variant, whatever ware each page inferred.
- **Granularity**: the variant (XXV B) where Keay defines variants, else the type. Numbered
  drawings and find codes are specimens, never records.
- **ware** (owner's decision): DICOCER ware codes, all caps as in the rest of the catalogue.
  Default `A-AFR`, unless the text directly states another origin for the type: Baetica `A-BET`,
  Lusitania `A-LUS`, Tarraconensis `A-TAR`, Gaul `A-GAUL`, Italy `A-ITI` (imperial-period Italic),
  East Mediterranean `A-ORI`, any other `A-ROM`. "Not known" or no origin on the page keeps the
  default; the region itself is kept in `origin`. Sharing codes with DICOCER puts Keay types in the
  same ware group as DICOCER's records for retrieval. Only text and
  summary-table pages state origins; on merge, the ware from a record that carries an origin beats
  a defaulted one (`catalog/models.py::_merged_ware`), so the summary table (origin for every
  type) settles each type's ware. No `--ware` override in the run spec.
- **Pages**: 55–217 only (Part I typology + summary table). Excluded: 1–54 (intro, site codes),
  219–563 (Part II).
- **Layout**: `forms-per-page` with `prev_page_context=True` (variant text and figures run across
  spreads), `page_offset=0`, `dpi=200`.
- **bbox**: on a type figure, the first numbered drawing under the variant heading (usually a rim —
  what a sherd is matched against); on overview plates, the whole vessel. A record holds ONE drawing:
  whichever page merges first wins. Known limitation — see Lessons.
- **Cross-references**: Keay spellings canonicalized for matching (`retrieve/search.py::_canon_keay`:
  XXVB = XXV.B = XXV B = 25B → `keay 25b`).

## Encoding (stage 1)

- `profile.yaml` (this folder): the Keay prompt, `id_with_ware: false`, `default_ware: A-AFR`
  (both `SourceProfile` fields added for Keay).
- `src/iaccm/ingest/pdf.py::_to_record`: honours those two fields.
- `src/iaccm/catalog/models.py::_merged_ware`: origin-backed ware wins on merge.
- `sources/keay-1984/run.yaml`: sections `Pilot` (55-57, 63-65, 114-119, 214-217) and `Typology`
  (55-217).
- `src/iaccm/retrieve/search.py`: `_canon_keay` in `_norm` (+ tests in `tests/test_retrieve.py`).

## Pilot (stage 2)

2026-11-23, Qwen3.5-122B-A10B on 2×B200 (preemptible), 16 spreads, ~13 min incl. model load.
100 records raw → 97 after the source rules.

Worked: Type XXV variants A–Z extracted cleanly; **no record for any numbered specimen drawing or
find code**; Baetica / Tarraconensis / East Mediterranean origins recognised; overview plate, text,
figure and table pages of Type I merge into `Keay I A` / `Keay I B`.

Went wrong (prompt alone did not hold), fixed **in code**, not the prompt
(`rules.py` in this folder):
- id spelling drifted by page kind: `Keay IA` (overview, table) vs `Keay I A` (figures);
  `XXIIIBis` / `XXIII Bis` / `VBis` → `keay_form_id` canonicalizes to `Keay I A`, `Keay XXIII bis`.
- ware judged wrongly from origin (Mauretania → A-ROM; Kos → A-AFR) → the model now only reports
  `origin`; `amphora_ware_from_origin` maps it to a DICOCER code.
- a variant drawn only on an overview plate (`Keay XIII C`) has no origin → takes its type's ware
  (`group()` in `rules.py`, applied after merging, at fetch/compare).
Rules also run at `iaccm hpc fetch` / `compare`, so runs made before a rule existed are corrected
without re-running.

Still to watch in the full run: cross_refs only 4% (concordances are mostly in the introduction,
PDF 1–54, which is excluded — consider adding the history-of-research pages); 46% unknown part is
table-only types with no drawing in the pilot; bboxes reported on summary-table page 217 rows
should be spot-checked (after merging: `iaccm show "Keay XCI"`).

## Run (stage 3)

2026-11-23, section Typology (PDF 55–217, 163 spreads), Qwen3.5-122B-A10B, 2×B200 (gb004),
preemptible. Submitted 15:42, running 15:51, pages from 15:53, finished 15:58 (~33 spreads/min).
Timing also logged in `docs/hpc.md` → Observed run times.

Results (after source rules): 266 raw → **246 records**; **91 of 93 types** (I–XCIII; LXXXIII and
LXXXVII missing — LXXXVII is in the summary table p.216, LXXXIII not found in the OCR); 91% with a
drawing box, 61% dated, 50% with cross_refs, 2% unknown part. Wares: A-AFR 182, A-BET 37,
A-ORI 19, A-TAR 5, A-LUS 1, A-ITI 1, A-ROM 1 (origin "Spain").

Rules extended after this run (`rules.py`): `Variant A` / `Var. A` → letter; `LIV/Bis A` →
`LIV bis A`; `Z/1` → `Z.1`; `Similar to IIIA` / `IIIA Sim.` → `III A sim.`; numbered variants →
`var. N`; `misc.`; origins "Southern Spain" → A-BET, "Catalunya" / "Local" → A-TAR, Nabeul and
other Tunisian sites → A-AFR.

Left for review (not of the canonical shape): `Keay III/V`, `Keay III/V Var.` (Keay's combined
group — probably legitimate), `Keay VI Africana IIC` (probably Type VI + its Africana
concordance — now a rule: id `Keay VI`, "Africana IIC" moved to cross_refs), `Keay Dressel 7-11`
(a comparison drawing, p.80 — not a Keay type; excluded from the merge).

**Merged** 2026-11-23: 244 records (Pilot + Typology, rules applied) → catalogue 1189 → 1433.
Previous catalogue: `index/catalog.before-keay.jsonl`. Cross-typology links (Keay VI ↔ Africana II
↔ Peacock 34 ↔ A-AFR 2c) are for the concordance: `docs/plans/concordance.md`.

## Lessons

- One drawing per record is a real limit here: Keay variants are told apart by rim, while overview
  plates show whole vessels. Multiple drawings per record (rim + whole vessel) would serve both rim
  sherds and complete-profile comparison.
