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
