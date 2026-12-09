"""Hand-encoded records: ``sources/<slug>/records.yaml``.

For a source encoded in a chat with Claude rather than by a Torch run, the records are written
in chat by the model named in the file's ``extracted_by`` and kept with the source package. ``iaccm apply-rules <slug>`` (and so ``rebuild-browser``)
adds these records to the catalogue, replacing any earlier copy of the same id, before the
source's rules and corrections apply. The source pointer is completed from profile.yaml: short
title, file name and the PDF page (printed page + offset). Facts and our own paraphrase only.

    extracted_by: "claude-desktop-chat:claude-opus-5-5"   # who encoded the records (file-wide)
    records:
      - id: Niederbieber 77
        ware: A-ORI
        vessel_class: amphora
        page_printed: 65
        figure_label: Abb. 47 Fig. 1
        bbox: [0.088, 0.444, 0.264, 0.598]
        drawings:              # optional: further drawings of the same form
          - page_printed: 66
            figure_label: Abb. 48
            bbox: [0.1, 0.2, 0.3, 0.4]
        ...any other FormRecord field
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from ..catalog.models import FormRecord, SourcePointer
from ..config import get_settings
from .profiles import SourceProfile

_POINTER = ("page_printed", "page_pdf", "figure_label", "item_label", "bbox", "rotate")


def records_path(slug: str) -> Path:
    return get_settings().sources_path / slug / "records.yaml"


def _pointer(profile: SourceProfile, ptr: dict[str, Any]) -> SourcePointer:
    """A source pointer completed from the profile: short title, file, PDF page."""
    ptr.setdefault("page_pdf", int(ptr["page_printed"]) + profile.page_offset)
    return SourcePointer(short_title=profile.short_title, source_file=profile.pdf, **ptr)


def load_hand_records(profile: SourceProfile) -> list[FormRecord]:
    path = records_path(profile.slug)
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out = []
    for raw in data.get("records", []):
        raw = dict(raw)
        ptr = {k: raw.pop(k) for k in _POINTER if k in raw}
        raw.setdefault("extracted_by", [data.get("extracted_by") or "claude-desktop-chat"])
        raw["drawings"] = [_pointer(profile, dict(d)) for d in raw.get("drawings") or []]
        out.append(FormRecord(**raw, source=_pointer(profile, ptr)))
    return out
