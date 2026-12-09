# IACCM — repo guide for agentic coding

**Identifying Archaeological Ceramics in the Central Mediterranean.** A local-first,
open-source, multimodal tool that identifies ceramic sherd photos against user-supplied typology
PDFs, working the identification in dialog with the user.

## Read first

- `docs/method.md` — the identification **cascade** and output format. The *product logic* the
  agent implements; keep code behavior aligned with it.
- `docs/copyright.md` — the **firewall** around source PDFs. Non-negotiable.
- `docs/adding-a-typology.md` — adding a source: **setup in chat → processing on Torch →
  post-processing in chat**, and the patterns/traps learned so far. Everything specific to one
  source is in `sources/<slug>/` (README dossier, profile.yaml, run.yaml, rules.py,
  corrections.yaml, evidence/, catalogue.md, the git-ignored PDF); read its README before touching it.
- `docs/shapes.md` — recovering scale-independent profiles and 3D models from the drawings.
- `docs/SOURCES.md` — the typology page index (DICOCER form → printed page). Ingest turns this
  kind of mapping into the structured catalog.
- `docs/typologies/*.md` — per-category diagnostic keys. **Generic, timeless process only** — no
  dated entries, no per-find "user correction" notes. Specific identifications/corrections live as
  regression cases in `eval/cases/*.yaml`, never as prose here (these docs ship to the world).

## Architecture (where things go)

| Concern | Module | Notes |
|---|---|---|
| Settings / paths / model provider | `src/iaccm/config.py` | pydantic-settings, reads `.env`, paths relative to a configurable root. Model policy (owner, 2026-11-30): open weights by default; Claude where an open model would really get in the way. Ingest: open weights only (`ingest_provider` vllm, Qwen 3.5-122B). `ui`/`id`: Claude by default, Featherless Qwen models as the alternative |
| Model access | `src/iaccm/model/` | `base.py` ABC + `openai_client.py` (vLLM on Torch for ingest, Featherless, Ollama, any OpenAI-compatible) / `anthropic_client.py` (identification default); prompted-JSON structured output |
| PDF → records | `src/iaccm/ingest/` | PyMuPDF render, OCR fallback, structured extraction |
| Form catalog + archetypes | `src/iaccm/catalog/` | one record per published form; profile archetypes |
| Candidate retrieval | `src/iaccm/retrieve/` | structured filter + vector + archetype funnel |
| Dialog/agent | `src/iaccm/agent/identify.py` | cascade of up to three model calls per turn: triage → text-only drawing shortlist (`_pick_drawings`; skipped when the shown candidates fit the drawing cap, falls back to ware-stratified order on failure) → part-bounded rank against the drawings. Triage can end the turn early (empty read, or a "which part is it?" question). Category keys via `guidance.py`; human-in-the-loop in the UI |
| UI | `src/iaccm/ui/app.py` | Gradio workbench |
| Catalogue browser | `src/iaccm/browse/` | `iaccm browse --serve`: stdlib local server; `index.py` (families, cross-refs resolved via `ref_key` + profile `cite_as`, search), `pages.py`, `server.py`. Generated 3D models (`index/shapes/`) appear as live, "automatically generated" models via `shape3d.js` (models page, list column, record page). Drawing crops on demand from the user's PDFs, loopback only (`/crop` is 403 otherwise) |
| Vessel shapes | `src/iaccm/shape/` | `iaccm shapes`: drawing crop → normalised half-section (`extract.py`, `models.Profile`) → revolved OBJ (`revolve.py`); `pipeline.py` wires catalogue + PDFs, writes `index/shapes/` + QA overlays in `.cache/shapes/`. See `docs/shapes.md` |
| CLI | `src/iaccm/cli.py` | `iaccm survey`, `iaccm ingest`, `iaccm ui`, `iaccm browse`, `iaccm rebuild-browser`, `iaccm id`, `iaccm merge-catalog`, `iaccm shapes` |
| HPC ingest (the ingest path) | `src/iaccm/hpc.py`, `hpc/` | `iaccm hpc …`: Torch GPU jobs run the live ingest path against vLLM (`--provider vllm`, Qwen 3.5-122B); run specs in `sources/*/run.yaml`; see `docs/hpc.md`. **Ingest uses open-weight models only** (owner, 2026-11-30); Claude's role in ingest is setup and review in chat, not extraction |

## Hard rules

1. **Copyright firewall.** Never commit, bundle, or export source PDFs or plate images. PDFs
   (`sources/*/*.pdf`, `corpus/`) and rendered crops stay git-ignored. The shareable artifact is the index bundle (facts +
   archetypes + page pointers), never the plates. See `docs/copyright.md`.
