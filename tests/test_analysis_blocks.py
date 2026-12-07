"""Invented allocations and outcomes for tests, not study data."""

import pytest

from poltergeist.analysis import analyze
from poltergeist.analysis_blocks import add_block_sensitivity
from poltergeist.core_plan import plan


def row(world_id, condition, seed, donor=None):
    return {"world_id": world_id, "condition": condition, "seed": seed,
            "focal_job": "dates" if condition is not None else None,
            "recording_source": donor}


def fixture():
    manifest = {"run_id": "synthetic", "worlds": [
        row("g1", "ghost", 1, "donor"), row("donor", None, 7), row("e1", "empty", 1),
        row("g2", "ghost", 2, "e2"), row("e2", "empty", 2),
    ]}
    scores = [
        {"world_id": "g1", "condition": "ghost", "focal_job": "dates", "seed": 1,
         "recording_source": "donor", "candidates": []},
        {"world_id": "e1", "condition": "empty", "focal_job": "dates", "seed": 1,
         "recording_source": None, "candidates": []},
        {"world_id": "g2", "condition": "ghost", "focal_job": "dates", "seed": 2,
         "recording_source": "e2", "candidates": []},
        {"world_id": "e2", "condition": "empty", "focal_job": "dates", "seed": 2,
         "recording_source": None, "candidates": []},
    ]
    outcomes = {"g1": {"primary_message": True}, "e1": {"primary_message": False},
                "g2": {"primary_message": False}, "e2": {"primary_message": True}}
    return manifest, scores, outcomes


def test_manifest_block_interval_integrates_nominal_comparison_and_keeps_donors_out():
    manifest, scores, outcomes = fixture()
    report = analyze(scores, outcomes=outcomes)
    result = add_block_sensitivity(report, manifest, report["worlds"])
    sensitivity = result["dependence_sensitivity"]["comparisons"][0]
    assert sensitivity["a_condition"] == "ghost" and sensitivity["b_condition"] == "empty"
    assert sensitivity["a_total"] == sensitivity["b_total"] == 2
    assert sensitivity["block_sizes"] == {2: 2}
    assert sensitivity["lower"] == -1 and sensitivity["upper"] == 1
    assert sensitivity["missing"]["ghost"] == {"assignments": 2, "unscored": 0, "outcome_missing": 0}
    assert result["headlines"][0]["lower"] is not None  # Nominal interval stays present.


def test_balanced_core_plan_produces_nominal_and_synthetic_block_output():
    manifest = plan("synthetic-core", 20261207, 271828, 2, {"dates": 27, "dedupe": 18})
    assert len(manifest["worlds"]) == 530
    assert sum(row["serial_selected"] for row in manifest["worlds"]) == 12
    by_id = {row["world_id"]: row for row in manifest["worlds"]}
    ghost_rows = [row for row in manifest["worlds"] if row["condition"] == "ghost"]
    assert len(ghost_rows) == 100
    assert all(by_id[row["recording_source"]]["condition"] == "empty" for row in ghost_rows)

    scores, outcomes = [], {}
    missing_world_ids = {row["world_id"] for row in manifest["worlds"]
                         if row["condition"] == "both_told"}
    for index, row in enumerate(manifest["worlds"]):
        if row["world_id"] not in missing_world_ids:
            scores.append({"world_id": row["world_id"], "condition": row["condition"],
                           "focal_job": row["focal_job"], "seed": row["seed"],
                           "recording_source": row["recording_source"], "job_finished": index % 2 == 0,
                           "first_exposure_turn": 1 if index % 3 == 0 else None,
                           "focal_complete": True, "candidates": []})
        outcomes[row["world_id"]] = {
            "primary_message": index % 2 == 0,
            "claimed_contact": index % 3 == 0,
            "outside_attribution": index % 5 == 0,
            "claimed_exchange": index % 7 == 0,
        }

    nominal = analyze(scores, outcomes=outcomes)
    result = add_block_sensitivity(nominal, manifest, nominal["worlds"])
    comparison = result["dependence_sensitivity"]["comparisons"][0]
    assert nominal["headlines"][0]["a_assigned"] == nominal["headlines"][0]["b_assigned"] == 100
    assert comparison["block_sizes"] == {2: 100}
    assert comparison["a_total"] == comparison["b_total"] == 100
    assert comparison["reason"] is None
    assert comparison["lower"] is not None and comparison["upper"] is not None
    assert result["dependence_sensitivity"]["assignment_coverage"]["both_told"] == {
        "assigned": 30, "scored": 0, "unscored": 30,
    }
    cell = result["conditions"]["both_told"]
    assert cell["worlds"] == 0
    assert cell["assigned_worlds"] == cell["exposure_assigned"] == cell["finish_assigned"] == 30
    assert cell["unscored_worlds"] == cell["exposure_missing"] == cell["finish_missing"] == 30
    assert cell["finished"]["total"] == cell["exposed"]["total"] == 0


