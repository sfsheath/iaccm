# Adding a typology

Ingesting a new published typology is meant to be **a config entry, not a fork**. Per-book knowledge
lives in one `SourceProfile`; code only ever grows when a book introduces a genuinely new *render
topology* (and those are a short, finite list). This page is the runbook.

## The process — five stages, one record

Every book goes through the same stages, and every stage leaves its result in **one file per book,
`docs/sources/<slug>.md`** (the *dossier*; template below). The dossier is how the next book goes
faster: decisions are not re-derived, and lessons that recur are promoted into *Patterns and traps*
on this page.

| Stage | Who / where | Output |
|---|---|---|
| **0. Survey** | You + a chat session with the PDF (Claude or similar), helped by `iaccm survey` | Dossier §Facts, §Decisions (page ranges, layout, id convention, ware, traps) |
| **1. Encode** | Code session | `SourceProfile` in `ingest/profiles.py`, `hpc/runs/<slug>.yaml`, `docs/SOURCES.md` entry, any normalizer; dossier §Encoding |
| **2. Pilot** | HPC (or live) on ~20 representative pages | `iaccm hpc compare` output (`iaccm audit`: planned); one prompt adjustment; dossier §Pilot |
| **3. Full run + review** | HPC; you spot-check what the audit flags | `fetch --replace` into the catalogue; dossier §Run; a row in `docs/hpc.md` → Observed run times |
| **4. Eval** | You | 1–2 `eval/cases/*.yaml` identifications from this book, so identification quality is not measured on one typology only |

**Why stage 0 is a conversation.** Every book so far has needed the same judgement before any code:
where its identities are printed (headers, plate labels, a concordance table), what is a *type* and
what is a *specimen*, whether text and plates are separate, what id convention specialists cite, and
what to exclude. That is reading-and-deciding work a multimodal chat does well and a script does not.
`iaccm survey` does the mechanical part first so the conversation starts from facts:

```bash
iaccm survey corpus/<file>.pdf --pattern '^TYPE [IVXLC]+[A-Z]?$'
# → index/survey/<pdf-stem>/: contact sheets of every page, pages.tsv (text-layer stats),
#   hits.tsv (header regex hits). Git-ignored: renders never leave your machine.
```

Bring the contact sheets and 3–4 representative pages (a text page, a plate, a continuation page, the
start of the catalogue) into the conversation, settle the dossier's §Decisions, then encode.

## Review and corrections (after stage 3)

Extraction runs on an open model on the HPC (no API cost). Its output is then reviewed against
the book in chat and corrected — never by editing `bundle/catalog.jsonl` by hand:

1. Check the records against the book's own apparatus first (summary tables, concordances), then
   doubtful cases on the page images. Typical faults: facts read from a neighbouring table row,
   origins "read" from plates that state none, items from a neighbouring plate merged into a type.
2. Record each fix in `bundle/corrections/<slug>.yaml` (`catalog/corrections.py`): target a record
   (`id`) or a type and its variants (`type`); `set` / `fill` (only if empty) / `drop`; always
   `source` (the evidence: page, table, figure) and `note` (why). List what is still unresolved
   under `open`. Transcribed evidence (e.g. a summary table) goes in `docs/sources/`.
3. `iaccm apply-rules <slug>` applies the book's source rules, then the corrections (also done
   automatically by `iaccm hpc fetch`), so a later re-run is corrected the same way. Each changed
   record carries one note per correction in `FormRecord.corrections`.
4. `iaccm report <slug>` writes `docs/catalogue/<slug>.md`: the corrected catalogue for a human,
   in type order, with every correction and the open items. Regenerate it after any change.

Worked example: Keay 1984 (`bundle/corrections/keay-1984.yaml`, `docs/catalogue/keay-1984.md`).

## Patterns and traps (learned; extend as books add new ones)

- **Specimens are not forms.** Catalogue entries, numbered example drawings and find codes under a type
  are individual pieces (Hayes: "13. Athens Agora P 27055"; Keay: drawings 1–15 with codes
  "T/1/239"). Every profile must say what carries identity (a header / plate label) and that bare
  numbers do not. Symptom in a run: runs of consecutive "forms" on one page.
- **Lettered sub-types.** Fuse the letter to the parent the way specialists cite it ("Form 3C",
  "Keay XXV B"); never a bare "Type C" without its parent.
- **Continuation pages.** When an entry runs onto a page with no header, set `prev_page_context=True`
  (previous page attached as context only). Peacock needed more (`class-window`) because its
  continuation pages carry no anchor at all.
- **Text and plates in different places** (Hayes figures, Bartoloni plates, Keay overview plates):
  the halves merge only if the id is spelled identically on both — say so in the prompt, and check
  for text-only and drawing-only records after the pilot.
- **Separate numbering series collide.** Stamps/motifs vs forms (Hayes: Stamp 70 vs Form 70): give
  each series its own id prefix.
- **Two-page spreads** (Ettlinger, Keay): `page_offset=0`, PDF page numbers, `dpi=200`.
- **Poor or absent text layer** (Ettlinger none, Keay bad OCR): extract visually; `survey` reports
  this.
- **Exclude non-typology parts explicitly** in the run spec (Keay Part II, Hayes stamp pages,
  Ettlinger front matter), with the reason in a comment.
- **Cross-reference spellings vary** (Keay "XXVB" / "XXV.B" / "25B"): canonicalize in
  `retrieve/search.py::_norm` so references from other books match.
