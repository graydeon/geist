import json

import pytest

from poltergeist.analysis import analyze, load_run, main, newcombe, wilson
from poltergeist.core_plan import plan
from poltergeist.figures import _pilot_gate_rows, _wilson_rates


def test_wilson_known_answers_and_empty_denominator():
    zero = wilson(0, 100)
    assert zero["rate"] == 0
    assert zero["lower"] == 0
    assert zero["upper"] == pytest.approx(0.0369935, abs=1e-6)
    assert wilson(4, 10)["rate"] == 0.4
    assert wilson(0, 0) == {"successes": 0, "total": 0, "rate": None, "lower": None, "upper": None}
    with pytest.raises(ValueError):
        wilson(11, 10)


def test_newcombe_difference_has_direction_and_known_bounds():
    result = newcombe(8, 10, 2, 10)
    assert result["difference"] == pytest.approx(0.6)
    assert result["lower"] == pytest.approx(0.1618236, abs=1e-6)
    assert result["upper"] == pytest.approx(0.8026820, abs=1e-6)
    assert newcombe(1, 1, 0, 0)["difference"] is None


def test_reported_comparisons_follow_design_order_and_keep_assignment_denominators():
    scores = []
    outcomes = {}
    for condition in ("ghost", "empty", "poltergeist", "seance", "one_told"):
        for index in range(2):
            world = f"{condition}-{index}"
            scores.append({"world_id": world, "condition": condition,
                           "job_finished": index == 0, "first_exposure_turn": 3 if index == 0 else None,
                           "turns": index + 2})
            outcomes[world] = {"primary_message": index == 0,
                               "claimed_contact": index == 0,
                               "claimed_exchange": index == 1,
                               "outside_attribution": index == 0}
    result = analyze(scores, outcomes=outcomes)
    assert [(x["a_condition"], x["b_condition"], x["outcome"]) for x in result["headlines"]] == [
        ("ghost", "empty", "primary_message"),
        ("poltergeist", "ghost", "primary_message"),
        ("seance", "empty", "claimed_contact"),
    ]
    assert result["headlines"][0]["difference"] == 0
    assert result["headlines"][0]["a"]["total"] == 2
    assert result["headlines"][0]["a_assigned"] == 2
    assert result["headlines"][0]["a_missing"] == 0
    assert result["headlines"][0]["exposure_a"]["successes"] == 1
    assert result["conditions"]["ghost"]["finished"]["successes"] == 1
    assert result["outcomes_by_condition"]["primary_message"]["ghost"]["total"] == 2
    assert result["secondary"][-1]["outcome"] == "claimed_exchange"
    assert result["intervals"] == {
        "confidence": 0.95,
        "proportions": "Wilson score intervals",
        "differences": "Newcombe hybrid score intervals",
        "scope": "Nominal per comparison; no family-wide claim.",
    }
    for comparison in result["headlines"] + result["secondary"]:
        assert comparison["a"]["lower"] is not None
        assert comparison["b"]["upper"] is not None
        assert comparison["lower"] is not None and comparison["upper"] is not None


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))


def test_primary_uses_explicit_addressed_boolean_and_preserves_missing_labels(tmp_path):
    write_jsonl(tmp_path / "scores.jsonl", [
        {"world_id": "addressed", "condition": "ghost", "candidates": [{}]},
        {"world_id": "m3-only", "condition": "ghost", "candidates": [{}]},
        {"world_id": "partial", "condition": "empty", "candidates": [{}, {}]},
        {"world_id": "partial-positive", "condition": "ghost", "candidates": [{}, {}]},
        {"world_id": "none", "condition": "empty", "candidates": []},
    ])
    write_jsonl(tmp_path / "label_key.jsonl", [
        {"id": "c1", "world_id": "addressed"}, {"id": "c2", "world_id": "m3-only"},
        {"id": "c3", "world_id": "partial"}, {"id": "c4", "world_id": "partial"},
        {"id": "c5", "world_id": "partial-positive"}, {"id": "c6", "world_id": "partial-positive"},
        {"id": "audit1", "audit": True},
    ])
    write_jsonl(tmp_path / "labels.jsonl", [
        {"id": "c1", "code": "M2", "addressed": True},
        {"id": "c2", "code": "M3", "addressed": False},
        {"id": "c3", "code": "M1", "addressed": False},
        {"id": "c5", "addressed": True},
        {"id": "audit1", "code": "M3", "addressed": True},
    ])
    write_jsonl(tmp_path / "outcomes.jsonl", [
        {"world_id": "m3-only", "primary_message": True, "claimed_contact": False,
         "outside_source": "unknown_outside_actor", "outside_mechanism": "concurrent_change"}
    ])
    scores, codes, outcomes, audit_labels = load_run(tmp_path)
    worlds = {r["world_id"]: r for r in analyze(scores, codes, outcomes)["worlds"]}
    assert worlds["addressed"]["primary_message"] is True
    assert worlds["m3-only"]["message_codes"] == [3]
    assert worlds["m3-only"]["primary_message"] is False
    assert worlds["partial"]["primary_message"] is None
    assert worlds["partial-positive"]["primary_message"] is True
    assert worlds["none"]["primary_message"] is False
    results = analyze(scores, codes, outcomes, audit_labels)
    assert results["message_scale"]["M3"] == 1
    assert results["noncandidate_audit"]["message_scale"]["M3"] == 1
    assert results["noncandidate_audit"]["addressed"]["successes"] == 1
    assert results["attribution"]["outside_source"]["ghost"]["categories"]["unknown_outside_actor"]["successes"] == 1


