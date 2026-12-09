# Vessel shapes from typology drawings

A wheel-made vessel is a surface of revolution, so the half-section drawn beside the axis on a
typology plate defines the whole pot. `iaccm shapes` recovers that section from each form's
drawing and revolves it into a 3D model. Everything is **scale-independent**: coordinates are
divided by the section's height, so plates without a stated scale work the same as those with
one.

## Workflow

1. **Grade** (choose which drawings to use). A grading sheet `n, source, id, grade, note` marks
   each sampled crop: **A** = full profile rim to base around an axis; **B** = partial (rim/neck,
   foot, toe); **C** = unusable (bbox misses the drawing, stamp/photo, ambiguous multi-drawing,
   rotated page). The first sheet (210 crops, 30 per source) is `.cache/grading/grades.csv`,
   made with `tmp/grade_sample.py`.
2. **Select**: ids on the command line, or `--sample N` from the sheet (stratified: one per
   source first, then random; `--grade`, `--seed`).
3. **Render** the catalogue bbox from the user's own PDF at 300 dpi, in memory
   (`shape.pipeline.render_crop`, same padding as the rest of the app).
4. **Extract** the half-section (`shape.extract.extract`):
   - ink masks: dark (Otsu) for filled sections, light for faint axes and scanned lines; keep
     the drawing nearest the crop centre;
   - **deskew** scanned plates: Hough on straight vertical runs, ±4°;
   - **axis** = the sharpest long thin vertical stroke, weighted by ink balance either side; if it
     is faint or dotted, the outer silhouette's mirror line instead (`symmetry_axis`);
   - **section side** = the side with more filled ink (mirror if it is on the right);
   - **interior**: drop long thin horizontals (rim/level lines), flood from beside the axis,
     closing the mouth with a line lowered until the flood stops leaking; widen the barrier for
     dotted outlines; a short **line drawn across the interior** (often where the neck meets the
     shoulder) is crossed to reach the neck and rim above it, unless it is filled ink (the
     closed top of a flask): flag `level_line_crossed`;
   - **wall** = ink within a thickness band of the interior; **handles** are cut away beside the
     hole (eye) they enclose; filled **toes and feet** below the interior, and a filled **rim**
     in its top 15% (a broad flange), are kept however far they reach (flag `rim_extended`);
   - **lines across the interior** are a drawing convention, not clay: ink with interior just
     above and below it (a rim line, a level line), and in a filled section a thin pen line at
     the top of the interior with interior below it (the line across the mouth at the rim's
     inner edge), are dropped from the wall (flag `interior_line_dropped`);
   - the largest closed region is the section; its full pixel contour is the polygon;
   - **handles** (`extract._handle`): each eye (a hole in the closed drawing beside the wall)
     gives one handle. Its centreline is the longest path of the skeleton of the ink round the
     eye, extended to meet the wall; thickness = 2 × median distance-to-edge along it; width from
     a separately drawn oval handle section if there is one (`width_measured`), else 1.25 ×
     thickness. Normalised with the profile into `Profile.handles`.
5. **Smooth, keeping corners** (`shape.smooth`). A traced contour steps one pixel at a time, and
   on a shallow wall those steps become rings on the model. The contour is resampled every pixel;
   **corners** are points where it turns by more than 35° within ±6 px (a pixel staircase never
   does), plus where it meets the axis; each stretch between corners is smoothed on its own
   (Gaussian, σ = 4 px) and corner points do not move; straight runs are then thinned
   (Douglas-Peucker, 0.25 px). The result stays within ~1–2 drawing-pixels of the trace (median
   under 1 px), and `Profile.corners` lists the corner points.
6. **Normalise** (`extract.normalise`): r = distance from the axis, z = height above the lowest
   point, both ÷ height → z ∈ [0, 1]; counter-clockwise; `aspect` = max diameter / height.
