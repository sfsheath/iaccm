# Concordance ("the mapper") — linking one type across typologies

Status: **planned** (2026-11-23), not built. Owner decision: **DICOCER is the key**.

## Problem

The same type exists in several books under different ids, with no link between them. Africana II
("Africano grande") as of 2026-11-23:

| Book | Record id | Its own cross_refs |
|---|---|---|
| DICOCER | `A-AFR 2a` … `A-AFR 2d` | "africano grande", "Keay 1984 types IV-V" |
| Sciallano & Sibella | `Amphore africaine Africaine II` | — |
| Peacock & Williams | `Roman amphora Class 34` | "Africana II 'Grande'", "Beltrán 56", "Keay IV-VII" |
| Keay | `Keay IV` … `Keay VII` | "Africana Grande", "Africana IIC" / "IID", "Beltran 56" |

`cross_refs` are free text: they only boost retrieval order, cannot say "Keay VI is a sub-type of
Africana II", carry no preferred name, and disagree with each other (Keay VI = IIC or IID?).

## Principles

1. **DICOCER is the key.** A concept is keyed by its DICOCER id (`A-AFR 2c`), so the DICOCER
   name reads as the default name everywhere. DICOCER ids already encode much of the concordance:
   `A-AFR 2a–2d` = Africana II A–D; `A-AFR 25/1`, `35a`, `55`, `61a` follow Keay's numbering;
   `A-AFR Tr1–Tr3` = Tripolitana. Families get a DICOCER-style key without the letter
   (`A-AFR 2` = Africana II), even where DICOCER has no record at that level.
2. **Fallback key** when DICOCER has no equivalent: the id from the most-cited typology for that
   material (usually Keay for Late Roman amphorae, Hayes for ARS, Conspectus for Italian sigillata),
   flagged `dicocer: false`, so these are easy to find and re-key if DICOCER coverage is added.
3. **Book ids never change.** `Keay VI` stays Keay VI. The concordance is a layer over the
   catalogue, not a rename of it.
4. **The owner decides equivalences.** Code proposes from printed cross_refs and from DICOCER's
   own numbering; a specialist accepts, edits or rejects. Equivalences are scholarly judgements
   (rule 3: the model does not recall them).
5. **Facts only → shareable.** Committed alongside `bundle/catalog.jsonl`.

## Data — `bundle/concordance.yaml`

```yaml
- key: A-AFR 2                         # DICOCER id (family level, synthesized)
  dicocer: true
  label: "Africana II (Africano grande)"   # common name shown next to the key
  aliases: ["Africana II", "Africano grande", "Beltrán 56", "Ostia III"]
  children: [A-AFR 2a, A-AFR 2b, A-AFR 2c, A-AFR 2d]
  members:
    - {record: "Roman amphora Class 34",          relation: same}
    - {record: "Amphore africaine Africaine II",  relation: same}
    - {record: "Keay IV",  relation: narrower}   # pending: which of 2a–2d each Keay type is
    - {record: "Keay V",   relation: narrower}
    - {record: "Keay VI",  relation: narrower}
    - {record: "Keay VII", relation: narrower}
  notes: "Keay VI extracted as both IIC and IID — decide."

- key: A-AFR 2c
  dicocer: true
  label: "Africana II C"
  parent: A-AFR 2
  members:
    - {record: "A-AFR 2c", relation: same}      # the DICOCER record itself
```

Relations: `same` (equivalent), `narrower` (member is a sub-type of the concept), `broader`,
`related` (overlap, not equivalence). `parent` / `children` give the hierarchy.

## Build order

1. **Proposer** — `iaccm concordance propose [--ware A-AFR]`. Inputs: every record's cross_refs,
   plus DICOCER's numbering. Normalizes citations (Keay numerals, already in
   `retrieve/search.py::_canon_keay`; Africana II/2; Beltrán/Beltran; Dressel/Dr.; ranges "Keay
   IV-VII" → IV, V, VI, VII), clusters records that cite each other or the same alias, and attaches
   each cluster to a DICOCER key when one matches. Writes `index/concordance/proposals.yaml`
   (git-ignored) with the evidence for every link (record, page, the citation text).
