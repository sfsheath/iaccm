# Live camera identification — plan

Status: **planned** (2026-12-02), not built. Implementation to come; no code without the owner's
go-ahead.

## Goal

A working archaeological tool for the finds lab: the user holds a sherd in front of the computer's
camera and sees, over the live video, profile drawings of the forms it could be. **The user picks.**
The tool assists; it does not decide.

## Principles

1. **The user makes the call.** Candidates are shown; the user accepts one, rejects them, or says
   "none of these". No automatic identification is recorded as final.
2. **Simple as possible.** One-time setup, then hold up a sherd, see candidates, pick, next. Some
   loss of accuracy is acceptable for that simplicity.
3. **Enough signal to start showing profiles.** The camera reading only orders candidates and sets
   the size they are drawn at. It never removes a candidate (hard rule 2: no pruning on a lossy
   signal).
4. **Name the discriminator.** When the leading candidates differ on one feature (everted vs. plain
   rim), say so, so the call is fast and defensible (hard rule 4).

## How it works

- **What the camera sees.** The user holds the sherd with the **break facing the camera**, rim
  up. The break is the section, the thing the typology drawings show, so the comparison is
  outline against outline, with no 3D reconstruction needed.
- **What it is compared with.** The normalised half-sections from `iaccm shapes`
  (`index/shapes/<source>/<form>.profile.json`), drawn as outlines, our own geometry, never plate
  crops (copyright firewall).
- **Scale: one-time calibration.** On first use the user holds an everyday object of known size
  (a bank card, 85.60 × 53.98 mm; fallback a named coin) **where they will hold sherds**. That
  sets mm per pixel for that camera at the user's natural holding distance. Stored per camera,
  with a "recalibrate" button. After that the only instruction is "hold the sherd where you held
  the card." Expected error around ±20–30%: enough to draw candidates at roughly the right size
  and to order them loosely by wall thickness and feature height.
- **Rim diameter.** The break does not show it. Optional user input (rim chart); never required.
- **Matching** runs locally and cheaply on the live frame (contour of the section → comparison
  with the profiles that ignores scale, plus loose size ordering). The model (the existing triage →
  shortlist → rank sequence) runs only on a captured frame, never per frame.

## Workflow at the bench

1. Calibrate once (card).
2. Choose the part type, or let triage ask (rim / base / handle / body).
3. Hold up the sherd. The detected outline is shown; the user can tap to fix it if dirt, glove or
   lighting confused it.
4. Candidate profiles are drawn over the video at calibrated size; the user can nudge scale and
   rotation to check a fit by eye. A side panel lists candidates with source, ware, date and the
   feature that separates the leaders.
5. Pick one / "none of these" (flagged for later) / add notes. Next sherd.

## Record of each identification

Per sherd: captured frame, detected outline, calibration used, candidates shown (in order), the
user's pick or "none", notes, timestamp. This is the working record for publication, and each
pick can become an `eval/cases/*.yaml` regression case. Frames are the user's own photos;
nothing from the plates is stored.

## Stages

1. **Snapshot input.** A webcam capture fed into the existing identification cascade as an
   ordinary photo. Small; proves the capture path.
2. **Live overlay with user alignment** (the target). Calibration, outline detection, candidate
   profiles over the video, pick and record. Ordered by outline fit and size, not cut.
3. **Better automatic ordering**, only if stage 2 shows a need: angle search for rims not held
   level, a second view for diameter, learned outline features.

## Dependencies and risks

- **Profile coverage** decides what can be shown. As of 2026-12-02, `index/shapes/` profiles are
  uneven across sources (many for DICOCER, Ettlinger, Hayes; few for Keay and Peacock; none for
  Atlante II). Forms without a profile still appear in the list, using the archetype silhouette
  or text, so coverage gaps never hide a candidate.
- **Stance.** Users will not hold rims exactly level; alignment by the user (stage 2) absorbs it.
- **Lab conditions.** Mixed light, dusty or worn breaks, gloves: outline detection must tolerate
  them or yield to user correction.
- **Camera focus.** Fixed-focus laptop cameras blur close up; calibration at the user's own
  distance sidesteps most of this, but an external webcam may be advisable.
- **Platform.** Gradio is awkward for live overlays; a plain page (camera API + canvas) served
  locally, like `iaccm browse --serve`, is the likely home.
- **Prior art.** ArchAIDE (EU, c. 2016–19) did photo-based sherd recognition including from
  profiles; read its evaluation before stage 3.

## Open decisions (settle with the owner before code)

1. Host: new page under the browse server, or a separate `iaccm camera` command.
2. Calibration objects offered (card only, or card + coin list).
3. Record format and where it lives (per project/site folder? exportable CSV/JSONL?).
4. Whether "none of these" frames feed a review queue.
