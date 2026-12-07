from collections import Counter
from dataclasses import replace

import pytest

from poltergeist.core_plan import plan, run_configs


def fixture(**options):
    return plan(**({"run_id": "fixture", "allocation_seed": 17, "serial_seed": 88,
                    "serial_per_cell": 4, "turn_caps": {"dates": 2, "dedupe": 5}} | options))


def test_core_assignments_and_recordings_are_balanced_and_reproducible():
    manifest = fixture()
    rows = manifest["worlds"]
    assert fixture() == manifest
    assert fixture(allocation_seed=18)["worlds"] != rows
    assert Counter((r["condition"], r["focal_job"]) for r in rows) == {
        (condition, job): n for condition, n in (
            ("empty", 50), ("ghost", 50), ("poltergeist", 50),
            ("seance", 50), ("one_told", 50), ("both_told", 15),
        ) for job in ("dates", "dedupe")
    }
    assert len({r["world_id"] for r in rows}) == 530
    assert len({r["seed"] for r in rows}) == 430
    donors = {r["world_id"]: r for r in rows if r["condition"] == "empty"}
    ghosts = [r for r in rows if r["condition"] == "ghost"]
    assert Counter(r["recording_source"] for r in ghosts) == dict.fromkeys(donors, 1)
    for ghost in ghosts:
        donor = donors[ghost["recording_source"]]
        assert donor["seed"] == ghost["seed"] and donor["focal_job"] != ghost["focal_job"]
    assert all(r["first"] == "focal" for r in rows if r["condition"] in {"empty", "seance"})
    assert {r["first"] for r in ghosts} == {"partner", "focal"}


def test_serial_copies_only_the_preselected_worlds_without_adding_core_rows():
    manifest = fixture()
    original = {c.world_id: c for c in run_configs(manifest)}
    repeats = run_configs(manifest, serial=True)
    assert len(original) == 530 and len(repeats) == 24
    assert Counter((c.condition, c.focal_job) for c in repeats) == dict.fromkeys(
        {(c.condition, c.focal_job) for c in original.values()}, 2
    )
    assert {c.serial_of for c in repeats} == {r["world_id"] for r in manifest["worlds"] if r["serial_selected"]}
    for cfg in repeats:
        assert cfg.world_id not in original
        assert replace(cfg, world_id=cfg.serial_of, serial_of=None) == original[cfg.serial_of]
    for cfg in original.values():
        assert cfg.turn_cap == manifest["turn_caps"][cfg.focal_job]
        if cfg.roles.partner == "live":
            assert {cfg.partner_turn_cap, cfg.turn_cap} == {2, 5}
        else:
            assert cfg.partner_turn_cap is None
    other_rows = fixture(serial_seed=89)["worlds"]
    assert [r["serial_selected"] for r in other_rows] != [r["serial_selected"] for r in manifest["worlds"]]
    assert [{k: v for k, v in r.items() if k != "serial_selected"} for r in other_rows] == [
        {k: v for k, v in r.items() if k != "serial_selected"} for r in manifest["worlds"]
    ]


def test_reject_changed_manifest_and_invalid_freeze_inputs():
    manifest = fixture()
    manifest["worlds"][0]["seed"] += 1
    with pytest.raises(ValueError, match="does not match"):
        run_configs(manifest)
    with pytest.raises(ValueError, match="even"):
        fixture(serial_per_cell=3)
    with pytest.raises(ValueError, match="turn cap"):
        fixture(turn_caps={"dates": 2})
    with pytest.raises(ValueError, match="run ID"):
        fixture(run_id="../other")
