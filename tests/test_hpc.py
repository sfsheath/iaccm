"""HPC ingest option: run specs, provenance, the vLLM provider path, concurrent live ingest, and
merge-catalog. All offline — no ssh, no cluster, no model calls."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from iaccm import hpc
from iaccm.catalog.models import FormRecord, PartType, SourcePointer
from iaccm.catalog.store import CatalogStore
from iaccm.config import ModelSettings, Settings
from iaccm.model import get_model_client
from iaccm.model.base import ModelClient
from iaccm.model.openai_client import _strip_thinking

# --- run specs ---------------------------------------------------------------------------------


def test_every_shipped_spec_loads_and_names_a_known_profile() -> None:
    from iaccm.ingest.profiles import PROFILES

    specs = sorted(hpc.spec_paths())
    assert specs, "no run specs shipped"
    for slug in specs:
        spec = hpc.load_spec(slug)
        assert spec.source in PROFILES, f"{slug}: unknown source {spec.source!r}"
        assert spec.pdf == PROFILES[spec.source].pdf, f"{slug}: run.yaml and profile.yaml "
        "disagree on the PDF"
        for s in spec.all_sections():
            assert hpc.page_count(s.pages) > 0


def test_hayes_sections_force_their_ware() -> None:
    spec = hpc.load_spec("hayes-1972")
    secs = spec.all_sections()
    assert len(secs) == 8
    assert all(s.ware == s.name for s in secs)
    assert hpc.pick_sections(spec, ["candarli-ware"])[0].name == "Çandarlı Ware"
    assert hpc.pick_sections(spec, ["late roman c ware"])[0].pages == "349-396"
    with pytest.raises(Exception, match="no section"):
        hpc.pick_sections(spec, ["nope"])


def test_single_range_spec_is_one_section() -> None:
    (sec,) = hpc.load_spec("peacock-1991").all_sections()
    assert (sec.name, sec.pages) == ("all", "82-211")


def test_slugify_and_model_key() -> None:
    assert hpc.slugify("Çandarlı Ware") == "candarli-ware"
    assert hpc._model_key("Qwen/Qwen3.6-27B") == "models--Qwen--Qwen3.6-27B"


def test_env_file_quotes_values_for_bash() -> None:
    text = hpc._env_file({"WARE": "Çandarlı Ware", "PDF": "Hayes_1972_Late Roman Pottery.pdf"})
    assert "WARE='Çandarlı Ware'" in text
    assert "PDF='Hayes_1972_Late Roman Pottery.pdf'" in text


def test_code_sync_never_sends_secrets_or_corpus() -> None:
    for must in (".env", ".env.*", ".git", "corpus", ".cache"):
        assert must in hpc._CODE_EXCLUDES


# --- provider: vllm -----------------------------------------------------------------------------


def _settings(provider: str, **kw) -> Settings:
    return Settings(model=ModelSettings(provider=provider, api_key="k", **kw))


def test_vllm_defaults_to_local_server() -> None:
    client = get_model_client(_settings("vllm", name="Qwen/Qwen3.6-27B"))
    assert type(client).__name__ == "OpenAICompatibleClient"
    assert client.settings.model.endpoint == "http://localhost:8000/v1"
    assert client.tag == "vllm:Qwen/Qwen3.6-27B"


@pytest.mark.parametrize(
    ("provider", "thinking", "expect_kwargs"),
    [
        ("vllm", False, True),
        ("vllm", True, False),
        ("featherless", False, True),
        ("featherless", True, False),
        ("openai", False, False),  # OpenAI rejects unknown body fields: never sent there
    ],
)
def test_thinking_switch_only_touches_template_kwargs_providers(
    provider, thinking, expect_kwargs
) -> None:
    client = get_model_client(_settings(provider, name="m", thinking=thinking))
    seen: dict = {}

    class _Resp:
        class _C:
            class message:  # noqa: N801
                content = '<think>{"not": "this"}</think>{"a": 1}'

        choices = [_C()]

    def create(**kw):
        seen.update(kw)
        return _Resp()

    client._client.chat.completions.create = create  # type: ignore[attr-defined]
    out = client.generate("p")
    assert out == '{"a": 1}'
    assert ("extra_body" in seen) is expect_kwargs


def test_strip_thinking() -> None:
    assert _strip_thinking('<think>a {b}\nc</think>\n{"x": 1}') == '{"x": 1}'
    assert _strip_thinking('{"x": 1}') == '{"x": 1}'


# --- provenance ---------------------------------------------------------------------------------


def _rec(id_: str, by: list[str] | None = None, page: int = 10) -> FormRecord:
    return FormRecord(
        id=id_, ware="W", vessel_class="bowl", part_types=[PartType.RIM], description="d",
        source=SourcePointer(short_title="T", source_file="x.pdf", page_printed=page),
        extracted_by=by or [],
    )


def test_legacy_records_serialize_unchanged(tmp_path: Path) -> None:
    store = CatalogStore(tmp_path / "c.jsonl")
    store.save([_rec("A")])
    line = (tmp_path / "c.jsonl").read_text()
    assert "extracted_by" not in line  # no churn in an existing bundle
    store.save([_rec("B", ["vllm:m"])])
    assert json.loads((tmp_path / "c.jsonl").read_text())["extracted_by"] == ["vllm:m"]


def test_union_keeps_every_backend() -> None:
    u = _rec("A", ["anthropic:claude"]).union(_rec("A", ["vllm:qwen"]))
    assert u.extracted_by == ["anthropic:claude", "vllm:qwen"]
    assert _rec("A").union(_rec("A")).extracted_by == []


# --- concurrent live ingest ---------------------------------------------------------------------


class _FakeClient(ModelClient):
    model_name = "fake"

    def generate(self, prompt, *, system=None, images=None, pdf=None, max_tokens=16000):
        page = Path(images[0]).stem  # "p<N>"
        if page == "p13":
            raise RuntimeError("boom")  # one failing page must not stop the run
        return json.dumps({"forms": [{"ware": "W", "form_id": f"F{page}", "vessel_class": "bowl"}]})


def _run(monkeypatch, tmp_path: Path, workers: int) -> list[tuple[int, int, list[str], list[str]]]:
    from iaccm.ingest import pdf as ingest_pdf
    from iaccm.ingest.profiles import get_profile

    def fake_render(pdf_path, page_pdf, dpi=200):
        p = tmp_path / f"p{page_pdf}.png"
        p.write_bytes(b"x")
        return p

    monkeypatch.setattr(ingest_pdf, "render_page", fake_render)
    monkeypatch.setattr(ingest_pdf, "_page_count", lambda _p: 1000)  # fake PDF: no file to open
    monkeypatch.setattr(ingest_pdf, "checksum", lambda p: "c" * 64)
    out = ingest_pdf.extract_forms(
        tmp_path / "book.pdf", get_profile("hayes-1972"), range(10, 20),
        client=_FakeClient(), skip_page_pdfs={11}, ware_override="ARS", workers=workers,
    )
    return sorted(
        (pr, key, [r.id for r in recs], [b for r in recs for b in r.extracted_by])
        for pr, key, recs in out
    )


def test_workers_give_the_same_results_as_serial(monkeypatch, tmp_path: Path) -> None:
    serial = _run(monkeypatch, tmp_path, workers=1)
    parallel = _run(monkeypatch, tmp_path, workers=4)
    assert serial == parallel
    keys = [k for _, k, _, _ in serial]
    assert 11 not in keys and 13 not in keys  # skipped (resume) and failed (retried next run)
    assert len(keys) == 8
    assert serial[0][2] == ["ARS Fp10"]
    assert serial[0][3] == ["_FakeClient:fake"]  # provenance tag on every record


# --- merge-catalog -------------------------------------------------------------------------------


def test_merge_catalog_cli(tmp_path: Path, monkeypatch) -> None:
    from iaccm import config
    from iaccm.cli import app

    monkeypatch.setenv("IACCM_ROOT", str(tmp_path))
    config.get_settings.cache_clear()
    try:
        CatalogStore().save([_rec("A", ["anthropic:c"])])
        run = tmp_path / "run.jsonl"
        CatalogStore(run).save([_rec("A", ["vllm:q"], page=11), _rec("B", ["vllm:q"])])
        res = CliRunner().invoke(app, ["merge-catalog", str(run)])
        assert res.exit_code == 0, res.output
        merged = {r.id: r for r in CatalogStore()}
        assert set(merged) == {"A", "B"}
        assert merged["A"].extracted_by == ["anthropic:c", "vllm:q"]
        # idempotent
        CliRunner().invoke(app, ["merge-catalog", str(run)])
        assert len(list(CatalogStore())) == 2
    finally:
        config.get_settings.cache_clear()


def test_fit_max_tokens_from_context_error() -> None:
    from iaccm.model.openai_client import _fit_max_tokens

    msg = (
        "Maximum context length for model 'Qwen/Qwen3.6-27B' allowed on your plan is 32768 "
        "tokens. Your prompt has 19277 tokens plus max_tokens=16000 = 35277 total"
    )
    assert _fit_max_tokens(msg) == 32768 - 19277 - 64
    assert _fit_max_tokens(msg.replace("19277", "32500")) is None  # too little room left
    assert _fit_max_tokens("some other 400") is None


def test_prefixless_spots_naming_only_differences() -> None:
    k = hpc._prefixless
    assert k("Late Roman C Ware Stamp 70") == k("Late Roman C Ware Form 70")
    assert k("Late Roman C Ware Form 3C") != k("Late Roman C Ware Type C")


def test_b200_jobs_go_preemptible_by_default() -> None:
    assert hpc._preemptible("auto", "b200")
    assert not hpc._preemptible("auto", "h200")
    assert hpc._preemptible("yes", "h200")
    assert not hpc._preemptible("no", "b200")


def test_log_tails_newest_job_log_of_the_spec_sections(monkeypatch) -> None:
    seen: list[str] = []
    monkeypatch.setattr(hpc, "remote_root", lambda: "/scratch/u/iaccm")
    monkeypatch.setattr(hpc, "_check_master", lambda host: None)
    monkeypatch.setattr(hpc, "remote", lambda host, script, **kw: seen.append(script))
    hpc.log("keay-1984", section=["Pilot"], model="Qwen/Qwen3.5-122B-A10B", vllm=False,
            lines=25, follow=False)
    script = seen[0]
    assert "/runs/keay-1984/qwen-qwen3-5-122b-a10b/pilot" in script
    assert "slurm-*.out" in script and "tail -n 25 " in script and "-F" not in script
    seen.clear()
    hpc.log("keay-1984", section=None, model="Qwen/Qwen3.5-122B-A10B", vllm=True,
            lines=40, follow=False)
    assert "vllm-*.log" in seen[0] and "/pilot" in seen[0] and "/typology" in seen[0]


def test_keay_rules_canonicalize_ids_and_ware(monkeypatch) -> None:
    from iaccm.catalog.models import FormRecord, PartType
    from iaccm.ingest.source_rules import amphora_ware_from_origin, load_rules

    rules = load_rules("keay-1984")
    assert rules is not None
    keay_form_id = rules.keay_form_id

    assert keay_form_id("Keay IA") == keay_form_id("Keay I A") == "Keay I A"
    assert keay_form_id("Keay XIIIC") == "Keay XIII C"
    assert keay_form_id("Keay XXIIIBis") == keay_form_id("Keay XXIII Bis") == "Keay XXIII bis"
    assert keay_form_id("Keay XXV Z.3") == "Keay XXV Z.3"
    assert keay_form_id("Keay III/V") == "Keay III/V"  # not of the shape: left as printed
    assert keay_form_id("Keay LIV/Bis Var. A") == keay_form_id("Keay LIV Bis A") == "Keay LIV bis A"
    assert keay_form_id("Keay LIV Variant F") == "Keay LIV F"
    assert keay_form_id("Keay XXV Z/1") == "Keay XXV Z.1"
    assert keay_form_id("Keay III Similar to IIIB") == keay_form_id("Keay IIIB Sim") == (
        "Keay III B sim."
    )
    assert keay_form_id("Keay XXV Var. 2") == "Keay XXV var. 2"
    assert amphora_ware_from_origin("Southern Spain", "A-AFR") == "A-BET"
    assert amphora_ware_from_origin("Catalunya", "A-AFR") == "A-TAR"
    assert amphora_ware_from_origin("Neapolis (Nabeul)", "A-AFR") == "A-AFR"
    assert amphora_ware_from_origin("Mauretania Caesariensis", "A-AFR") == "A-AFR"
    assert amphora_ware_from_origin("Kos", "A-AFR") == "A-ORI"
    assert amphora_ware_from_origin("Baetica", "A-AFR") == "A-BET"
    assert amphora_ware_from_origin("Not known", "A-AFR") == "A-AFR"

    spec = hpc.load_spec("keay-1984")
    recs = [
        FormRecord(id="Keay IA", ware="A-ROM", vessel_class="amphora", origin="Mauretania",
                   part_types=[PartType.RIM]),
        FormRecord(id="Keay I A", ware="A-AFR", vessel_class="amphora",
                   part_types=[PartType.RIM, PartType.COMPLETE]),
    ]
    out = hpc._apply_rules(spec, recs)
    assert len(out) == 1 and out[0].id == "Keay I A" and out[0].ware == "A-AFR"
    # another typology's name after the Keay type is an equivalence, not part of the id
    vi = hpc._apply_rules(spec, [
        FormRecord(id="Keay VI", ware="A-AFR", vessel_class="amphora", cross_refs=["Beltran 56"]),
        FormRecord(id="Keay VI Africana IIC", ware="A-AFR", vessel_class="amphora"),
    ])
    assert [(r.id, r.cross_refs) for r in vi] == [("Keay VI", ["Beltran 56", "Africana IIC"])]
    # a variant with no origin of its own takes its type's ware
    fam = hpc._apply_rules(spec, [
        FormRecord(id="Keay XIII", ware="A-AFR", vessel_class="amphora", origin="Baetica"),
        FormRecord(id="Keay XIIIC", ware="A-AFR", vessel_class="amphora"),
    ])
    assert {r.id: r.ware for r in fam} == {"Keay XIII": "A-BET", "Keay XIII C": "A-BET"}


def test_hpc_eval_submits_one_job_and_collects_results(monkeypatch, tmp_path) -> None:
    import pytest

    calls: list[str] = []
    monkeypatch.setattr(hpc, "remote_root", lambda: "/scratch/u/iaccm")
    monkeypatch.setattr(hpc, "_check_master", lambda host: None)
    monkeypatch.setattr(hpc, "sync_code", lambda: None)
    monkeypatch.setattr(hpc, "_ensure_model", lambda model, interval: None)
    monkeypatch.setattr(hpc, "_require_account", lambda: None)
    monkeypatch.setattr(hpc.time, "sleep", lambda s: None)
    monkeypatch.setenv("IACCM_INDEX_DIR", str(tmp_path / "index"))
    from iaccm.config import get_settings

    get_settings.cache_clear()

    class R:
        def __init__(self, out: str = "") -> None:
            self.stdout, self.returncode = out, 0

    def fake_remote(host, script, **kw):
        calls.append(script)
        if "sbatch --parsable" in script:
            assert kw.get("stdin") and 'CASES=ars_hayes_67' in kw["stdin"]
            return R("777\n")
        if "squeue" in script:
            return R("")  # already finished
        if "results.jsonl" in script:
            return R('{"case": "ars_hayes_67", "passed": true}\n')
        if "EXIT" in script and "cat" in script and "slurm" not in script:
            return R("0\n")
        return R("PASS  ars_hayes_67\nexit: 0\n")

    monkeypatch.setattr(hpc, "remote", fake_remote)
    hpc.eval_(["ars_hayes_67"], model="Qwen/Qwen3.5-122B-A10B", gpus=None, mem=None, interval=1)
    sub = next(c for c in calls if "sbatch" in c)
    assert "hpc/eval.sbatch" in sub and "/evals/qwen-qwen3-5-122b-a10b/" in sub
    assert "--time=01:00:00" in sub
    res = (tmp_path / "index" / "eval" / "results.jsonl").read_text()
    assert '"ars_hayes_67"' in res

    with pytest.raises(KeyError):  # a mistyped case id fails before anything is submitted
        hpc.eval_(["no_such_case"], model=None, gpus=None, mem=None, interval=1)
    get_settings.cache_clear()
