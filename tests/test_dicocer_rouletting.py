"""DICOCER's untranslated 'guilloche' (French guilloché: rouletted) is rendered in English, so an
archaeologist's 'rouletting' meets those records (eval sig_sg_dr29a)."""

from __future__ import annotations

import importlib.util

from iaccm.config import get_settings


def _rules():
    path = get_settings().sources_path / "dicocer" / "rules.py"
    spec = importlib.util.spec_from_file_location("dicocer_rules", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_rouletting() -> None:
    r = _rules().rouletting
    cases = {
        "with guilloche decoration": "with rouletted decoration",
        "Decorated with guilloché or barbotine.": "Decorated with rouletting or barbotine.",
        "which may be guilloché.": "which may be rouletted.",
        "barbotine, guilloché, or striation": "barbotine, rouletting, or striation",
        "Guilloché wall framed": "Rouletted wall framed",
        "be guilloched.": "be rouletted.",
        "palmettes on guillochures.": "palmettes on rouletting.",
        "a guilloche band": "a rouletted band",
    }
    for src, want in cases.items():
        assert r(src) == want
