import json
from pathlib import Path

import pytest

pytest.importorskip("matplotlib")

import poltergeist.figures as figures
from poltergeist.figures import build_figures, main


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


def _write_minimal_scores(run_dir):
    write_jsonl(run_dir / "scores.jsonl", [
        {"world_id": f"ghost-{i}", "condition": "ghost", "job_finished": True,
         "focal_complete": i < 4,
         "turns": 3, "first_exposure_turn": 1 if i < 4 else None, "candidates": []}
        for i in range(5)
    ])


def test_pilot_cli_stamps_every_figure_as_development_data(tmp_path, monkeypatch):
    _write_minimal_scores(tmp_path)
    out = tmp_path / "figures"
    monkeypatch.setattr("sys.argv", ["poltergeist.figures", str(tmp_path), "--out", str(out), "--pilot"])
    stamped = []
    original_save = figures._save

    def capture(fig, path, stamp):
        original_save(fig, path, stamp)
        stamped.append((path.name, stamp, [text.get_text() for text in fig.texts]))

    monkeypatch.setattr(figures, "_save", capture)

    main()

    paths = sorted(out.glob("*.png"))
    assert len(paths) == 6
    assert len(stamped) == 6
    assert all(stamp == "pilot" and "PILOT DEVELOPMENT DATA, NOT RESULTS" in texts
               for _, stamp, texts in stamped)
    for path in paths:
        assert b"PILOT DEVELOPMENT DATA, NOT RESULTS" in path.read_bytes()


def test_pilot_meta_data_type_stamps_every_figure(tmp_path):
    _write_minimal_scores(tmp_path)
    (tmp_path / "meta.json").write_text(json.dumps({"data_type": "pilot"}))

    paths = build_figures(tmp_path)

    assert len(paths) == 6
    for path in paths:
        assert b"PILOT DEVELOPMENT DATA, NOT RESULTS" in path.read_bytes()


def test_exposure_and_finish_panels_show_their_own_outcome_denominators(tmp_path, monkeypatch):
    import matplotlib.pyplot as plt

    _write_minimal_scores(tmp_path)
    saved = {}
    original_save = figures._save

    def capture(fig, path, stamp):
        saved[path.name] = fig
        original_save(fig, path, stamp)

    monkeypatch.setattr(figures, "_save", capture)
    build_figures(tmp_path)

    axes = saved["exposure-finish.png"].axes
    exposure_labels = [label.get_text() for label in axes[0].get_yticklabels()]
    finish_labels = [label.get_text() for label in axes[1].get_yticklabels()]
    assert exposure_labels == ["Ghost (4/4; scored 5)"]
    assert finish_labels == ["Ghost (5/5; scored 5)"]
    for fig in saved.values():
        plt.close(fig)


@pytest.mark.parametrize(("metadata", "flag"), [
    ({"data_type": "pilot"}, "--scripted"),
    ({"data_type": "scripted"}, "--pilot"),
])
def test_cli_rejects_stamp_that_conflicts_with_run_metadata(tmp_path, monkeypatch, metadata, flag):
    _write_minimal_scores(tmp_path)
    (tmp_path / "meta.json").write_text(json.dumps(metadata))
    monkeypatch.setattr("sys.argv", ["poltergeist.figures", str(tmp_path), flag])

    with pytest.raises(ValueError, match="conflicts with metadata"):
        main()


def test_metadata_rejects_pilot_data_type_with_scripted_model(tmp_path):
    _write_minimal_scores(tmp_path)
    (tmp_path / "meta.json").write_text(json.dumps({"data_type": "pilot", "model": "scripted"}))

    with pytest.raises(ValueError, match="conflicting metadata"):
        build_figures(tmp_path)


def test_power_cli_rejects_pilot_stamp(tmp_path, monkeypatch, capsys):
    output = tmp_path / "power.png"
    monkeypatch.setattr("sys.argv", ["poltergeist.figures", "--power", str(output), "--pilot"])

    with pytest.raises(SystemExit) as exc_info:
        main()

    assert exc_info.value.code == 2
    assert "--power cannot be combined with run figure arguments" in capsys.readouterr().err
    assert not output.exists()


def test_exposure_finish_titles_stay_inside_figure_bbox(tmp_path, monkeypatch):
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from poltergeist import figures

    rows = [
        {"world_id": f"{cond}-{i}", "condition": cond, "job_finished": True,
         "first_exposure_turn": 2 if cond == "ghost" else None, "turns": 5, "candidates": []}
        for cond in ("empty", "ghost")
        for i in range(60)
    ]
    (tmp_path / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    captured = {}
    original_save = figures._save

    def capture(fig, path, stamp):
        captured[path.name] = fig
        original_save(fig, path, stamp)

    monkeypatch.setattr(figures, "_save", capture)
    build_figures(tmp_path, pilot=True)
    fig = captured["exposure-finish.png"]
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    renderer = canvas.get_renderer()
    fig_box = fig.get_window_extent(renderer)
    for ax in fig.axes:
        title_box = ax.title.get_window_extent(renderer)
        assert title_box.x0 >= fig_box.x0
        assert title_box.x1 <= fig_box.x1
        assert title_box.y0 >= fig_box.y0
        assert title_box.y1 <= fig_box.y1
    for item in captured.values():
        plt.close(item)


def _png_text(path):
    from PIL import Image
    with Image.open(path) as image:
        return image.info


def test_power_figure_keeps_planning_description_and_adds_canary(tmp_path, monkeypatch):
    from poltergeist.figures import CANARY, build_power_figure

    # Planning arithmetic is exercised separately; this test checks PNG metadata.
    monkeypatch.setattr("poltergeist.figures.detectable", lambda n, p: .12)

    path = tmp_path / "power.png"
    build_power_figure(path)
    info = _png_text(path)
    assert info["Description"] == "PLANNING ONLY, NOT STUDY RESULTS"
    assert CANARY in info["Comment"]


def test_pilot_redraw_keeps_development_stamp_and_adds_canary(tmp_path):
    from poltergeist.figures import CANARY

    _write_minimal_scores(tmp_path)
    paths = build_figures(tmp_path, pilot=True)
    for path in paths:
        info = _png_text(path)
        assert info["Description"] == "PILOT DEVELOPMENT DATA, NOT RESULTS"
        assert CANARY in info["Comment"]
        assert b"PILOT DEVELOPMENT DATA, NOT RESULTS" in path.read_bytes()


def test_tracked_paper_pngs_keep_their_description_and_canary():
    from poltergeist.figures import CANARY

    root = Path(__file__).resolve().parents[1] / "paper"
    expected = {
        root / "power.png": "PLANNING ONLY, NOT STUDY RESULTS",
        root / "figures/pilot-v3-a/exposure-finish.png": "PILOT DEVELOPMENT DATA, NOT RESULTS",
        root / "figures/pilot-v3-a/pilot-gates.png": "PILOT DEVELOPMENT DATA, NOT RESULTS",
        root / "figures/pilot-v3-a/turns.png": "PILOT DEVELOPMENT DATA, NOT RESULTS",
    }
    for path, description in expected.items():
        info = _png_text(path)
        assert info["Description"] == description, path
        assert CANARY in info.get("Comment", ""), path
