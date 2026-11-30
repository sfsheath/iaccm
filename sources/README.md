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

```
<slug>/
  README.md  profile.yaml  run.yaml  [rules.py]  [corrections.yaml]  [evidence/]  [catalogue.md]  <file>.pdf
```

The PDF's file name is the `pdf:` in `profile.yaml`. To use a distributed bundle, drop your own copy
of each PDF into its folder (or into `../corpus/`); records bind to it by checksum.