7. **Revolve** (`shape.revolve`): spin the closed polygon about z (96 segments) → a closed solid
   with real wall thickness, with per-vertex normals: smooth along the profile, split at its
   corners (a corner ring is doubled), so the OBJ shades smooth with crisp rims, feet and
   carinations (`revolve.vessel_mesh_smooth`). Each handle is swept as an oval tube along its centreline and
   mirrored to the opposite side (two handles, `revolve.vessel_mesh`). Written as OBJ (Blender, MeshLab, macOS Quick Look).
8. **QA**: every misfire-prone step raises a flag; an overlay of the crop (interior blue, section
   red, axis green) goes to `.cache/shapes/` for review.

## Outputs

`config.shapes_dir` (default `index/shapes/`), per source folder slug:

| file | content |
|---|---|
| `<form>.profile.json` | `shape.models.Profile` (version 2): smoothed polygon, its corners, rim/max radius, aspect, method, flags, provenance (source, page, bbox) |
| `<form>.obj` | revolved solid, height 1, axis = z, with vertex normals (`vn`) |
| `<form>.png` | normalised section + shaded render, drawn from the geometry only |
| `manifest.jsonl` | one line per attempted form: status (ok / failed / skipped), reason, flags, files |

QA overlays contain plate pixels and stay in the git-ignored `.cache/shapes/`. The profiles and
meshes are geometry, not plate images: the owner's position is that they are shareable, but they
stay in local `index/` until `docs/copyright.md` is amended to admit derived geometry to the
bundle.

## Per-source review

`sources/<slug>/shapes.yaml` is the reviewed record for a source:

```yaml
section_side: left          # optional: the side the book always draws sections on
rejected:                   # forms whose tracing was judged unusable: never modelled or shown
  "Italian terra sigillata Conspectus B 3.1": "foot/base type: partial profile, not a whole vessel"
drawing:                    # optional: which drawing to model, for a form with several
  "Kapitän II": 0           # 0 = the main drawing (source), n = the n-th of FormRecord.drawings
```

**Forms with several drawings.** A record's `drawings` (further drawings of the same form, beside
its main `source`) are each traced; the one ranked best by `pipeline._score` is modelled and the
profile records which (`Profile.drawing`; flag `best_drawing`). Ranking: a plausible trace (at most
two handles, a drawn axis), then a section reaching the axis, then traced handles, then fewer
doubtful flags, then height. QA overlays: `<form>.qa.png` for the main drawing, `<form>.d<n>.qa.png`
for the others. Kapitän 1961 (hatched sections with the inside fluting ruled across the interior)
showed the extractor reading hatching as dozens of handles: such sources are a known gap.

Workflow for a source: `iaccm shapes --source <slug>`, review the QA overlays in
`.cache/shapes/<slug>/` (and the previews), list every bad tracing under `rejected`, run again.
Only forms that are modelled ("ok") and not rejected reach the browser.

Plates printed **sideways** are a catalogue fact, not a shape fact: set `source.rotate` (degrees
counter-clockwise: 270 = turn 90° clockwise) for those records in the source's
`corrections.yaml`. Every crop then stands upright — the browser's drawing and thumbnails, the
static build, identification, and `iaccm shapes`.

## In the catalogue browser

`iaccm browse` (live server and static build) shows every model as a live 3D object, always
marked **3D · auto** / "Automatically generated" with the note that it was traced by computer and
not checked by a specialist:

- home page: the number of models, in the catalogue's stats line (a page showing every model
  at once was dropped: with hundreds of live models it hung the browser);
- list views (source, ware, search): a **3D** column with a small turning model beside the
  record, and the badge in the row;
- record page (`#model`): a large model under the drawing — drag to rotate freely (trackball), Reset view (or double-click) to reset, download as
  OBJ, method, max diameter ÷ height, extraction notes in words.

The browser reads `manifest.jsonl` (only "ok" forms) and the profile JSON; `browse/shape3d.js`
spins the half-section in the page with Canvas 2D — no mesh files, no WebGL, no libraries, so it
works offline and in the static build. A running server picks up a new `iaccm shapes` run by
itself.

