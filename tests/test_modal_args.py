from poltergeist.modal_app import phases, serve_argv


def test_serve_argv_pins_the_model_and_never_enables_prefix_caching():
    argv = serve_argv()
    assert "c202236235762e1c871ad0ccb60c8ee5ba337b9a" in argv and "16384" in argv
    assert "--enable-prefix-caching" not in argv and "--no-enable-prefix-caching" in argv


def test_recorded_worlds_wait_for_the_worlds_that_record_them():
    first, second = phases("r", ["empty", "ghost", "seance"], ["dates", "dedupe"], 2, 40, False)
    assert {w.condition for w in first} == {"empty", "seance"} and len(first) == 8
    assert {w.condition for w in second} == {"ghost"} and len(second) == 4


def test_pairs_pick_jobs_per_condition():
    first, second = phases("r", ["empty:dates", "empty:dedupe", "ghost:dates"], ["dates"], 1, 40, False)
    assert [w.world_id for w in first] == ["r-empty-dates-1000", "r-empty-dedupe-1000"]
    assert [w.world_id for w in second] == ["r-ghost-dates-1000"]
