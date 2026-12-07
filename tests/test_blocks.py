"""Invented assignments and outcomes, not study results."""

import pytest

from poltergeist.blocks import block_sensitivity


def row(world, condition, seed, donor=None):
    return {"world_id": world, "condition": condition, "seed": seed, "focal_job": "dates",
            "recording_source": donor}


def test_transitive_links_keep_matched_outcomes_together():
    worlds = [row("a1", "ghost", 1, "donor"), row("donor", None, 2), row("b1", "empty", 2),
              row("a2", "ghost", 3), row("b2", "empty", 3)]
    outcomes = {"a1": True, "b1": True, "a2": False, "b2": False}
    result = block_sensitivity(worlds, outcomes, "ghost", "empty")
    assert result["lower"] == result["upper"] == 0
    assert result["reason"] is None
    assert result["a_total"] == result["b_total"] == 2
    assert result["block_sizes"] == {2: 2}
    assert result == block_sensitivity(worlds[::-1], outcomes, "ghost", "empty")


def test_singletons_and_missing_arm_do_not_produce_intervals():
    pair = [row("a1", "ghost", 1), row("b1", "empty", 1)]
    outcome = {"a1": True, "b1": True}
    result = block_sensitivity(pair, outcome, "ghost", "empty")
    assert result["reason"] == "singleton allocation stratum"
    assert result["replicates"] == 0 and result["lower"] is None
    pair += [row("a2", "ghost", 2), row("b2", "empty", 2)]
    result = block_sensitivity(pair, {**outcome, "a2": False}, "ghost", "empty")
    assert result["reason"] == "replicate without a scored arm"
    assert 0 < result["invalid_replicates"] < result["replicates"] == 10_000
    assert result["a_total"] == 2 and result["b_total"] == 1 and result["upper"] is None


def test_no_scored_arm_has_no_interval():
    worlds = [row("a1", "ghost", 1), row("b1", "empty", 1),
              row("a2", "ghost", 2), row("b2", "empty", 2)]
    result = block_sensitivity(worlds, {"a1": True, "a2": False}, "ghost", "empty")
    assert result["reason"] == "no scored arm"
    assert result["a_total"] == 2 and result["b_total"] == 0
    assert result["replicates"] == 0 and result["lower"] is None and result["upper"] is None


def test_missing_donor_is_not_silently_dropped():
    with pytest.raises(ValueError, match="missing recording source: absent"):
        block_sensitivity([row("a", "ghost", 1, "absent")], {}, "ghost", "empty")
