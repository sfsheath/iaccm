# Atlante delle forme ceramiche II (1985) — source dossier

Status: **text and plates extracted (2026-11-30); checked; ready to merge** · slug
`atlante-ii-1985` · kind atlas · PDF in this folder (git-ignored)

*Atlante delle forme ceramiche II. Ceramica fine romana nel bacino mediterraneo (tardo ellenismo
e primo impero)*, Enciclopedia dell'Arte Antica, Rome 1985. (The file arrived named
"Carratelli_1981…": it is volume II, 1985, not volume I, 1981 — the late-Roman volume that
DICOCER cites for ARS, which we do not have.)

## Facts

- 736 PDF pages, A4, **scanned with no text layer**. OCR'd here (tesseract 4, Italian,
  2026-11-30) into an invisible text layer: the PDF in this folder is that OCR'd copy. The OCR
  is good, but the typeface's **old-style numerals** are often misread ("80-120" → "So-Iz0",
  "40C" → "4oC", "11" → "II"), so OCR'd numbers are evidence, never copied into records.
- Front matter PDF 1–12; text PDF 13–415; "TAVOLE" PDF 416; plates I–CLIX as caption page +
  drawing page pairs, PDF 417–734 (caption = 417 + 2 × (plate − 1)); errata 735–736.
- **Printed page = PDF − 12, 11, 10, 9** by range: the scan lacks three pages (printed ~105–108,
  184, ~354–365; none in a form catalogue). Computed in `rules.py`.
- Nine typologies, each with its own numbering (printed pages):

  | Section (author) | Printed | Headings | Id in the catalogue |
  |---|---|---|---|
  | Eastern Sigillata A (J. W. Hayes) | 9–48 | FORMA 1–65, 101–116 | `ESA Hayes 42` |
  | Eastern Sigillata B (Hayes) | 49–70 | FORMA 1–100 (B1 1–50, B2 51–100) | `ESB Hayes 60` |
  | Çandarlı (Hayes) | 71–78 | Forma A 7, L 19, H 3 (series A, L = Loeschcke, H) | `Çandarlı L19` |
  | Cypriot Sigillata (Hayes) | 79–91 | Forma P 1–P 59 | `Cypriot Sigillata Hayes P14` |
  | Pontic Sigillata (Hayes) | 92–96 | Tipo A, B … | `Pontic Sigillata Hayes A` |
  | Terra sigillata ispanica (M. A. Mezquíriz) | 97–174 | FORMA 1–… (plain 142ff., decorated 166ff.) | `TSH Mezquíriz 15/17` |
  | Terra sigillata nord-italica (L. Mazzeo Saracino) | 175–230 | numbered entries "6. Forma <other typology>"; decorated Forma 1 D … | `TSNI Mazzeo Saracino 6`, `… 1D` |
  | Ceramica a pareti sottili (A. Ricci) | 231–358 | Tipo 1/1 … (= Marabini, Mayet) | `Thin-walled Ricci 1/23` |
  | Terra sigillata italica (G. Pucci) | 359–410 | Forma I–XXXVII… | `TSI Pucci X` |

- Entry form (text): small-caps heading, italic label, description, Diametro, **Prototipo.**
  (type specimen + plate reference), **Cronologia.**, **Datazione:** line, Altri esemplari.
- Plate captions: "1. Forma 42. Prototipo. (Antioch IV.1, tav. V, 446k). Pag. 33." — each
  drawing's form, whether it is the prototype, and the text page.

## Decisions (2026-11-30, with the owner)

- Slug `atlante-ii-1985`; the OCR'd PDF moved here as `Atlante_II_1985_Ceramica_fine_romana.pdf`.
- Ids: the citation each field uses, keeping the author where that is simple (table above).
  Wares: the abbreviations (ESA, ESB, Çandarlı, Cypriot Sigillata, Pontic Sigillata, TSH, TSNI,
  Thin-walled, TSI).