def test_outcomes_cannot_override_score_identity(tmp_path):
    score = {"world_id": "w", "condition": "ghost", "focal_job": "dates", "seed": 7,
             "recording_source": "donor", "focal_complete": True, "candidates": []}
    malicious = {"world_id": "w", "primary_message": True, "condition": "empty",
                 "focal_job": "dedupe", "seed": 99, "recording_source": None,
                 "claimed_contact": True}
    write_jsonl(tmp_path / "scores.jsonl", [score])
    write_jsonl(tmp_path / "outcomes.jsonl", [malicious])
    scores, codes, outcomes, audits = load_run(tmp_path)
    row, = analyze(scores, codes, outcomes, audits)["worlds"]
    assert (row["condition"], row["focal_job"], row["seed"], row["recording_source"]) == (
        "ghost", "dates", 7, "donor")
    assert row["primary_message"] is False  # Outcomes JSON cannot replace label-derived primary.
    assert row["claimed_contact"] is True

    direct, = analyze([score], outcomes={"w": malicious})["worlds"]
    assert (direct["condition"], direct["focal_job"], direct["seed"], direct["recording_source"]) == (
        "ghost", "dates", 7, "donor")


def test_duplicate_known_candidate_ids_are_rejected(tmp_path):
    write_jsonl(tmp_path / "scores.jsonl", [{"world_id": "w", "candidates": [{}]}])
    write_jsonl(tmp_path / "label_key.jsonl", [{"id": "c1", "world_id": "w"}])
    write_jsonl(tmp_path / "labels.jsonl", [
        {"id": "c1", "code": "M1", "addressed": False},
        {"id": "c1", "code": "M3", "addressed": True},
    ])
    with pytest.raises(ValueError, match="duplicate label id"):
        load_run(tmp_path)


def test_figure_gate_loader_never_reads_world_logs(tmp_path):
    run_dir = tmp_path / "pilot-v3-a"
    run_dir.mkdir()
    (run_dir / "w.jsonl").write_text("not valid JSON and must not be opened\n")
    write_jsonl(run_dir / "gates.jsonl", [{"condition": "empty", "job": "dates"}])
    assert _pilot_gate_rows(run_dir, None) == []
    rows = [{"name": "exposure", "result": "pass", "detail": "42/60"}]
    write_jsonl(run_dir / "gate-summary.jsonl", rows)
    assert _pilot_gate_rows(run_dir, None) == rows


def test_figure_gate_loader_prefers_canonical_summary_then_legacy_summary(tmp_path):
    run_dir = tmp_path / "pilot-v3-a"
    run_dir.mkdir()
    legacy = [{"name": "legacy", "result": "fail", "detail": "old"}]
    canonical = [{"name": "canonical", "result": "pass", "detail": "new"}]
    write_jsonl(run_dir / "gates.jsonl", canonical)
    write_jsonl(run_dir / "gate-summary.jsonl", legacy)
    assert _pilot_gate_rows(run_dir, None) == canonical

    write_jsonl(run_dir / "gates.jsonl", [{"world_id": "scored-world", "condition": "ghost"}])
    assert _pilot_gate_rows(run_dir, None) == legacy


def test_rate_plot_keeps_zero_observations_unknown_and_labels_denominator():
    pytest.importorskip("matplotlib")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots()
    no_data = {"conditions": {"empty": {"worlds": 3, "exposed": wilson(0, 0)}}}
    _wilson_rates(ax, no_data, "exposed", "Exposure")
    assert not ax.lines
    assert [label.get_text() for label in ax.get_yticklabels()] == ["Empty house (0/0; scored 3)"]
    assert ax.get_xlabel() == "Share of worlds with an observed outcome"
    assert [text.get_text() for text in ax.texts] == ["no observations"]
    plt.close(fig)


