# Ettlinger *Conspectus* (1990) — ingest plan

Status: **ingested** (235 records). Written as the ingest plan before the build; kept as the
record of the assessment and the modelling decisions agreed in conversation.

Source file: `sources/ettlinger-1990/ettlinger-conspectus.pdf` — Ettlinger et al. 1990, *Conspectus formarum terrae
sigillatae italico modo confectae* (the standard typology for Italian terra sigillata / Arretine,
ITS). Series: Materialien zur römisch-germanischen Keramik, Heft 10.

## Context / why

Italian terra sigillata is a core fineware family the tool needs to identify against. Ettlinger is
the reference typology for it. This plan captures how to ingest it and — the substantive decision —
**how to model its granularity** (type level vs. specific example), which the owner cares about and
which generalizes to other typologies.

## Source facts (verified by inspection)

- **113 PDF pages, each a scanned two-page spread** (verso + recto side by side).
- **No text layer at all** — 0 extractable characters on every page; a pure image scan with **no OCR**
  (unlike Peacock, which had garbled-but-present OCR). Large landscape format (~1160×828 pt).
- **Multilingual** entries (German / English / French depending on contributor).
- Structure:
  - **Front matter (~PDF pp. 1–28):** essays (production, chronology, mineralogy). **Not catalogue —
    exclude from ingest.**
  - **Form catalogue (~PDF pp. 29–98):** one **Conspectus Form per spread** — descriptive text
    (Distribution / References / Production / Date / Concordances) on the left page; the **Tafel**
    (plate) of numbered profile drawings on the right. Form number is a visible header on both halves.
    NB: plate numbers lag form numbers by one ("Form 10" on "Tafel 9"). ~50 numbered Forms, then a
    named **R-series** (Aco beakers, etc.) near p. 95.
  - **Back matter (~pp. 99–113):** bibliography, concordances.

## Ingest fit — verdict

Ingests well; structurally the **cleanest book yet** (one complete form per page). Two implications:

- **No new render topology / no new code.** It maps onto the existing **`entry-per-page`** layout
  (one record per PDF page = one spread = one form), exactly like Sciallano: `page_offset = 0`, pass
  PDF/spread page numbers. The `class-window` topology built for Peacock **cannot** be used (it scans
  the text layer for headers; there is none) — and isn't needed, since each form is self-contained on
  one spread. So Ettlinger is a **config addition (an `ettlinger-1990` `SourceProfile`)**, validating
  the "render topology is the only thing that forks code" architecture.
- **Extraction is 100% visual** (our pipeline already renders + reads images), so the missing text
  layer does not block reading — but see "prerequisite" below for what it *does* affect.

## The granularity decision (the substantive part)

The typology's granularity is **Form X.Y** (e.g. `18.2`). The **third decimal** (`18.2.2`) is a
**specific example/instance** drawing, not a distinct type.

Agreed model — keep identity and instance in **separate fields**, never merged into the id:

| Fact | Field | Rationale |
|---|---|---|
| `Conspectus 18.2` (the type) | `form_id` → `id` | Identity. Must be stable so sherds matching 18.2 dedupe to one record and retrieve together (breadth invariant). |
| `18.2.2` (nearest/representative example) | `SourcePointer.item_label` (existing field: "item number within the plate") + its `bbox` | An instance pointer, not identity. **No schema change needed.** |

- **One record per X.Y type.** Do **not** emit one record per example (`18.2.1/.2/.3`); summarize the
  example range in `description`, set `item_label` to the representative example, `bbox` to its drawing.
- **Display composes** the two: `"Conspectus 18.2 (nearest example 18.2.2)"`. Putting the example in
  the `id` would fracture identity (same type via different example → different record) — forbidden.
- **Identification-time "nearest example" is a runtime LLM choice** ("if it seems right to the LLM" —
  owner). It is *enabled* by records carrying `item_label`/variant info; add a light, **optional**
  output-format hint in identification guidance so the agent *may* phrase a conclusion as
  "Conspectus 18.2 (nearest example 18.2.2)" when confident — natural, not forced.

### Per-source output guidance is already built in
`SourceProfile.prompt_body` (composed into `BASE_PROMPT` by `build_prompt()`) is the per-source seam
that already defines `form_id` differently per book (DICOCER = catalogue no.; Sciallano = type name;
Peacock = "Class N"). Ettlinger's `prompt_body` simply specifies: `form_id` = `"Conspectus X.Y"`
(two-level type granularity); third-decimal numbers are example drawings → `item_label`, not records.

## Profile spec (to implement)

`profile.yaml` in this folder (originally a `PROFILES` entry in code):
- `short_title = "Ettlinger Conspectus 1990"`, `layout = "entry-per-page"`, `page_offset = 0`
  (pass PDF/spread page numbers, like Sciallano), `dpi ≈ 180–200` (large pages, small reference text).
- `prompt_body`: ware = "Italian terra sigillata" (ITS / Arretine); `form_id` = `"Conspectus X.Y"`;
  third-decimal = example → `item_label` + representative `bbox`; sections → `description` /
  `origin` (where stated) / `date_start`/`date_end`; **Concordances → `cross_refs`** (Goudineau,
  Haltern, Dragendorff, Oxé, etc.); multilingual text is fine, read visually; one record per type.
- Ingest only the catalogue spreads (exclude front-matter essays and back-matter bibliography).

## Prerequisites / open items

- **Pin the exact catalogue PDF page range** (where Form 1 starts, where the R-series ends) and
  **locate the base-forms plate** — because there is no text layer, this must be **eyeballed**, not
  scanned. Quick visual pass before writing the profile.
- **Base-forms (foot/base) synoptic plate** — a part-typology plate that does **not** fit one-form-
  per-record. Handle specially in a later pass; it is the same shape of problem as the deferred
  "part-qualified entry" modelling (cf. DICOCER `bord` → interim `"amphora rim"`). **Out of scope for
  the first Ettlinger pass.**
- The X.Y.Z example handling overlaps that same future "sub-variant / part view" modelling; the
  `item_label` approach above is the pragmatic interim that needs no schema change.

## Verification (when built)

- Pilot one form spread: `iaccm ingest sources/ettlinger-1990/ettlinger-conspectus.pdf --source ettlinger-1990
  --pages <spread>` → confirm one record, `id` = `"...Conspectus 18.2"`, `item_label` = the example,
  `cross_refs` populated, then `iaccm show "<id>"` renders the correct plate drawing (validates
  offset + bbox-page).
- Add a corpus-gated / opt-in ingest-quality golden once a real form is verified by hand.
- `ruff` + `mypy` + `pytest` clean.
