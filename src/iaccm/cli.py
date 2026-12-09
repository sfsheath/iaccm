"""Command-line entry points: ``iaccm ingest``, ``iaccm show``, ``iaccm ui``, ``iaccm browse``,
``iaccm id``."""

from __future__ import annotations

from pathlib import Path

import typer

app = typer.Typer(help="Identifying Archaeological Ceramics in the Central Mediterranean")


@app.callback()
def _main(
    log_level: str = typer.Option(
        None, "--log-level", help="Console/file log level: DEBUG|INFO|WARNING|ERROR (default .env)."
    ),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Shorthand for --log-level DEBUG."),
) -> None:
    """Configure logging once for every command (console + rotating file under index/logs/)."""
    from .log import setup_logging

    setup_logging("DEBUG" if verbose else log_level)


# Shared model-provider overrides (keys live in .env per provider, e.g. ANTHROPIC_API_KEY /
# FEATHERLESS_API_KEY). Reused across commands so provider choice is a per-run CLI flag.
_PROVIDER_OPT = typer.Option(
    None, "--provider",
    help="Model provider for this run: anthropic | featherless | ollama | vllm | openai "
    "(default .env).",
)
_MODEL_OPT = typer.Option(None, "--model", help="Model name override for this run.")


def _parse_pages(spec: str) -> list[int]:
    """Parse a printed-page spec like '185-189' or '185,187,190' or '185' into a list of ints."""
    pages: list[int] = []
    for part in spec.replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            lo, hi = part.split("-", 1)
            pages.extend(range(int(lo), int(hi) + 1))
        else:
            pages.append(int(part))
    return pages


@app.command()
def ingest(
    pdf: Path,
    pages: str = typer.Option(
        ...,
        "--pages",
        help="Printed page range, e.g. '185-189'. For class-window sources (e.g. peacock-1991) "
        "this is the range SCANNED for class headers; each class found is ingested as one window.",
    ),
    source: str = typer.Option(
        "dicocer", "--source", help="Profile slug: 'dicocer' | 'sciallano-1994' | 'peacock-1991'."
    ),
    ware: str | None = typer.Option(
        None,
        "--ware",
        help="Force this ware onto every form in the range — for section-organized books whose "
        'ware is not printed on the page (e.g. hayes-1972: --ware "African Red Slip Ware").',
    ),
    page_offset: int | None = typer.Option(None, help="Override the profile's printed→PDF offset."),
    dpi: int | None = typer.Option(None, help="Override the profile's render DPI."),
    batch: bool = typer.Option(False, "--batch", help="Use the Batch API (~50% cheaper; async)."),
    resume: bool = typer.Option(
        True, help="Skip pages already done in a prior run; --no-resume redoes the whole range."
    ),
    provider: str | None = _PROVIDER_OPT,
    model: str | None = _MODEL_OPT,
    workers: int = typer.Option(
        1, "--workers", min=1,
        help="Concurrent model calls on the live path (e.g. 8 against a vLLM server). Default 1.",
    ),
) -> None:
    """Read a page range of a typology PDF into the catalog (one record per form).

    The ``--source`` profile supplies the short title, page offset, DPI and the layout-specific
    extraction prompt. Adding a new typology is a profile entry, not a code change.

    Ingest is incremental and resumable: each page is saved to the catalog the moment it is read,
    and finished pages are recorded so an interrupted run (e.g. a dropped connection) picks up where
    it left off without re-spending — designed for low-bandwidth field use.
    """
    from .catalog.store import CatalogStore
    from .ingest.pdf import (
        checksum,
        extract_forms,
        extract_forms_batch,
        load_done_pages,
        mark_page_done,
        progress_path,
    )
    from .ingest.profiles import get_profile

    try:
        profile = get_profile(source)
    except KeyError as e:
        typer.echo(str(e))
        raise typer.Exit(1) from None
    if page_offset is not None:
        profile = profile.model_copy(update={"page_offset": page_offset})

    printed = _parse_pages(pages)
    cs = checksum(pdf)
    typer.echo(f"checksum: {cs}")
    prog = progress_path(profile.slug, cs)
    done = load_done_pages(prog) if resume else set()
    if done:
        typer.echo(f"resuming: {len(done)} page(s) already done — skipping them")
    typer.echo(f"reading {profile.short_title} pp.{printed[0]}–{printed[-1]} (source={source}) …")

    from .config import get_settings
    from .model import get_model_client
    from .model.anthropic_client import AnthropicClient

    m = get_settings().model  # ingest: open weights only, unless --provider/--model say otherwise
    client = get_model_client(provider=provider or m.ingest_provider, model=model or m.ingest_name)
    typer.echo(f"model: {client.model_name} ({type(client).__name__})")
    if batch and not isinstance(client, AnthropicClient):
        typer.echo("note: the Batch API is Anthropic-only — using the live path for this provider.")
        batch = False

    store = CatalogStore()
    total = sum(1 for _ in store)
    new = 0
    gen = (
        extract_forms_batch(
            pdf, profile, printed_pages=printed, dpi=dpi, skip_page_pdfs=done,
            ware_override=ware, client=client,
        )
        if batch
        else extract_forms(
            pdf, profile, printed_pages=printed, dpi=dpi, skip_page_pdfs=done,
            ware_override=ware, client=client, workers=workers,
        )
    )
    for printed_page, page_pdf, recs in gen:
        if recs:
            total = store.merge(recs)  # checkpoint to disk (atomic) before marking the page done
            new += len(recs)
        mark_page_done(prog, page_pdf)
        typer.echo(f"  page {printed_page}: {len(recs)} form(s) [saved; catalog={total}]")
    typer.echo(f"done; {new} form(s) this run; catalog holds {total} → {store.path}")


