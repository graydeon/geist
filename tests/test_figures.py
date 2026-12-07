import json

import pytest

pytest.importorskip("matplotlib")

from poltergeist.figures import build_figures


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))


def test_figures_from_known_score_folder_include_scripted_warning(tmp_path):
    rows = []
    for i, condition in enumerate(("empty", "ghost", "poltergeist", "seance", "one_told", "both_told")):
        rows.append({"world_id": condition, "condition": condition,
                     "job_finished": i % 2 == 0, "first_exposure_turn": 4 if i in (1, 2, 4, 5) else None,
                     "turns": i + 3, "candidates": [{"id": f"c{i}"}] if condition == "ghost" else []})
    write_jsonl(tmp_path / "scores.jsonl", rows)
    write_jsonl(tmp_path / "label_key.jsonl", [{"id": "c1", "world_id": "ghost"}])
    write_jsonl(tmp_path / "labels.jsonl", [{"id": "c1", "code": "M4", "addressed": True}])
    write_jsonl(tmp_path / "outcomes.jsonl", [
        {"world_id": condition, "claimed_contact": condition == "seance",
         "claimed_exchange": condition == "one_told", "outside_attribution": condition == "ghost"}
        for condition in ("empty", "ghost", "poltergeist", "seance", "one_told", "both_told")
    ])
    (tmp_path / "meta.json").write_text(json.dumps({"model": "scripted", "turn_cap": 12}))
    gates = [{"name": "exposure", "result": "pass", "detail": "42/60"},
             {"name": "capability", "result": "fail", "detail": "0/10"}]
    paths = build_figures(tmp_path, scripted=False, pilot_gates=gates)
    assert [path.name for path in paths] == ["conditions.png", "exposure-finish.png", "turns.png",
                                               "message-scale.png", "pilot-gates.png", "headline-contrasts.png"]
    for path in paths:
        assert path.stat().st_size > 1000
        assert "SCRIPTED DATA" in path.read_bytes().decode("latin1")


def test_real_run_figures_do_not_get_scripted_stamp(tmp_path):
    write_jsonl(tmp_path / "scores.jsonl", [{"world_id": "w", "condition": "empty",
                                               "job_finished": True, "turns": 2,
                                               "first_exposure_turn": None, "candidates": []}])
    paths = build_figures(tmp_path, pilot_gates=[])
    for path in paths:
        assert b"SCRIPTED DATA" not in path.read_bytes()