2. **Review** — the owner (with a chat session drafting, like stage 0 of adding a typology) turns
   proposals into `bundle/concordance.yaml`. Start with A-AFR (Africana I–IV, Tripolitana, the
   Keay-numbered Late African types), then A-BET, A-ORI.
3. **Checker** — `iaccm concordance check`: every key that claims `dicocer: true` exists in the
   DICOCER records (or is a family of them); every member record exists; no record `same` in two
   concepts; aliases unique. Runs in `pytest`.
4. **Use** (in this order, each small):
   - display: candidate lines show the key, e.g. "Keay VI — A-AFR 2 (Africana II)";
   - boosts: an alias in the user's words ("africano grande") boosts every member;
   - retrieval: members of one concept share drawing slots instead of competing;
   - conclusions at the level the evidence supports (`A-AFR 2` when IIA–IID cannot be separated),
     book ids listed beneath;
   - eval: a case may expect a concept key; any member counts.

## Open decisions (owner)

- Depth of the first pass: A-AFR only, or A-AFR + A-BET + A-ORI?
- Fallback keys: confirm "most-cited typology" per family (Keay / Hayes / Conspectus).
- Whether families without a DICOCER record (`A-AFR 2`) are acceptable as synthesized keys.

## Notes for whoever resumes this

- Keay was merged into `bundle/catalog.jsonl` on 2026-11-23 (244 records; backup of the previous
  catalogue in the git-ignored `index/catalog.before-keay.jsonl`). Its cross_refs are the richest
  input for the proposer (50% of Keay records have some).
- Peacock and Sciallano still use non-DICOCER ware names (`Roman amphora`, `Amphore africaine`);
  the concordance makes that less urgent but the planned full re-ingest should map them.

## Name links in the browser (2026-11-30)

Separate from the concordance: the browser links a printed reference to the records that carry
the **same name** (`browse/index.py`, `ref_key`). That is identity, not equivalence, so it needs no
owner review. Rules: accents folded; one key per author ('Goudineau'/'Goud.', 'Dragendorff'/
'Drag.', 'Ritterling'/'Ritt.'; 'Dr.' left alone, it is also Dressel); Pucci forms in Arabic or
Roman; 'Pucci 10,3-8.10' links each Atlante variety named. Resolution rate of cross_refs
(2026-11-30): Conspectus 29% (was 6%), Hayes 31%, Peacock 32%, Keay 11%, DICOCER 6%,
Atlante 3%. Most misses cite works not in the catalogue (Mayet, Marabini, Lamboglia, Morel,
Arcelin, Py, Ostia, Atlante I 1981) or are bibliography (plate/figure refs), not type names.
Next gains need new sources (Atlante I for DICOCER's African refs; Mayet/Marabini for
thin-walled) or concordance rows (e.g. Conspectus 'Mazzeo N' ↔ TSNI).

## Proposed rows: Kapitän I-II / Niederbieber 77 (2026-12-06, for the owner)

Not applied; for the owner's decision when `bundle/concordance.yaml` is built. Name links already
connect the records that print "Niederbieber 77" (DICOCER A-ORI Kap2, Peacock & Williams Class 47,
Keay XII) to Oelmann's record.

| From | Relation | To | Evidence |
|---|---|---|---|
| A-ORI Kap2 (DICOCER) | same | Niederbieber 77 | DICOCER Class. ref. cites Kapitän 1961 II, Niederbieber 77 |
| Roman amphora Class 47 (Peacock & Williams) | same | A-ORI Kap2 | P&W cite Kapitän II and Niederbieber 77 |
| Amphore orientale Kapitän 2 (Sciallano) | same | A-ORI Kap2 | the name; Sciallano cites Agora K 113, as DICOCER does |
| Keay XII | related | A-ORI Kap2 | Keay cites "Neiderbieber 77" and Kapitan II for his type XII; check whether same |
| Kapitän II (Kapitän 1961) | same | A-ORI Kap2 | the defining source (2026-12-07); DICOCER, Keay, P&W and Sciallano's name link to it |
| Kapitän I (Kapitän 1961) | same | A-ORI Kap1 | the defining source; DICOCER cites "Kapitän 1961 type I" |
