"""Deterministic per-source clean-up (``sources/<slug>/rules.py``), applied to every record.

The model reports what is printed; facts that follow mechanically from it are fixed in code, where
they are exact and testable, instead of in the prompt (where a model drifts: 'Keay IA' on one page,
'Keay I A' on the next; Mauretania judged 'non-African'). Pilot runs show which rules a source
needs; record them in its README.

A source's ``rules.py`` defines:

    def record(rec: FormRecord) -> FormRecord        # required: per-record rule
    def group(recs: list[FormRecord]) -> list[FormRecord]   # optional: whole-source rule, after
                                                            # records sharing an id are merged

Helpers that more than one source can use live here (``amphora_ware_from_origin``).
"""

from __future__ import annotations

import importlib.util
import re
import sys
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from types import ModuleType

from ..catalog.models import FormRecord
from ..config import get_settings

# Origin → DICOCER amphora ware code. First match wins; order matters (specific before general).
_ORIGIN_WARE: list[tuple[str, str]] = [
    (r"baetic|southern spain|andalu|guadalquivir|cadiz|cádiz", "A-BET"),
    (r"lusitan|portugal", "A-LUS"),
    # Keay's finds are Catalan: "local" production means the Tarraconensis
    (r"tarracon|catalu|catalon|\blocal\b", "A-TAR"),
    (r"\bgaul|gallia|narbonens", "A-GAUL"),
    (r"ital|sicil|calabri|campani|apulia", "A-ITI"),
    (r"east|aegean|\bkos\b|rhod|samos|asia minor|cilicia|cyprus|levant|palestin|syria|gaza"
     r"|egypt|byzanti|\bgreek|greece", "A-ORI"),
    (r"africa|mauretan|tripolitan|byzacen|zeugitan|numid|tunis|algeri|libya|morocc|carthag"
     r"|nabeul|neapolis|sahel|hadrumet|sullect|leptis|salakta|thaenae|caesarea", "A-AFR"),
]


def amphora_ware_from_origin(origin: str | None, default: str) -> str:
    if not origin:
        return default
    o = origin.lower()
    if re.search(r"not known|unknown|not certain|uncertain", o):
        return default
    for pat, ware in _ORIGIN_WARE:
        if re.search(pat, o):
            return ware
    return "A-ROM"


def rules_path(slug: str) -> Path:
    return get_settings().sources_path / slug / "rules.py"


@lru_cache
def _load(path: Path) -> ModuleType:
    name = "iaccm_source_rules_" + re.sub(r"\W", "_", path.parent.name)
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # dataclasses (and pickling) look the module up by name
    spec.loader.exec_module(mod)
    if not callable(getattr(mod, "record", None)):
        raise ValueError(f"{path}: must define record(rec) -> rec")
    return mod


def load_rules(slug: str | None) -> ModuleType | None:
    """The source's ``rules.py`` as a module, or None when the source has none."""
    if slug is None:
        return None
    path = rules_path(slug)
    return _load(path) if path.exists() else None


def get_rules(slug: str | None) -> Callable[[FormRecord], FormRecord] | None:
    mod = load_rules(slug)
    return mod.record if mod else None


def apply_source_rules(slug: str | None, recs: list[FormRecord]) -> list[FormRecord]:
    """Apply a source's per-record rule, merge records that now share an id (field union), then its
    whole-source rule. Idempotent: running it twice gives the same records."""
    mod = load_rules(slug)
    if mod is None:
        return recs
    out: dict[str, FormRecord] = {}
    for r in map(mod.record, recs):
        out[r.id] = out[r.id].union(r) if r.id in out else r
    group = getattr(mod, "group", None)
    return group(list(out.values())) if group else list(out.values())