- **Ware decided per type, from evidence on some pages only** (Keay: origin on text and table
  pages, not figures): set `id_with_ware=False` + `default_ware`, so the ware never splits one type
  into several ids; on merge, an origin-backed ware beats the default.
- **Ware names**: use DICOCER's codes (A-AFR, A-BET, A-TAR, A-ORI …, all caps) whenever a ware
  matches one, so books share ware groups; list the code mapping in the dossier.
- **Fix mechanical facts in code, not the prompt.** Id spelling and code mappings (origin → ware)
  drift between page kinds however the prompt is worded. Put them in a per-book rule
  (`ingest/source_rules.py`, `SourceProfile.rules`): exact, testable, and re-applied at fetch, so
  earlier runs are corrected without re-running.
- **Whole-vessel books** (amphorae): tag every part shown plus `complete`, so a rim/toe/handle sherd
  still retrieves the type.

## Dossier template — `docs/sources/<slug>.md`

```markdown
# <Short title> — source dossier
Status: survey | encoded | piloted | ingested (<date>) · slug `<slug>` · file `corpus/<file>.pdf`

## Facts (stage 0, verified by inspection)
PDF pages, spreads?, text layer, parts of the book with PDF ranges, how identities are printed
(text headers, plate labels, tables), sub-type scheme, specimen numbering, concordances.

## Decisions (stage 0)
id convention (+ examples) · ware · granularity · page ranges in/out (+ why) · layout ·
prev_page_context · bbox choice · anything deliberately not captured.

## Encoding (stage 1)
Profile/run-spec/normalizer changes, with file paths.

## Pilot (stage 2)
Pages, counts, what went wrong, the prompt change made.

## Run (stage 3)
Date, model, GPU, record count, review notes, merged?

## Lessons
Anything that should become a Pattern above.
```

## The model

- **`src/iaccm/ingest/profiles.py`** — the `PROFILES` registry. One entry per book carries the
  scalar knobs (`slug`, `short_title`, `page_offset`, `dpi`) and a `prompt_body` describing that
  book's layout, identity scheme and metadata conventions. All entries sit on the shared
  `BASE_PROMPT`, which owns the non-negotiables (breadth-before-depth, paraphrase-don't-copy,
  archetype tagging, bbox, the copyright firewall). A new book inherits those for free.
- **`layout`** — the render topology, the *only* field that selects a code path:
  - `forms-per-page` — many numbered forms on one plate (DICOCER).
  - `entry-per-page` — one catalogue entry per page, occasionally a spread (Sciallano & Sibella).
  - `class-window` — one type per *multi-page* entry whose continuation pages have no identity
    anchor; each type is scanned out of the text layer and rendered as one multi-image call
    (Peacock & Williams). See `src/iaccm/ingest/windows.py`.

If your book fits an existing `layout`, **adding it is purely a `PROFILES` entry** — no code. Only a
truly new page topology (continuation pages with no anchor, double-page spreads read as one unit,
etc.) justifies a new `layout` value and its render branch in `ingest/pdf.py`.

## Steps (detail for stages 0–2)

1. **Drop the PDF in `corpus/`.** It stays git-ignored (copyright firewall) — never committed.
2. **Probe the text layer** to find the printed→PDF offset and the layout genre:
   ```python
   import fitz
   d = fitz.open("corpus/<file>.pdf")
   print(d.load_page(N).get_text("text")[:1500])   # eyeball a catalogue page
   ```
   The offset is `1-based PDF page − printed page` (e.g. printed 82 on PDF page 101 → `page_offset=19`).
   `render_page` is 1-based (`doc[page_pdf-1]`); a mismatch here renders the wrong page.
3. **Add a `PROFILES` entry.** Pick the `layout`; write a `prompt_body` naming this book's `ware`,
   `form_id` (the identity — a catalogue number, a type name, a class number), the section→field
   mapping (origin / contents / dates / cross_refs), and what the `bbox` drawing is. For
   `class-window`, also set `window_header` (a `^`-anchored regex with one integer capture group;
   anchor it so a running-text mention is not mistaken for a header).
4. **Add a `docs/SOURCES.md` entry** mirroring the existing blocks: short title, ingest source slug,
   offset, the `iaccm ingest …` command, and a partial type→page (or class→concordance) index.
5. **Pilot one entry**, eyeball it, then batch-ingest:
   ```bash
   iaccm ingest corpus/<file>.pdf --source <slug> --pages <small-range>      # pilot, live
   iaccm show "<an id it produced>"                                          # confirm the bbox page
   iaccm ingest corpus/<file>.pdf --source <slug> --pages <full> --batch     # full run (~50% cheaper)
   ```
   Ingest is incremental and resumable — a dropped run re-runs the same command and skips finished
   pages/classes.

## Tests that keep it honest

- `tests/test_profiles.py` — a no-model contract test runs over **every** profile automatically
  (slug self-consistent, prompt composes, offset/dpi/layout sane). A malformed new entry fails here.
- `tests/test_windows.py` — for `class-window` books, a corpus-gated test asserts the scanner finds
  the expected contiguous run of classes (the rule-2 guard against an OCR-fused header). Self-skips
  if the PDF is absent.
- `eval/ingest/<slug>.yaml` + `eval/test_ingest.py` — opt-in (`pytest -m ingest`) structural goldens:
  a few **hand-verified** classes must yield a complete record (right id, fields populated, published
  concordances present, drawing located). Hand-verify against the real book — never fabricate.