## Flags

`mirrored`, `deskewed`, `hairlines_removed` (thin strokes joined to a filled section — stamps,
tool marks — dropped), `symmetry_axis`, `weak_axis`, `outline` (wall is a single line, no filled
section), `mouth_lowered` (rim tip may be clipped), `handle_removed`, `handles_modelled`, `extra_ink` (much ink outside
the wall discarded), `open_base` (section does not reach the axis at the bottom: fragment, open
toe, or a toe the extractor missed), `other_half` (outline drawing: the other half was traced
because its handle could be followed). Definitions: `shape.extract.FLAGS`.

Handles in outline drawings (2026-12-06, revised 2026-12-08): a handle drawn as a hollow band
opens into the body, so the interior flood fills the band around the eye. An eye is now taken as
outside the wall when it lies outside the interior's core (the interior without strips narrower
than a handle band) on most of its rows; in an outline drawing (no filled section) the flooded
band is also removed from the interior. An outline drawing whose traced half yields no handle is
retried on its other half. Dressel's Tab. II went from 8 to 24 of 28 models with handles. The
full DICOCER rerun (2026-12-08): no model lost or failed; 79 gained handles, 14 of them false
(decoration, a flange, a knob), now dropped in review (below); LUIS 94's handle, lost in the
first version, is back.

Review can also keep a model but drop its handles: `no_handles: {form id: reason}` in
`sources/<slug>/shapes.yaml` (flag `handles_dropped`).

## Run

```bash
uv pip install -e ".[shape]"
iaccm shapes --sample 10                 # from .cache/grading/grades.csv, grade A
iaccm shapes "Keay IV" "A-ORI Lra7"      # specific catalogue ids
iaccm shapes --source ettlinger-1990     # every record with a drawing in one source
pytest tests/test_shape.py               # synthetic drawing, no PDFs
```

## Pilot (2026-11-30): 10 A-grade drawings, 7 sources

9 modelled, 1 failed. Reviewed against the QA overlays:

| form | source | result |
|---|---|---|
| A-ORI Lra7 | DICOCER | good body; solid toe not joined (`open_base`) |
| Conspectus 3.1 | Ettlinger | good, foot ring kept |
| Form 62, Form N | Hayes | good (scanned, deskewed) |
| Keay IV | Keay | good, toe kept; handle cut |
| Class 29 | Peacock | good; handle cut |
| Ramón 25, Dressel 12, Africaines cyl. | Sciallano | good via symmetry axis (faint dotted axes); last is outline-only |
| ESB Hayes 17B | Atlante | **failed**: stippled outline leaks; axis is at the crop edge |

### Ettlinger, all forms (2026-11-30)

235 records with drawings: **98 modelled and accepted**, 95 rejected in review
(`sources/ettlinger-1990/shapes.yaml`), 42 failed to extract. Rejected: the B-series foot types
(partial profiles by design), drawings cut by the crop, crops holding the wrong drawing, stamps
traced as wall, and plates whose floor centre is not drawn (e.g. 11.1). Four plates are printed
sideways (Forms 7, 10, 11, 12; PDF pp. 37, 39-41) and are turned upright by `source.rotate` in
`corrections.yaml`; 7.1, 7.2, 10.1, 12.1 and 12.5 model well once upright.

### Hayes, African Red Slip Ware (2026-12-01)

165 ARS records with drawings: **64 modelled and accepted**, the rest rejected in review
(`sources/hayes-1972/shapes.yaml`) or not traceable. Hayes's plates crowd several drawings into
each box, so the commonest rejection is a crop whose central drawing is another form (Hayes labels
a drawing below it); others are rouletting/stamps traced as wall and the rim line across the
mouth traced as wall (a closed top). Four plates are printed sideways (PDF pp. 124, 128, 188, 194)
and are turned upright by `source.rotate` in `corrections.yaml`.