- Text pages first; the plates as a second section, read as caption + drawing pairs.

## Encoding

- `profile.yaml`: `forms-per-page`, next-page context, PDF page numbers, `id_with_ware: false`;
  the prompt warns about the old-style numerals.
- `rules.py`: ware from the PDF page range; id from the printed heading (OCR-digit fixes, author
  prefix); printed page from the PDF page.
- `textlayer.py` → `evidence/entries.yaml` (509 headings found by OCR, 26 with an uncertain
  digit; 53 Datazione lines, 17 with clean years) and `evidence/plates.yaml` (1,453 drawing
  items on 134 plates, 274 prototypes, each with its form and text page). For the review.
- `run.yaml`: one section, `Text`, 238 pages (the nine form catalogues).

## Plates

The drawings are on plates, a caption page facing a drawing page. The profile's `plates:` block
(code: `PlatePairs` in `ingest/profiles.py`) reads each caption page (PDF 417, 419 … 733) with
the next page in one call: the forms come from the caption, the boxes from the drawing page, and
the record points at the drawing page. One record per distinct form, boxed on its "Prototipo"
drawing. `run.yaml` section `Plates` (159 calls). `evidence/plates.yaml` lists every drawing's
plate, number, form and text page, to check the run against.

## Runs

- 2026-11-30, `Text` (238 pages), Qwen 3.5-122B on Torch, next-page context: 877 records, no
  failed page; 856 after `rules.py` (ESA 84, ESB 71, Çandarlı 24, Cypriot 59, Pontic 14,
  TSH 86, TSNI 50, Thin-walled 419, TSI 49). Fixes made in `rules.py` from this run: section
  headings read as forms dropped ("FORME RARE E DUBBIE"); Pontic types are Hayes's numerals
  I–XIII (+ A, B); TSNI plain forms take the first typology named in the heading
  (`TSNI Goud. 7`, `TSNI Drag. 17A`), because the first version of the digit repair garbled
  those names on Torch (rules also run at ingest) — the garbled ids are read back; ESA's
  lettered "forme rare e dubbie" are `ESA Hayes rare h`. 270 records have no date (to review).
- 2026-11-30, `Plates` (159 caption + drawing pairs, one call each), Qwen 3.5-122B: 1,101
  records, all with a box. Against the caption OCR (`evidence/plates.yaml`): the boxed drawing
  is the caption's "Prototipo" in 160 of 189 checkable cases (85%). Rules added from this run:
  Pucci's varieties `TSI Pucci III var. 2`; Ricci numbers without the printed equivalences
  ("1/100 = MAYET XVIII" → `1/100`); ESA `rare a` / `tarda a`; TSH `37 tarda A`, `1 decorata`;
  dropped as not forms: decoration motifs, kiln plans, moulds, rim fragments (Tav. CXXXIV),
  "orli diversi", a kiln waster; a type or variety with no date takes its form's.
- Text + plates after `rules.py`: **957 records** (ESA 125, ESB 82, Çandarlı 28, Cypriot 68,
  Pontic 16, TSH 90, TSNI 51, Thin-walled 361, TSI 136); 87% with a drawing, 72% dated; 687 of
  the 776 text forms have a drawing (their own or a type's). Ids stable on re-application.

## Open

- Dates: 20 filled from the Cronologia text (`corrections.yaml`, 2026-11-30); now 713 of 950
  dated (75%). Most of the rest are undated in the Atlante itself; partial dates and unread
  headings are listed in `corrections.yaml` → open.
- 15% of prototype boxes are on another drawing of the same plate; boxes not otherwise audited.
- Odd ids to check: `TSH Mezquíriz 372`, `TSH Mezquíriz 37b`. (The lost-slash Ricci ids on
  plate PDF 698, `21391` etc., are now read as `2/391` and merged: 950 records.)
- Descriptions are the model's paraphrase, not reviewed.