2. **Breadth before depth — never prune a candidate set on a lossy signal.** Founding bug: a
   ware (CLAIR-C) was dropped because a text search for "couvercle" missed a line-wrapped
   description, so the correct form (Dn9.11) was never rendered. Retrieval must enumerate the
   *full* candidate set for a part-type across all wares; the model compares within it; a
   verification step confirms the conclusion was checked against the whole set, not a subset.
3. **Model does constrained comparison, not recall.** Always ground the model in retrieved plate
   pages and the user's notes. Never ask it to name a type from memory.
4. **Ask the human for the discriminator.** When candidates differ on one feature (everted vs.
   plain rim), the agent asks rather than guesses.
5. **No hardcoded paths or providers.** Everything from `config`. The repo must run unchanged
   after being moved to a different directory.

## Conventions

- Python ≥3.13, typed, `pydantic` models for all cross-module data (catalog records, candidates,
  identification results). `ruff` + `mypy` clean.
- Deterministic, testable seams: ingest and retrieval runnable headless for `eval/`.
- Every correction/identification becomes an `eval/cases/*.yaml` regression case.

## Run / test

```bash
uv pip install -e ".[dev]"
pytest                 # unit + eval static checks (free: case format, catalogue ids, retrieval)
iaccm eval             # live eval: one real identification per eval/cases/*.yaml (up to 3 model calls each)
iaccm eval --static    # the free checks only; `pytest -m live` is the pytest form of the live eval
iaccm ingest sources/<slug>/<file>.pdf --source <slug>
iaccm ui
iaccm browse --serve   # local catalogue browser (http://127.0.0.1:7870/)
```

**Owner shorthand.** "Rebuild browser" (in any chat) = run `iaccm rebuild-browser`: it re-applies
every source's `rules.py` + `corrections.yaml` to `bundle/catalog.jsonl`, rewrites each
`sources/<slug>/catalogue.md`, and prints per source records / dated / with drawing / cross-refs
resolved. Report that table and the diffstat. A running `iaccm browse --serve` reloads by itself;
otherwise tell the owner to run `iaccm browse --serve --open` on his machine. Not a mandatory step
after every change, and never commit or push for him.

**File deletion (owner, 2026-12-06).** The owner wants deletion enabled for the whole `iaccm`
folder in every session. The app grants it per session only, so at the start of any session that
works in this folder through the desktop bridge, request delete permission for the `iaccm` root
once, before other work (it also lets git remove its own lock files). Still delete only what a
task needs; scratch goes in `tmp/`.

The bar for "it works": index/prompt/model changes still pass `iaccm eval` (case format and pass
bar: `src/iaccm/evals.py`).

## Direction (future goal, owner 2026-12-02)

IACCM is heading towards **one integrated tool** for real archaeological work, not a collection
of separate tools. Laying the foundation for it should come sooner rather than later; new work
should move towards it, not add another separate front end. The aim is a robust, well-built
system with room for future development built in.

- **One user tool, three ways in:** the typology browser, identification from a photo, and live
  identification from the camera (`docs/plans/live-camera.md`). They share one catalogue,
  shape profiles, copyright firewall and **one identification record format** (photo and camera
  produce the same record), and the user moves freely between them (identify → open the record
  → its variants and cross-references → back; from a form, "compare with this sherd").
- **One local server and one web interface.** Today there are two (Gradio for identification,
  the stdlib `browse` server). Consolidate on the browse server, which the camera mode's custom
  JS needs anyway; identification moves into it, and Gradio is retired or kept only as a
  developer test bench. Porting identification comes before the camera work.
- **The split is by audience, not feature.** The user tool (browse, identify, records) reads
  what the curator side produces: ingest on Torch, corrections, `rebuild-browser`, `shapes`,
  `eval`, which stay CLI and chat-driven.
- **One shell, separate modules.** `browse/`, `agent/`, `shape/`, `retrieve/` stay separate,
  with clear interfaces; integration means a shared shell and shared data models, not one large
  module.
- **Degrade, don't split, offline:** browsing and local outline matching work offline;
  model-backed identification needs the network (Claude) or a local model. The tool reports
  which modes are available rather than becoming separate tools.
- **Packaging later:** one app (Electron or Tauri) wrapping one server plus a bundled Python
  runtime, when the tool goes to users outside the project. Keep the interface plain HTML/JS so
  wrapping is a packaging job, not a rewrite.

## Status

The scaffold moves (config/provider seam, ingest, catalog + archetypes, breadth-enforcing
retrieval, the triage → shortlist → rank cascade) are built. Open item: add the founding-bug
regression case `eval/cases/dn9_11_lid.yaml` (CLAIR-C Dn9.11 lid) and make it pass `iaccm eval`.
