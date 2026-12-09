# Kapitän 1961, *Klio* 39 — source dossier
Status: hand-encoded (2026-12-07) · slug `kapitan-1961` · kind article (amphora types defined in a wreck report)

G. Kapitän, "Schiffsfrachten antiker Baugesteine und Architekturteile vor den Küsten
Ostsiziliens. Ergebnisse der archäologischen Taucharbeiten bis 1960", *Klio* 39, 1961, 276-318.
The original definition of **Kapitän I** and **Kapitän II** ("Typ I", "Typ II"), in the section
on Marzamemi I (pp. 294-298). The rest of the article (marble cargoes, Marzamemi II ambo,
resin analyses) is not typology.

## Facts (verified by inspection)

- PDF `Kapitan_1961_Klio_39.pdf` (git-ignored): 43 pages, single pages, text layer good. Printed p. 276 = PDF
  p. 1 → `page_offset: -275`.
- Kapitän numbers the types himself. The later names come from here, not from his 1972 Ognina
  paper (Recherches sur les amphores romaines, 243-252), where the two related types appear
  unnumbered, Fig. 4 resembling II and Fig. 5 resembling I.
- **Typ I** (text p. 296): the bulk of the Marzamemi I amphora finds. Neck fluted on the inside
  only, tapering very slightly towards the shoulder; rounded, weakly profiled lip; handles rising
  with a slight S-curve and turning below lip height, oval to circular section. Spike toes (by
  fabric and count) belong to it; the wall runs into the toe with no mark or angle. Fabric
  reddish brown, tempered, small blue-grey quartz grains; finer and less red than II. Compared
  with Dressel 17 (body) and "Rhodian" necks (Ilot de Bagau).
- **Typ II** (text pp. 296-298): few examples (two necks with handles, a small neck fragment, two
  handle fragments). Conical neck fluted inside and out, narrowing towards the mouth; handles a
  long oval in section with a hint of a ridge, rising above lip height; lip angular and
  constricted. Complete examples elsewhere have a slender top-shaped body ending in a hollow foot
  (Agora P 25674, Robinson K 113; Gerasa; a neck at Syracuse; Bosporan and Romanian finds).
- Date (Kapitän, with reservation): both types contemporary, about the 3rd century AD, the date
  resting mainly on the comparanda for II. Origin: probably the eastern Mediterranean.
- Figures (1:5, 10 cm scale bar on the drawings):

  | Page (PDF) | Figure | What | Use |
  |---|---|---|---|
  | 293 (18) | Abb. 2 | Typ I neck, photo | no (photo) |
  | 293 (18) | Abb. 4 | Typ I toe, photo | no (photo) |
  | 295 (20) | Abb. 1 | Typ I necks and handles, sections, with handle sections | **yes: Typ I drawing** |
  | 295 (20) | Abb. 3 | Typ I toe, section | **yes: Typ I toe** |
  | 295 (20) | Abb. 2 | Dressel 17 (Dressel's table) | no (comparandum) |
  | 295 (20) | Abb. 4 | Ilot de Bagau neck, after Benoît | no (comparandum) |
  | 297 (22) | Abb. 1a, 1b | Typ II necks, sections; 1a with handle and handle section | **yes: Typ II drawings** |
  | 297 (22) | Abb. 2 | Typ II neck, photo | no (photo) |
  | 297 (22) | Abb. 3 | Athens Agora P 25674, photo | no (owner, 2026-12-07: not Kapitän's drawing) |
  | 287 (12) | Abb. 3 | Isola delle Correnti toe | no (not assigned to I or II) |

## Decisions (owner, 2026-12-07)

- **Hand-encoded** `records.yaml`, no Torch run: two types on three pages, like Oelmann and Dressel.
- ids `Kapitän I`, `Kapitän II`; `cite_as: ["Kapitän", "Kapitan"]`.
- ware `A-ORI` (Kapitän: probably eastern; DICOCER's A-ORI Kap1/Kap2); dated 200-300 ("about the
  3rd century", with Kapitän's reservation; the date rests on the comparanda for II).
- **Drawings: Kapitän's own section drawings only** (not the photos, not the Agora amphora, not
  the Dressel 17 or Bagau comparanda). The main drawing is a **neck** for both types. All the
  other drawings of the type are kept as further drawings (`drawings:` in records.yaml, a new
  `FormRecord` field for this source), shown in the browser; `shapes` picks the drawing that
  traces best.
- Abb. 1a / 1b are printed side by side with one caption ("1a + b"). Kapitän says the neck in
  Abb. 1b keeps little of its lip, so **1b is the left drawing** (handle section beside it, lip
  broken) and **1a the right** (full constricted lip). 1a is Typ II's main drawing.
- Parts: I → rim, handle, toe; II → rim, handle (the hollow foot is known only from complete
  examples elsewhere, so it is stated in the description and attributes, not read from a drawing).
- cross_refs: Typ II's comparanda as printed (Agora P 25674, Robinson 1959 K 113, Kraeling 1938
  Gerasa, Zeest 1960). Typ I: none; Kapitän's comparisons (Dressel 17 body, "Rhodian" necks) are
  in the description, since he says the details differ.
- Rights: in copyright (Klio, Akademie Verlag). Crops only; no `share: pages`.

## Encoding

- `profile.yaml`: `page_offset: -275`, `layout: entry-per-page` (not run), `cite_as`.
- `records.yaml`: two records. Boxes measured from the pages at 150 dpi (each drawing's ink,
  handle sections included, figure numbers and scale bars out), checked on an overlay.
  - Kapitän I, S. 295: main = Abb. 1 left neck; further = Abb. 1 middle neck, lower neck,
    handle; Abb. 3 toe.
  - Kapitän II, S. 297: main = Abb. 1a; further = Abb. 1b.
- Code added for this source (general, not source-specific): `FormRecord.drawings`; hand records
  read `drawings:`; the browser shows further drawings (`/crop?id=…&d=n`, static build too);
  `iaccm shapes` traces every drawing and models the best (`pipeline._score`), pinnable in
  shapes.yaml (`drawing:`); the browser links "Kapitän 2" = "Kapitän II" and records named after
  a Kapitän type (Sciallano's "Amphore orientale Kapitän 2") to the type.

## Links

DICOCER A-ORI Kap1 → Kapitän I. Kapitän II is cited by DICOCER A-ORI Kap2, Keay XII ("Kapitan
II"), Peacock & Williams Class 47, and Sciallano's "Amphore orientale Kapitän 2" (by its name).
Concordance rows proposed in `docs/plans/concordance.md`.

## Shapes (2026-12-07)

Both rejected (`shapes.yaml`). Kapitän draws fragments with hatched sections and the inside
fluting ruled across the interior half; the extractor reads the hatching as handles (23-43 on the
Typ II necks) and closes broken necks to the axis. Best trace for I is the toe, a partial profile.
No 3D model for either.

## Open

- Kapitän 1972 (Ognina, *Recherches sur les amphores romaines* 243-252) shows the related types
  unnumbered (Fig. 4 ~ II, Fig. 5 ~ I): a further source if wanted.
