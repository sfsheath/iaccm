"""The browser's live 3D viewer (browse/shape3d.js), run under Node with a fake canvas: it draws
the body and, when given handles, the handle tubes too. Skipped without Node."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


def _faces(poly: list[list[float]], handles: list[object]) -> int:
    out = subprocess.run(
        [NODE or "node", str(REPO / "tests/js/shape3d_harness.js"),
         str(REPO / "src/iaccm/browse/shape3d.js"), json.dumps(poly), json.dumps(handles)],
        capture_output=True, text=True, check=True,
    )
    return int(out.stdout.strip())


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_viewer_draws_handles() -> None:
    poly = [[0.0, 0.0], [0.3, 0.0], [0.3, 0.8], [0.1, 1.0], [0.08, 1.0], [0.27, 0.8],
            [0.27, 0.03], [0.0, 0.03]]
    handle = [0.03, 0.05, [[0.1, 0.95], [0.2, 0.95], [0.25, 0.9], [0.27, 0.82]]]
    body = _faces(poly, [])
    assert body > 0
    assert _faces(poly, [handle]) > body
