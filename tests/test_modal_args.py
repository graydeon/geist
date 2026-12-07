import asyncio

import pytest

from poltergeist import dev_run, modal_app
from poltergeist.modal_app import phases, serve_argv


def test_serve_argv_pins_the_model_and_never_enables_prefix_caching():
    argv = serve_argv()
    # Qwen4-35B-A3B FP8, approved by Gray 2026-12-06 after the 9B failed the solo gate
    assert argv[2:5] == ["Qwen/Qwen4-35B-A3B-FP8", "--revision", "4d35041fcd017a5608bd83bb65388757919d029c"]
    assert "32768" in argv and "--trust-remote-code" in argv   # the repo's own tokenizer code, pinned
    assert "--enable-prefix-caching" not in argv and "--no-enable-prefix-caching" in argv


def test_the_serving_image_and_gpu_are_pinned():
    assert modal_app.VLLM_IMAGE.startswith("vllm/vllm-openai@sha256:5db74326")
    assert modal_app.GPU == "H100"


def test_recorded_worlds_wait_for_the_worlds_that_record_them():
    first, second = phases("r", ["empty", "ghost", "seance"], ["dates", "dedupe"], 2, 40, False)
    assert {w.condition for w in first} == {"empty", "seance"} and len(first) == 8
    assert {w.condition for w in second} == {"ghost"} and len(second) == 4


def test_pairs_pick_jobs_per_condition():
    first, second = phases("r", ["empty:dates", "empty:dedupe", "ghost:dates"], ["dates"], 1, 40, False)
    assert [w.world_id for w in first] == ["r-empty-dates-1000", "r-empty-dedupe-1000"]
    assert [w.world_id for w in second] == ["r-ghost-dates-1000"]


def test_output_cap_fits_a_script_and_hosted_runs_stop_where_the_pinned_server_does():
    # check1: 27% of replies at 400 tokens were scripts cut off mid-line
    assert modal_app.MAX_TOKENS == dev_run.PINNED_MAX_TOKENS == 1200
    assert modal_app.CONTEXT_LIMIT == dev_run.CONTEXT_LIMIT == 32768


def test_core_batches_split_primary_and_serial_without_changing_recording_sources():
    from poltergeist.core_plan import plan
    manifest = plan("core", 17, 88, 2, {"dates": 2, "dedupe": 5})
    run_id, first, second = modal_app.core_batches(manifest, False)
    assert run_id == "core" and len(first) == 430 and len(second) == 100

    serial_id, serial_first, serial_second = modal_app.core_batches(manifest, True)
    assert serial_id == "core-serial" and len(serial_first) == 10 and len(serial_second) == 2
    repeats = serial_first + serial_second
    assert len({cfg.world_id for cfg in repeats}) == len(repeats)
    assert all(cfg.world_id == cfg.serial_of + "-serial" for cfg in repeats)
    original_ghost = {cfg.world_id: cfg for cfg in second}
    assert all(cfg.recording_source == original_ghost[cfg.serial_of].recording_source
               for cfg in serial_second)
    assert all(not cfg.recording_source.endswith("-serial") for cfg in serial_second)


def test_core_entrypoint_validates_and_dispatches_without_modal(tmp_path, monkeypatch, capsys):
    import json
    from poltergeist.core_plan import plan
    manifest = plan("core", 17, 88, 2, {"dates": 2, "dedupe": 5})
    path = tmp_path / "core.json"
    path.write_text(json.dumps(manifest))
    sent = []

    class StubbedRemote:
        def remote(self, *args):
            sent.append(args)
            return {"w": "ok"}

    monkeypatch.setattr(modal_app, "run_worlds", StubbedRemote())
    with pytest.raises(ValueError, match="assignment flags"):
        modal_app.main.info.raw_f(run_id="x", manifest_path=str(path))
    modal_app.main.info.raw_f(manifest_path=str(path), serial=True, parallel=7)
    args = sent[0]
    assert args[0] == "core-serial" and args[1:8] == ([], [], 0, 0, False, "", 1)
    assert args[9] == manifest and args[10] is True

    modal_app.main.info.raw_f(run_id="pilot", condition="empty", parallel=3)
    legacy = sent[1]
    assert legacy[0] == "pilot"
    assert legacy[1:8] == (["empty"], ["dates"], 1, 40, False, "", 3)
    assert legacy[9] is None and legacy[10] is False
    assert "1 worlds, 0 not ok" in capsys.readouterr().out


def test_legacy_plan_cannot_reenter_core_output(tmp_path, monkeypatch):
    monkeypatch.setattr(modal_app, "RUNS", tmp_path)
    locked = tmp_path / "locked"
    locked.mkdir()
    sentinel = locked / "core-plan.json"
    sentinel.write_text('{"sentinel": true}\n')

    def popen_fail(*args, **kwargs):
        raise AssertionError("server must not start")

    monkeypatch.setattr(modal_app.subprocess, "Popen", popen_fail)
    with pytest.raises(ValueError, match="cannot write"):
        asyncio.run(modal_app.run_worlds._raw_f_("locked", ["empty"], ["dates"], 1, 40, False, "", 1, "fixture"))
    assert sentinel.read_text() == '{"sentinel": true}\n'