### Sciallano & Sibella, amphorae (2026-12-01)

82 traced, **73 accepted**, 71 with modelled handles (`sources/sciallano-1994/shapes.yaml`).
Handles appear in the OBJ, the preview and the live browser viewer. Limits: ring or "ear"
handles (Brindisi, Dressel 20/23) come out as rings; handles drawn without a visible eye, or
whose eye is open to the wall, are not modelled (the wall is still clean).

### DICOCER, African amphorae A-AFR (2026-12-01)

39 records: **30 modelled and accepted, 25 with handles**. DICOCER places each drawing on the
page as its own embedded image of ~110 × 320 px (~150 dpi), so resolution is fixed by the book;
rendering at 300 dpi only upsamples it. The catalogue's drawing boxes are estimates that often
start below the rim or land on the caption; the crop now snaps to the embedded figure under the
box (`pipeline.snap_to_figure`, flag `figure_snapped`). That took A-AFR from 19 to 30 good models.
Rejected (`sources/dicocer/shapes.yaml`): entries drawing only a 1:10 rim fragment (3/5, 56; also
61c, 61d, 64 fail to trace), a dotted (restored) body (8a), a tilted two-drawing scan (25/2).
Snapping never fires on scanned plates (Keay, Hayes: one image holding many drawings) or on the
1×1 mask patches Keay's pages carry.

### Cross-references as a second drawing (2026-12-01)

DICOCER's A-AFR numbers are Keay's types: an entry classed "Keay 1984" with no number now links
to that Keay type (`sources/dicocer/rules.py`, `keay_ref`), so 31 of the 39 A-AFR forms link to
Keay (8 before). Tracing both sides of a link and comparing the normalised outer profiles:
- matched pairs agree to 5-11 % mean radius deviation (A-AFR 35b / Keay XXXV B 5.6 %);
- a truncated crop on either side shows ≥ 30 % (A-AFR 60 / Keay LX, 55 / LV A) — a usable QA
  signal;
- but a different type scores the same as a match (A-AFR 35a / Keay LXI A 9.4 %): for cylindrical
  amphorae the body silhouette does not discriminate. The types differ in rim, neck and toe —
  where a 150 dpi drawing is weakest and Keay's variant drawings (often rim sections only) are
  strongest.

So a cross-reference is evidence about a model, not a replacement for it: each model stays traced
from its own record's drawing.

## What makes a good model

From the pilot, Ettlinger, Hayes, Sciallano and A-AFR runs, in order of how often each decided
the outcome:
1. **The crop holds exactly one complete drawing** — rim to base, touching the axis. Most failures
   are crops (cut rims, captions, a neighbour's drawing, whole plates), not tracing.
2. **A filled section**, not an outline or stipple; restored (dashed, dotted) parts are not taken
   as observed.
3. **Upright, with an axis drawn** (or a symmetric silhouette to find one).
4. **Enough pixels for the diagnostic zone**: the body survives 150 dpi, a rim profile does not.
5. **Nothing drawn across the interior or wall** (rouletting, stamps, level lines) — handled with
   flags, but each one is a chance to misfire.

Candidate next steps for the capability (not built):
- a per-model quality score from the flags plus cross-source agreement, shown in the browser and
  used to choose which drawing of a type to model first;
- snapping catalogue drawing boxes to embedded figures at ingest (DICOCER), so browser crops gain
  too;
- rim-detail models: the high-resolution rim section from a cross-referenced drawing (Keay)
  scaled onto the body of a low-resolution complete profile, shown as a composite and labelled
  with both sources;
- an archetype per type: the median normalised profile across agreeing drawings, from all
  sources.

The browser honours a source's `rejected` list at once (no re-run needed).

Known gaps: Atlante's stippled drawings; Hayes's dark rim lines across the mouth; toes drawn solid but separated from a thin-line wall;
multi-drawing crops where the wrong drawing is nearest the centre; dashed restored parts are
treated as observed.
