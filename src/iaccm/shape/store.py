"""Read the generated shapes back (for the catalogue browser and anything else that lists them).

Pure pydantic + json: no numpy, so the browser can import it without the ``shape`` extra."""

from __future__ import annotations

import json
from pathlib import Path

from ..config import get_settings
from .models import Profile


def manifest_path(out_dir: Path | None = None) -> Path:
    return (Path(out_dir) if out_dir else get_settings().shapes_path) / "manifest.jsonl"


def load_shapes(out_dir: Path | None = None) -> dict[str, Profile]:
    """form id → Profile, for every form the manifest lists as modelled ("ok") whose profile file
    is present and that its source's review (``sources/<slug>/shapes.yaml``) has not rejected. A
    failed form never shows a stale model, and a rejection takes effect without a re-run."""
    from .pipeline import load_review
    mpath = manifest_path(out_dir)
    if not mpath.exists():
        return {}
    root = get_settings().root
    review: dict[str, dict[str, str]] = {}  # slug → rejected; a review edit hides a model at once
    shapes: dict[str, Profile] = {}
    for line in mpath.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("status") != "ok":
            continue
        pj = next((f for f in row.get("files", []) if f.endswith(".profile.json")), None)
        if pj is None:
            continue
        p = Path(pj)
        p = p if p.is_absolute() else root / p
        if p.exists():
            prof = Profile.model_validate_json(p.read_text(encoding="utf-8"))
            if prof.source_slug not in review:
                review[prof.source_slug] = load_review(prof.source_slug)
            if prof.form_id not in review[prof.source_slug]:
                shapes[row["form_id"]] = prof
    return shapes