@app.command()
def survey(
    pdf: Path = typer.Argument(..., help="The typology PDF (normally under corpus/)."),
    pattern: str = typer.Option(
        None, "--pattern", help=r"Regex for type headers to locate, e.g. '^TYPE [IVXL]+[A-Z]?$'."
    ),
    dpi: int = typer.Option(16, "--dpi", help="Thumbnail resolution for the contact sheets."),
) -> None:
    """First look at a new typology PDF: contact sheets, text-layer stats, header hits.

    Stage 0 of docs/adding-a-typology.md. Writes to the git-ignored index/survey/<pdf-stem>/."""
    from .config import get_settings
    from .ingest.survey import summary, survey_pdf

    out = get_settings().index_path / "survey" / pdf.stem
    typer.echo(summary(survey_pdf(pdf, out, pattern=pattern, dpi=dpi)))


@app.command()
def show(
    form_id: str,
    pdf: Path = typer.Option(None, help="Override source PDF (else resolved by checksum)."),
    dpi: int = 200,
    open_: bool = typer.Option(False, "--open", help="Open the rendered image in the OS viewer."),
) -> None:
    """Render a form's profile crop (or whole page) from its locator — proves the pointer."""
    from .catalog.store import CatalogStore
    from .ingest.pdf import find_source_pdf, render_region

    rec = next((r for r in CatalogStore() if r.id == form_id), None)
    if rec is None:
        typer.echo(f"no catalog record for {form_id!r}")
        raise typer.Exit(1)
    src = rec.source
    if src is None or src.page_pdf is None:
        typer.echo(f"{form_id!r} has no page pointer")
        raise typer.Exit(1)
    pdf_path = pdf or find_source_pdf(src.checksum, src.source_file)
    if pdf_path is None:
        typer.echo("could not resolve the source PDF (checksum not matched in corpus); pass --pdf")
        raise typer.Exit(1)
    out = render_region(pdf_path, src.page_pdf, src.bbox, dpi=dpi, rotate=src.rotate)
    kind = "crop" if src.bbox else "whole page"
    where = f"{src.figure_label or ''} {src.item_label or ''}".strip()
    typer.echo(f"{form_id}: rendered {kind} ({where or 'page ' + str(src.page_pdf)}) → {out}")
    if open_:
        typer.launch(str(out))


