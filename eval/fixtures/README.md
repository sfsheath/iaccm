# eval/fixtures/

Sherd photographs referenced by `eval/cases/*.yaml`. One directory per case, named after the case
id, holding the views that case lists under `images:`

```
ars_hayes_67/
  01_plate.jpg
```

The path is never sent to the model (only the image bytes are), so a directory may be named after
the identification.

Keep these reasonably small. Real photos of correctly-identified sherds double as a visual
reference library over time, so it is fine to commit modestly-sized fixture images — but never
commit anything derived from copyrighted typology plates (see `../../docs/copyright.md`).

A case whose photo is absent is skipped by the live eval, not failed.