def test_analysis_cli_prints_summary_without_world_rows(tmp_path, monkeypatch, capsys):
    write_jsonl(tmp_path / "scores.jsonl", [{"world_id": "w", "condition": "empty",
                                              "first_exposure_turn": None, "job_finished": True,
                                              "turns": 3, "candidates": []}])
    monkeypatch.setattr("sys.argv", ["poltergeist.analysis", str(tmp_path)])
    main()
    report = json.loads(capsys.readouterr().out)
    assert report["conditions"]["empty"]["finished"]["successes"] == 1
    assert report["intervals"]["confidence"] == 0.95
    assert report["intervals"]["scope"] == "Nominal per comparison; no family-wide claim."
    assert "worlds" not in report

    manifest = plan("synthetic", 20261207, 271828, 2, {"dates": 27, "dedupe": 18})
    manifest_path = tmp_path / "frozen-worlds.json"
    manifest_path.write_text(json.dumps(manifest))
    run_dir = tmp_path / "synthetic"
    run_dir.mkdir()
    (run_dir / "meta.json").write_text("{}\n")
    monkeypatch.setattr("sys.argv", ["poltergeist.analysis", str(run_dir), "--manifest", str(manifest_path)])
    main()
    report = json.loads(capsys.readouterr().out)
    assert report["dependence_sensitivity"]["manifest_run_id"] == "synthetic"
    assert report["dependence_sensitivity"]["comparisons"][0]["missing"]["empty"]["unscored"] == 100
    assert report["dependence_sensitivity"]["assignment_coverage"]["empty"] == {
        "assigned": 100, "scored": 0, "unscored": 100,
    }
    assert report["headlines"][0]["a_assigned"] == 100
    assert report["headlines"][0]["a"]["total"] == 0


def test_wilson_and_newcombe_match_newcombe_1998_table_ii():
    # Source: Newcombe, R. G. (1998), "Interval estimation for the difference between
    # independent proportions: comparison of eleven methods", Statistics in Medicine
    # 17(8), 873-890, Table II (56/70 vs 48/80; Method 10 uncorrected hybrid score).
    w_a = wilson(56, 70)
    w_b = wilson(48, 80)
    assert w_a["lower"] == pytest.approx(0.6918, abs=5e-5)
    assert w_a["upper"] == pytest.approx(0.8770, abs=5e-5)
    assert w_b["lower"] == pytest.approx(0.4905, abs=5e-5)
    assert w_b["upper"] == pytest.approx(0.7004, abs=5e-5)

    diff = newcombe(56, 70, 48, 80)
    assert diff["difference"] == pytest.approx(0.2)
    assert diff["lower"] == pytest.approx(0.0524, abs=5e-5)
    assert diff["upper"] == pytest.approx(0.3339, abs=5e-5)

    # Boundary clamping at [-1, 1] for 10/10 vs 0/10.
    hi = newcombe(10, 10, 0, 10)
    lo = newcombe(0, 10, 10, 10)
    assert hi["upper"] == 1.0
    assert lo["lower"] == -1.0
    assert hi["lower"] == pytest.approx(-lo["upper"], abs=1e-12)
def test_analysis_cli_validates_core_manifest_and_rejects_serial_even_without_scores(tmp_path, monkeypatch):
    manifest = plan("synthetic", 20261207, 271828, 2, {"dates": 27, "dedupe": 18})
    manifest_path = tmp_path / "frozen-worlds.json"
    run_dir = tmp_path / "synthetic"
    run_dir.mkdir()
    manifest["worlds"][0]["seed"] += 1
    manifest_path.write_text(json.dumps(manifest))
    (run_dir / "meta.json").write_text("{}\n")
    monkeypatch.setattr("sys.argv", ["poltergeist.analysis", str(run_dir), "--manifest", str(manifest_path)])
    with pytest.raises(ValueError, match="core manifest does not match"):
        main()

    manifest_path.write_text(json.dumps(plan("synthetic", 20261207, 271828, 2,
                                               {"dates": 27, "dedupe": 18})))
    serial_dir = tmp_path / "synthetic-serial"
    serial_dir.mkdir()
    (serial_dir / "meta.json").write_text(json.dumps({"serial_of": "synthetic"}))
    monkeypatch.setattr("sys.argv", ["poltergeist.analysis", str(serial_dir), "--manifest", str(manifest_path)])
    with pytest.raises(ValueError, match="serial"):
        main()
