"""The logging subsystem: the per-turn ring buffer, idempotent setup, the provenance one-liner,
and that an identification turn emits a curated trace (triage → per-ware breadth → provenance).
Hermetic — no real model or PDFs."""

from __future__ import annotations

import logging
from pathlib import Path

from iaccm import log as logmod
from iaccm.agent import identify
from iaccm.agent.identify import Identifier, RankResult, TriageResult
from iaccm.catalog.models import FormRecord, PartType, SourcePointer
from iaccm.catalog.store import CatalogStore


def test_turn_buffer_mark_and_since() -> None:
    buf = logmod._TurnBuffer()
    buf.setFormatter(logging.Formatter("%(message)s"))
    lg = logging.getLogger("iaccm.test.buffer")
    lg.handlers = [buf]
    lg.setLevel(logging.INFO)
    lg.propagate = False

    start = buf.mark()
    lg.info("alpha")
    lg.info("beta")
    assert buf.text_since(start) == "alpha\nbeta"

    mid = buf.mark()  # only lines AFTER the mark — this is "latest turn only"
    lg.info("gamma")
    assert buf.text_since(mid) == "gamma"


def test_setup_logging_idempotent() -> None:
    logmod.setup_logging(to_file=False)
    handlers = list(logging.getLogger("iaccm").handlers)
    logmod.setup_logging(to_file=False)
    assert logging.getLogger("iaccm").handlers == handlers  # no duplicate handlers on repeat
    assert any(isinstance(h, logmod._TurnBuffer) for h in handlers)  # UI buffer is attached


def test_source_pointer_cite() -> None:
    whole = SourcePointer(short_title="t", source_file="Hayes.pdf", page_printed=33, page_pdf=59)
    assert whole.cite() == "Hayes.pdf · printed p.33 · pdf p.59 · whole page"

    cropped = SourcePointer(
        short_title="t", source_file="D.pdf", page_printed=8, page_pdf=12,
        figure_label="Pl. CLAIR-C, fig. 9", bbox=[0.1, 0.2, 0.3, 0.4],
    )
    assert cropped.cite() == "D.pdf · printed p.8 · pdf p.12 · Pl. CLAIR-C, fig. 9 · cropped"

    bare = SourcePointer(short_title="t", page_printed=5)  # missing fields omitted
    assert bare.cite() == "printed p.5 · whole page"


def _form(id_: str, ware: str, sf: str, page: int) -> FormRecord:
    return FormRecord(
        id=id_, ware=ware, vessel_class="bowl", part_types=[PartType.WALL],
        source=SourcePointer(short_title="t", source_file=sf, page_printed=page, page_pdf=page,
                             checksum="c", bbox=[0.1, 0.2, 0.3, 0.4]),
    )


def test_step_emits_curated_trace(tmp_path, monkeypatch) -> None:
    logmod.setup_logging(to_file=False)  # ensure the buffer is attached to the iaccm logger
    store = CatalogStore(tmp_path / "catalog.jsonl")
    store.save([_form("ARS Form 8", "ARS", "hayes.pdf", 59),
                _form("Conspectus 1", "Italian terra sigillata", "ett.pdf", 6)])
    monkeypatch.setattr(
        identify, "render_candidate_crops",
        lambda forms, n, dpi=200: [(Path(f"/crop/{f.id}.png"), f.id) for f in forms[:n]],
    )

    class Stub:
        model_name = "stub-model"

        def parse(self, prompt, schema, **kw):
            if schema is TriageResult:
                return TriageResult(observed_parts=["wall"], ware_family="ARS")
            return RankResult()

        def generate(self, *a, **k):
            return ""

    start = logmod.TURN_BUFFER.mark()
    Identifier(catalog=store, client=Stub()).step("a red bowl wall")
    trace = logmod.TURN_BUFFER.text_since(start)

    assert "IACCM trace — turn 1" in trace
    assert "model: stub-model" in trace
    assert "triage:" in trace
    assert "per-ware:" in trace                 # breadth surfaced (rule 2)
    assert "ARS=1" in trace and "Italian terra sigillata=1" in trace
    assert "drawings sent to model" in trace
    assert "hayes.pdf · printed p.59 · pdf p.59" in trace   # copy-pasteable provenance