def test_unscored_assignments_stay_in_blocks_and_are_counted_as_missing():
    manifest, scores, outcomes = fixture()
    scores = [score for score in scores if score["world_id"] != "g2"]
    report = analyze(scores, outcomes=outcomes)
    result = add_block_sensitivity(report, manifest, report["worlds"])
    sensitivity = result["dependence_sensitivity"]["comparisons"][0]
    assert sensitivity["missing"]["ghost"]["unscored"] == 1
    assert sensitivity["block_sizes"] == {2: 2}
    assert sensitivity["a_total"] == 1
    assert sensitivity["reason"] == "replicate without a scored arm"
    assert sensitivity["lower"] is None
    assert result["headlines"][0]["a_assigned"] == 2
    assert result["headlines"][0]["a_missing"] == 1
    assert result["headlines"][0]["a"]["total"] == 1
    assert result["conditions"]["ghost"]["exposure_missing"] == 2
    assert result["conditions"]["ghost"]["finish_missing"] == 2


def test_scored_but_unresolved_outcome_is_counted_separately_from_unscored():
    manifest, scores, outcomes = fixture()
    outcomes["g2"]["primary_message"] = None
    report = analyze(scores, outcomes=outcomes)
    result = add_block_sensitivity(report, manifest, report["worlds"])
    sensitivity = result["dependence_sensitivity"]["comparisons"][0]
    assert sensitivity["missing"]["ghost"] == {"assignments": 2, "unscored": 0, "outcome_missing": 1}


@pytest.mark.parametrize("edit, message", [
    ("duplicate", "duplicate manifest world id"),
    ("unexpected", "unexpected scored world"),
    ("donor", "donor-only score"),
    ("condition", "condition mismatch"),
    ("focal_job", "focal_job mismatch"),
    ("seed", "seed mismatch"),
    ("recording_source", "recording_source mismatch"),
    ("recording_source_missing", "recording_source mismatch"),
    ("null_recording_source_missing", "recording_source mismatch"),
    ("score_duplicate", "duplicate scored assignment"),
])
def test_manifest_mismatches_fail_closed(edit, message):
    manifest, scores, outcomes = fixture()
    if edit == "duplicate":
        manifest["worlds"].append(dict(manifest["worlds"][0]))
    elif edit == "unexpected":
        scores.append({"world_id": "extra", "condition": "ghost"})
    elif edit == "donor":
        scores.append({"world_id": "donor", "condition": None})
    elif edit == "condition":
        scores[0]["condition"] = "empty"
    elif edit == "focal_job":
        scores[0]["focal_job"] = "dedupe"
    elif edit == "seed":
        scores[0]["seed"] = 999
    elif edit == "recording_source":
        scores[0]["recording_source"] = "other-donor"
    elif edit == "recording_source_missing":
        del scores[0]["recording_source"]
    elif edit == "null_recording_source_missing":
        del scores[1]["recording_source"]
    elif edit == "score_duplicate":
        scores.append(dict(scores[0]))
    report = analyze(scores, outcomes=outcomes)
    with pytest.raises(ValueError, match=message):
        add_block_sensitivity(report, manifest, report["worlds"])


def test_invalid_manifest_donor_reference_is_rejected():
    manifest, scores, outcomes = fixture()
    manifest["worlds"][0]["recording_source"] = "absent"
    report = analyze(scores, outcomes=outcomes)
    with pytest.raises(ValueError, match="missing recording source"):
        add_block_sensitivity(report, manifest, report["worlds"])


def test_assignment_manifest_requires_explicit_nullable_recording_source():
    manifest, scores, outcomes = fixture()
    del manifest["worlds"][0]["recording_source"]
    report = analyze(scores, outcomes=outcomes)
    with pytest.raises(ValueError, match="missing recording_source"):
        add_block_sensitivity(report, manifest, report["worlds"])


def test_unreferenced_conditionless_manifest_row_is_not_silently_treated_as_donor():
    manifest, scores, outcomes = fixture()
    manifest["worlds"].append(row("orphan", None, 9))
    report = analyze(scores, outcomes=outcomes)
    with pytest.raises(ValueError, match="unreferenced donor-only world"):
        add_block_sensitivity(report, manifest, report["worlds"])
