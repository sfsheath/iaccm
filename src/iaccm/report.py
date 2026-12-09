"""``iaccm report <slug>`` — the corrected catalogue of one source as a readable Markdown file
(``sources/<slug>/catalogue.md``), generated from ``bundle/catalog.jsonl`` and the source's
corrections. Generated, never hand-edited: fix data in ``sources/<slug>/corrections.yaml`` and
re-run."""

from __future__ import annotations

import collections
import datetime as dt
import re
from pathlib import Path

from .catalog.corrections import load_corrections
from .catalog.models import FormRecord
from .catalog.store import CatalogStore
from .config import get_settings
from .ingest.profiles import get_profile

_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def _roman(tok: str) -> int | None:
    if not tok or any(c not in _ROMAN for c in tok):
        return None
    total = 0
    for i, c in enumerate(tok):
        v = _ROMAN[c]
        total += -v if i + 1 < len(tok) and v < _ROMAN[tok[i + 1]] else v
    return total


_NUMERAL_AFTER = {"keay", "type", "tipo", "class", "marabini", "pucci"}  # words followed by a Roman type numeral


def natural_key(form_id: str) -> list[tuple[int, int | str]]:
    """Sort key that orders 'Form 9' < 'Form 10' and 'Keay IX' < 'Keay XXV' (a Roman numeral
    right after Keay/Type/Class); variant letters sort as letters ('Keay XXV C' < 'Keay XXV D')."""
    key: list[tuple[int, int | str]] = []
    prev = ""
    for tok in re.findall(r"\d+|[A-Za-z]+|[^\sA-Za-z\d]+", form_id):
        if tok.isdigit():
            key.append((0, int(tok)))
        elif prev.lower() in _NUMERAL_AFTER and (n := _roman(tok)) is not None:
            key.append((0, n))
        else:
            key.append((1, tok.lower()))
        prev = tok
    return key


def _dates(r: FormRecord) -> str:
    def y(v: int) -> str:
        return f"{-v} BC" if v < 0 else f"AD {v}"

    if r.date_start is None and r.date_end is None:
        return "—"
    if r.date_end is None:
        return f"from {y(r.date_start)}" if r.date_start is not None else "—"
    if r.date_start is None:
        return f"until {y(r.date_end)}"
    if r.date_start >= 0:
        return f"AD {r.date_start}–{r.date_end}"
    return f"{y(r.date_start)}–{y(r.date_end)}"


def _cite(r: FormRecord) -> str:
    s = r.source
    if s is None:
        return "—"
    if s.page_pdf is not None and s.page_pdf == s.page_printed:
        bits = [f"PDF p. {s.page_pdf}"]  # printed page not known separately
    else:
        bits = [f"p. {s.page_printed}"]
        if s.page_pdf is not None:
            bits.append(f"(PDF {s.page_pdf})")
    if s.figure_label:
        bits.append(f"· {s.figure_label}")
    if s.item_label:
        bits.append(f"no. {s.item_label}")
    if s.bbox:
        bits.append("· drawing located")
    return " ".join(bits)


def render(slug: str) -> str:
    profile = get_profile(slug)
    recs = [
        r for r in CatalogStore() if r.source and r.source.short_title == profile.short_title
    ]
    recs.sort(key=lambda r: natural_key(r.id))
    cf = load_corrections(slug)
    corrected = [r for r in recs if r.corrections]
    n_changes = sum(len(r.corrections) for r in recs)
    by = collections.Counter(b for r in recs for b in (r.extracted_by or ["(not recorded)"]))
    wares = collections.Counter(r.ware for r in recs)
    pdf = recs[0].source.source_file if recs and recs[0].source else "—"

    def pct(test) -> str:  # type: ignore[no-untyped-def]
        n = sum(1 for r in recs if test(r))
        return f"{n} of {len(recs)} ({n / len(recs):.0%})" if recs else "—"

    out: list[str] = [
        f"# {profile.short_title} — corrected catalogue",
        "",
        f"_Generated {dt.date.today().isoformat()} by `iaccm report {slug}` from "
        "`bundle/catalog.jsonl`. Do not edit by hand: corrections go in "
        f"`sources/{slug}/corrections.yaml`; then `iaccm apply-rules {slug}` and re-run this "
        "report._",
        "",
        "## Summary",
        "",
        f"- **Source file**: `{pdf}`",
        f"- **Records**: {len(recs)}",
        "- **Extracted by**: " + ", ".join(f"`{k}` ({v})" for k, v in by.most_common()),
        f"- **Corrected after review**: {len(corrected)} records, {n_changes} field changes"
        + (f"; reviewed by {cf.reviewed_by}" if cf and cf.reviewed_by else ""),
        "- **Wares**: " + ", ".join(f"{k} ({v})" for k, v in wares.most_common()),
        f"- **Dated**: {pct(lambda r: r.date_start is not None or r.date_end is not None)}",
        f"- **Drawing located**: {pct(lambda r: bool(r.source and r.source.bbox))}",
        f"- **Cross-references**: {pct(lambda r: bool(r.cross_refs))}",
        "",
    ]
    if cf and cf.method:
        out += ["## How this catalogue was reviewed", "", cf.method.strip(), ""]
    if cf and cf.open:
        out += ["## Open items", ""] + [f"- {o}" for o in cf.open] + [""]
    dropped = [c for c in (cf.corrections if cf else []) if c.drop]
    if dropped:
        out += ["## Removed in review", ""]
        out += [f"- `{c.id or c.type}` — {c.note} [{c.source}]" for c in dropped] + [""]
    out += [
        "## Records",
        "",
        "Corrected fields are listed under each record as `field: old → new — reason [evidence]`.",
        "",
    ]
    for r in recs:
        mark = " ✎" if r.corrections else ""
        out.append(f"### {r.id}{mark}")
        out.append("")
        parts = ", ".join(p.value for p in r.part_types) or "—"
        out.append(
            f"**Ware** {r.ware} · **Origin** {r.origin or '—'} · **Date** {_dates(r)} · "
            f"**Shape** {r.vessel_class or '—'} ({parts})"
        )
        out.append("")
        out.append(f"**Cited** {_cite(r)}")
        out.append("")
        more = [d for d in r.drawings if d.bbox]
        if more:
            out += ["**Further drawings** " + "; ".join(
                f"p. {d.page_printed}" + (f" {d.figure_label}" if d.figure_label else "")
                + (f" ({d.item_label})" if d.item_label else "") for d in more), ""]
        if r.description:
            out += [r.description.strip(), ""]
        if r.contents:
            out += [f"**Contents** {r.contents}", ""]
        if r.cross_refs:
            out += ["**Cross-references** " + "; ".join(r.cross_refs), ""]
        if r.extracted_by:
            out += ["_Extracted by " + ", ".join(r.extracted_by) + "_", ""]
        if r.corrections:
            out += ["**Corrections**", ""] + [f"- {c}" for c in r.corrections] + [""]
    return "\n".join(out).rstrip() + "\n"


def write_report(slug: str) -> Path:
    path = get_settings().sources_path / slug / "catalogue.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(slug), encoding="utf-8")
    return path
