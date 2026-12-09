# sources/ — one folder per source

Each folder holds everything specific to ingesting one published typology: its dossier, how to
read it, what to run on the HPC, deterministic clean-up, reviewed corrections and evidence, the
generated corrected catalogue, and the PDF itself (git-ignored — see `../docs/copyright.md`).
Layout and process: `../docs/adding-a-typology.md`.

| Folder | Source | Kind | Rules | Corrections | Status |
|---|---|---|---|---|---|
| `dicocer/` | DICOCER (Lattara 6) | dictionary | yes | yes | ingested, checked against its text layer |
| `sciallano-1994/` | Sciallano & Sibella 1994 | identification guide | — | — | ingested |
| `peacock-1991/` | Peacock & Williams 1991 | monograph | — | — | ingested |
| `ettlinger-1990/` | Ettlinger et al. 1990, *Conspectus* | conspectus | — | — | ingested |
| `hayes-1972/` | Hayes 1972, *Late Roman Pottery* | monograph | yes | yes | under review |
| `keay-1984/` | Keay 1984, *Late Roman Amphorae* (BAR S196) | monograph | yes | yes | reviewed |
| `atlante-ii-1985/` | *Atlante delle forme ceramiche II* (1985): ESA, ESB, Çandarlı, Cypriot, Pontic, TSH, TSNI, thin-walled, TSI | atlas | yes | — | under review |
| `oelmann-1914/` | Oelmann 1914, *Die Keramik des Kastells Niederbieber* — p. 65 only (Typus 77) | site monograph | — | — | hand-encoded (`records.yaml`); public domain (US), whole pages shared |
| `dressel-1899/` | Dressel 1899, CIL XV 2,1, Tab. II — amphora forms 1-45 | typology plate | — | — | hand-encoded (`records.yaml`); public domain, whole page shared; image provisional |
| `marabini-1973/` | Marabini Moevs 1973, *The Roman Thin Walled Pottery from Cosa* — forms I-LXXV (+ XLII bis), drawings from the foldout | site monograph | — | — | hand-encoded (`records.yaml`) from `evidence/`; in copyright, crops |
| `kapitan-1961/` | Kapitän 1961, *Klio* 39 — the definition of Kapitän I and II (pp. 294-298) | article | — | — | hand-encoded (`records.yaml`); several drawings per type (`drawings:`); shapes rejected |
| `dragendorff-1895/` | Dragendorff 1895, *Terra sigillata* (BJb 96), Taf. I-III — forms 1-55 | typology plates | — | — | hand-encoded (`records.yaml`); public domain, whole pages shared |

```
<slug>/
  README.md  profile.yaml  run.yaml  [rules.py]  [corrections.yaml]  [evidence/]  [catalogue.md]  <file>.pdf
  ([records.yaml]: records written by hand, with `drawings:` for a form drawn more than once;
   profile.yaml `rights:` marks a shareable source)
```

The PDF's file name is the `pdf:` in `profile.yaml`. To use a distributed bundle, drop your own copy
of each PDF into its folder (or into `../corpus/`); records bind to it by checksum.
