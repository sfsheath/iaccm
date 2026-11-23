"""Regression cases. Each YAML in eval/cases/ encodes a real identification the system must
reproduce (see ``iaccm.evals`` for the case format and the pass bar).

* Static checks run on every ``pytest``: free, no model.
* The live check is marked ``live`` and deselected by default — run ``pytest -m live`` (or
  ``iaccm eval``). It spends three model calls per case and skips when a fixture photo or the API
  key is absent.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from iaccm import evals

CASE_FILES = sorted(evals.cases_dir().glob("*.yaml"))
_ids = [p.stem for p in CASE_FILES]


@pytest.mark.parametrize("case_file", CASE_FILES, ids=_ids)
def test_case_is_well_formed(case_file: Path) -> None:
    case = evals.load_case(case_file)  # schema + "expected is a candidate" validated on load
    assert case.id == case_file.stem, "case id must match its file name"
    assert case.images, "a case needs at least one fixture image"
    assert case.intake.strip(), "a case needs intake notes"


@pytest.mark.parametrize("case_file", CASE_FILES, ids=_ids)
def test_case_static_checks(case_file: Path) -> None:
    """Named forms exist in the catalogue; retrieval for the observed parts surfaces them all."""
    assert evals.check_static(evals.load_case(case_file)) == []


@pytest.mark.live
@pytest.mark.parametrize("case_file", CASE_FILES, ids=_ids)
def test_case_resolves_live(case_file: Path) -> None:
    from iaccm.config import get_settings

    case = evals.load_case(case_file)
    missing = case.missing_images()
    if missing:
        pytest.skip(f"fixture photo missing: {missing[0]}")
    m = get_settings().model
    if m.provider == "anthropic" and not (m.api_key or os.environ.get("ANTHROPIC_API_KEY")):
        pytest.skip("no model API key configured")
    out = evals.run_live(case)
    evals.record(out)
    assert out.passed, f"{out.reasons}; top: {out.top}"