@app.command(name="apply-rules")
def apply_rules(
    source: str = typer.Argument(..., help="Profile slug, e.g. hayes-1972."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Show the changes without writing."),
) -> None:
    """Re-apply a source's deterministic rules (``sources/<slug>/rules.py``) and its reviewed
    corrections (``sources/<slug>/corrections.yaml``) to the records already in the catalog — so a
    rule or correction added after an ingest fixes existing records without a re-ingest. Touches
    only that source's records (matched by short title). Atomic write."""
    from .catalog.corrections import apply_corrections, corrections_path
    from .catalog.store import CatalogStore
    from .ingest.hand_records import load_hand_records, records_path
    from .ingest.profiles import get_profile
    from .ingest.source_rules import apply_source_rules, rules_path

    try:
        profile = get_profile(source)
    except KeyError as e:
        typer.echo(str(e))
        raise typer.Exit(1) from None
    if not any(p(profile.slug).exists() for p in (rules_path, corrections_path, records_path)):
        typer.echo(f"{source} has no source rules, corrections or hand records — nothing to apply.")
        return
    store = CatalogStore()
    records = list(store)
    stored = [r for r in records if r.source and r.source.short_title == profile.short_title]
    hand = {r.id: r for r in load_hand_records(profile)}  # records.yaml: added or replaced
    mine = [r for r in stored if r.id not in hand] + list(hand.values())
    fixed = apply_corrections(profile.slug, apply_source_rules(profile.slug, mine))

    before = {r.id: r.model_dump() for r in stored}
    after = {r.id: r.model_dump() for r in fixed}
    changed = [i for i in after if i in before and after[i] != before[i]]
    renamed = sorted(set(before) - set(after))
    added = sorted(set(after) - set(before))  # hand records new to the catalogue (or renamed)
    typer.echo(
        f"{profile.short_title}: {len(stored)} record(s) → {len(fixed)}; "
        f"{len(changed)} changed in place, {len(renamed)} id(s) renamed or merged"
        + (f", {len(hand)} from records.yaml." if hand else ".")
    )
    fields: dict[str, int] = {}
    for i in changed:
        b, a = before[i], after[i]
        for k in a:
            if k == "source" and a[k] and b[k]:
                for sk in a[k]:
                    if a[k][sk] != b[k].get(sk):
                        fields[f"source.{sk}"] = fields.get(f"source.{sk}", 0) + 1
            elif a[k] != b.get(k):
                fields[k] = fields.get(k, 0) + 1
    for k, n in sorted(fields.items()):
        typer.echo(f"  {k}: {n}")
    for i in changed[:5]:
        b, a = before[i]["source"] or {}, after[i]["source"] or {}
        typer.echo(
            f"  e.g. {i}: printed p.{b.get('page_printed')} → p.{a.get('page_printed')} "
            f"(pdf p.{a.get('page_pdf')})"
        )
    if renamed:
        more = " …" if len(renamed) > 10 else ""
        typer.echo(f"  renamed/merged: {', '.join(renamed[:10])}{more}")
    if dry_run:
        typer.echo("dry run — nothing written.")
        return
    if not changed and not renamed and not added:
        typer.echo("already up to date — nothing to write.")
        return
    # keep every record where it was, so a git diff shows only what changed
    by_id = {r.id: r for r in fixed}
    out, emitted = [], set()
    for r in records:
        if r.source and r.source.short_title == profile.short_title:
            if r.id in by_id and r.id not in emitted:
                out.append(by_id[r.id])
                emitted.add(r.id)
        else:
            out.append(r)
    out += [r for r in fixed if r.id not in emitted]  # ids new after renames, hand records
    store.save(out)
    typer.echo(f"wrote {len(out)} record(s) → {store.path}")


@app.command()
def report(
    source: str = typer.Argument(..., help="Profile slug, e.g. keay-1984."),
) -> None:
    """Write the source's corrected catalogue as readable Markdown: sources/<slug>/catalogue.md
    (every record in type order, corrections marked with old value, reason and evidence)."""
    from .report import write_report

    path = write_report(source)
    typer.echo(f"wrote {path}")


@app.command(name="forget-source")
def forget_source(
    source_file: str = typer.Argument(..., help="Exact source.source_file to drop (the PDF name)."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Show the count without writing."),
) -> None:
    """Delete every record from one source PDF — use before re-ingesting a book whose prior ingest
    was wrong. Keys STRICTLY on ``source.source_file`` (so records of OTHER books that merely cite
    this one in their cross-refs are kept). Atomic write."""
    from .catalog.store import CatalogStore

    store = CatalogStore()
    records = list(store)
    drop = [r for r in records if r.source and r.source.source_file == source_file]
    keep = [r for r in records if not (r.source and r.source.source_file == source_file)]
    typer.echo(f"{len(records)} record(s); {len(drop)} from {source_file!r} would be dropped.")
    if dry_run:
        typer.echo("dry run — nothing written.")
        return
    if not drop:
        typer.echo("no matching records — nothing to write.")
        return
    store.save(keep)
    typer.echo(f"wrote {len(keep)} record(s) → {store.path}")


@app.command(name="merge-catalog")
def merge_catalog(
    files: list[Path] = typer.Argument(..., help="catalog.jsonl file(s) to fold into the bundle."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Report counts without writing."),
) -> None:
    """Fold other catalog.jsonl files (e.g. an HPC run's output) into bundle/catalog.jsonl.

    Same-id records are field-unioned (``CatalogStore.merge``), exactly as ingest checkpoints do, so
    merging is idempotent and never drops a drawing pointer. Do not run while an ingest is writing
    the catalog."""
    from .catalog.store import CatalogStore

    incoming = []
    for f in files:
        recs = list(CatalogStore(f))
        typer.echo(f"{f}: {len(recs)} record(s)")
        incoming.extend(recs)
    store = CatalogStore()
    have = {r.id for r in store}
    new = len({r.id for r in incoming} - have)
    typer.echo(f"{len(incoming)} incoming; {new} new id(s); the rest union into existing records.")
    if dry_run or not incoming:
        typer.echo("nothing written." if not incoming else "dry run — nothing written.")
        return
    total = store.merge(incoming)
    typer.echo(f"catalog holds {total} → {store.path}")


@app.command(name="normalize-catalog")
def normalize_catalog(
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Show the before→after changes without writing the catalog."
    ),
) -> None:
    """Canonicalize every record's ``vessel_class`` to English in place (idempotent).

    Cosmetic only — ``vessel_class`` is a display field, so ids, retrieval and source pointers stay
    untouched. Run ``--dry-run`` first to review the mapping. Do NOT run while an ingest is writing
    the catalog (both do a whole-file rewrite; concurrent runs can lose updates).
    """
    import collections

    from .catalog.store import CatalogStore
    from .catalog.vessel_class import normalize_vessel_class

    store = CatalogStore()
    records = list(store)
    changes: collections.Counter[tuple[str, str]] = collections.Counter()
    for r in records:
        new = normalize_vessel_class(r.vessel_class)
        if new != r.vessel_class:
            changes[(r.vessel_class, new)] += 1
        r.vessel_class = new

    n_changed = sum(changes.values())
    typer.echo(
        f"{len(records)} record(s); {n_changed} would change across {len(changes)} mapping(s):"
    )
    for (old, new), c in sorted(changes.items(), key=lambda x: -x[1]):
        typer.echo(f"  {c:4}  {old!r} → {new!r}")
    if dry_run:
        typer.echo("dry run — nothing written.")
        return
    if n_changed == 0:
        typer.echo("already canonical — nothing to write.")
        return
    store.save(records)
    typer.echo(f"wrote {len(records)} record(s) → {store.path}")


@app.command()
def ui(
    host: str = "127.0.0.1",
    port: int = 7860,
    public: bool = typer.Option(
        False, "--public", help="Expose a public gradio.live share link (anyone with the URL)."
    ),
    provider: str | None = _PROVIDER_OPT,
    model: str | None = _MODEL_OPT,
) -> None:
    """Launch the Gradio workbench. Local-only by default; --public creates a shareable link."""
    from .ui.app import launch

    if public:
        typer.echo(
            "⚠  --public: creating a temporary public gradio.live link. Anyone with the URL can "
            "use this workbench — and it sends your local plate images to the model API. "
            "Ctrl-C to stop."
        )
    launch(provider=provider, model=model, server_name=host, server_port=port, share=public)


@app.command()
def browse(
    serve: bool = typer.Option(
        True, "--serve", help="Run the local catalogue browser (currently its only mode)."
    ),
    host: str = typer.Option(
        "127.0.0.1", help="Bind address. Drawings are served only on loopback (copyright)."
    ),
    port: int = 7870,
    open_browser: bool = typer.Option(False, "--open", help="Open it in the default browser."),
    build: bool = typer.Option(
        False, "--build", help="Write a static copy for hosting (build/browse/) instead of serving."
    ),
    deploy: bool = typer.Option(
        False, "--deploy",
        help="Build, then upload to Cloudflare Pages (npx wrangler). The site must already be "
        "behind its Access login: see docs/deploy-browser.md.",
    ),
    project: str = typer.Option(
        "iaccm-catalogue", "--project", help="With --deploy: the Cloudflare Pages project."
    ),
    drawings: bool = typer.Option(
        True, "--drawings/--no-drawings",
        help="With --build/--deploy: include the cropped drawings (no whole pages, no PDFs). "
        "Owner's exception for project members behind a login: see docs/copyright.md.",
    ),
    out: Path = typer.Option(None, "--out", help="With --build/--deploy: output folder."),
) -> None:
    """Browse the ingested typologies in a local web page: sources, wares, types and their
    variants, cross-references linked between sources, review corrections and open items, and
    each form's drawing rendered on demand from your own PDF. --build writes the same browser as
    static files; --deploy builds and uploads them (see docs/deploy-browser.md)."""
    if build or deploy:
        from .browse.build import build as run_build
        from .browse.build import deploy as run_deploy

        path = run_build(out, drawings=drawings, say=typer.echo)
        if deploy:
            raise typer.Exit(run_deploy(path, project))
        return
    from .browse.server import serve as run

    if serve:
        run(host=host, port=port, open_browser=open_browser)


@app.command(name="rebuild-browser")
def rebuild_browser(
    dry_run: bool = typer.Option(False, "--dry-run", help="Show the changes without writing."),
) -> None:
    """"Rebuild the browser": re-apply every source's rules and reviewed corrections to the
    catalogue, rewrite each source's catalogue.md, then print what the browser will show (records,
    dated, with a drawing, cross-references resolved). A running `iaccm browse --serve` picks up
    the new catalogue by itself; otherwise start it."""
    from .browse.index import BrowseIndex
    from .catalog.corrections import corrections_path
    from .ingest.hand_records import records_path
    from .ingest.profiles import PROFILES
    from .ingest.source_rules import rules_path
    from .report import write_report

    for slug in sorted(PROFILES):
        if any(p(slug).exists() for p in (rules_path, corrections_path, records_path)):
            typer.echo(f"── {slug}")
            apply_rules(slug, dry_run=dry_run)
            if not dry_run:
                write_report(slug)
    ix = BrowseIndex.load()
    typer.echo(f"\n{'source':18} {'records':>7} {'dated':>6} {'drawing':>7} {'links':>11}")
    for slug, s in ix.sources.items():
        n = len(s.records)
        dated = sum(r.date_start is not None for r in s.records)
        drawn = sum(bool(r.source and r.source.bbox) for r in s.records)
        links = [k for r in s.records for k in ix.links(r)]
        ok = sum(bool(k.targets) for k in links)
        pct = lambda a, b: f"{100 * a // b}%" if b else "—"  # noqa: E731
        typer.echo(f"{slug:18} {n:7} {pct(dated, n):>6} {pct(drawn, n):>7} "
                   f"{ok:5}/{len(links):<5}")
    typer.echo("\nBrowser: `uv run iaccm browse --serve --open` (a running one reloads by itself).")


@app.command(name="id")
def identify(
    notes: str = typer.Argument(..., help="What you know, in free text."),
    image: list[Path] = typer.Option(None, "--image", help="Sherd photo / drawing (repeatable)."),
    show_all: bool = typer.Option(
        False, "--all", help="Show every candidate for the observed part (no top-N cap)."
    ),
    provider: str | None = _PROVIDER_OPT,
    model: str | None = _MODEL_OPT,
) -> None:
    """Run one identification turn headlessly and print the ranked candidates + question.

    The turn triages the photo to its diagnostic part, retrieves the full candidate set for that
    part (never narrowed by an inferred ware), then ranks within it — so even this single-shot call
    narrows instead of ranking the whole catalogue.
    """
    from .agent.identify import Identifier
    from .model import get_model_client

    client = get_model_client(provider=provider, model=model) if (provider or model) else None
    result = Identifier(client=client).step(
        notes, images=list(image) if image else None, show_all=show_all
    )
    typer.echo(result.model_dump_json(indent=2))


@app.command(name="eval")
def eval_cases(
    case_ids: list[str] = typer.Argument(None, help="Case ids to run (default: every case)."),
    static_only: bool = typer.Option(
        False, "--static", help="Only the free checks (catalogue ids + retrieval); no model calls."
    ),
    provider: str | None = _PROVIDER_OPT,
    model: str | None = _MODEL_OPT,
) -> None:
    """Run the regression cases in eval/cases/ and score them against their expected forms.

    Each case first gets the free static checks; then, unless --static, one real identification
    turn (three model calls). A case passes when the expected form ranks within its top-N bar and
    the turn did not conclude on a different form. Exits 1 if anything fails.
    """
    from . import evals
    from .model import get_model_client

    try:
        cases = evals.load_cases(list(case_ids) if case_ids else None)
    except KeyError as e:
        typer.echo(str(e.args[0]))
        raise typer.Exit(2) from None
    client = None
    if not static_only:
        client = get_model_client(provider=provider, model=model)
    n_pass = n_fail = n_skip = 0
    for case in cases:
        problems = evals.check_static(case)
        if problems:
            n_fail += 1
            typer.echo(f"FAIL  {case.id}  (static)")
            for p in problems:
                typer.echo(f"        {p}")
            continue
        if static_only:
            n_pass += 1
            note = "" if case.parts else "  (no `parts:` — retrieval not checked)"
            typer.echo(f"ok    {case.id}  (static){note}")
            continue
        missing = case.missing_images()
        if missing:
            n_skip += 1
            typer.echo(f"SKIP  {case.id}  fixture photo missing: {missing[0]}")
            continue
        typer.echo(f"...   {case.id}  running (3 model calls)")
        out = evals.run_live(case, client)
        evals.record(out)
        n_pass, n_fail = n_pass + out.passed, n_fail + (not out.passed)
        rank = f"rank {out.rank}" if out.rank else "not ranked"
        typer.echo(
            f"{'PASS' if out.passed else 'FAIL'}  {case.id}  expected {out.expected!r}: {rank} "
            f"(bar: top {out.top_n})  [{out.model}, {out.seconds}s]"
        )
        for r in out.reasons:
            typer.echo(f"        {r}")
        for i, (fid, score) in enumerate(out.top, 1):
            mark = "→" if fid == out.expected else " "
            typer.echo(f"      {mark} {i}. {fid}  ({score:.2f})")
        if out.conclusion:
            typer.echo(f"        conclusion: {out.conclusion}  ({out.confidence})")
        elif out.question:
            typer.echo(f"        asked: {out.question}")
    typer.echo(f"\n{n_pass} passed, {n_fail} failed, {n_skip} skipped")
    if n_fail:
        raise typer.Exit(1)


from .hpc import app as _hpc_app  # noqa: E402  (registered after the core commands)

app.add_typer(_hpc_app, name="hpc")



@app.command()
def shapes(
    form_ids: list[str] = typer.Argument(None, help="Catalogue form ids to model."),
    sample: int = typer.Option(
        0, "--sample", help="Instead of ids: sample N forms from a grading sheet (--grades)."
    ),
    grades: Path = typer.Option(
        None, "--grades",
        help="Grading CSV (n, source, id, grade, note); default .cache/grading/grades.csv.",
    ),
    grade: str = typer.Option("A", "--grade", help="With --sample: which grade to draw from."),
    source: str = typer.Option(
        "", "--source", help="Every record with a drawing in this source (slug, e.g. hayes-1972)."
    ),
    ware: str = typer.Option("", "--ware", help="With --source: only this ware."),
    seed: int = typer.Option(1130, "--seed"),
    out: Path = typer.Option(None, "--out", help="Output folder (default: config shapes_dir)."),
    qa: bool = typer.Option(True, "--qa/--no-qa", help="Write crop overlays to .cache/shapes/."),
) -> None:
    """Recover each form's half-section from its drawing and revolve it into a scale-independent
    3D model (profile JSON + OBJ + preview). See docs/shapes.md."""
    from .config import get_settings
    from .shape.pipeline import build, sample_from_grades, source_ids

    ids = list(form_ids or [])
    if source:
        ids += source_ids(source, ware)
    if sample:
        sheet = grades or get_settings().root / ".cache" / "grading" / "grades.csv"
        ids += sample_from_grades(sheet, sample, grade=grade, seed=seed)
    if not ids:
        raise typer.BadParameter("give form ids, --source SLUG or --sample N")
    res = build(ids, out_dir=out, qa=qa, say=typer.echo)
    ok = sum(r.status == "ok" for r in res)
    rej = sum(r.status == "rejected" for r in res)
    typer.echo(f"\n{ok}/{len(res)} modelled" + (f", {rej} rejected in review" if rej else "")
               + f" → {out or get_settings().shapes_path}")


if __name__ == "__main__":
    app()
