"""Shared fixtures."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture
def copy_source():
    """Copy a source's profile.yaml and rules.py (not its corrections or PDF) from the repo's
    sources/ into a test root, for tests that point IACCM_ROOT at a temp dir."""

    def _copy(root: Path, slug: str) -> Path:
        d = root / "sources" / slug
        d.mkdir(parents=True, exist_ok=True)
        for name in ("profile.yaml", "rules.py"):
            src = REPO / "sources" / slug / name
            if src.exists():
                shutil.copy(src, d / name)
        return d

    return _copy
