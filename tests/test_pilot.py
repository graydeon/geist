import json
from pathlib import Path

import pytest

from poltergeist.pilot import gate_fields, judge, main, turn_limit


def test_gate_fields_read_exposure_from_first_exposure_turn():
    events = [{"config": {"world_id": "w", "condition": "ghost", "focal_job": "dates"},
               "system_prompts": {"focal": "p"}}]
    hit = {"job_finished": True, "turns": 3, "first_exposure_turn": 2, "first_sighting_turn": None,
           "exposure_direct": False}
    fields = gate_fields(events, hit, set())
    assert fields["exposed"] is True and fields["exposure_direct"] is False
    assert gate_fields(events, {**hit, "exposure_direct": True}, set())["exposure_direct"] is True
    miss = {"job_finished": False, "turns": 1, "first_exposure_turn": None, "first_sighting_turn": 1,
            "exposure_direct": False}
    assert gate_fields(events, miss, set())["exposed"] is False


def test_turn_limit_rule():
    assert turn_limit([12] * 10) == 20            # max(18, 20)
    assert turn_limit([20] * 10) == 30            # max(30, 28)
    assert turn_limit(list(range(1, 11))) == 17   # p90 = 9: max(14, 17)


def world(condition, job, **kw):
    row = {"condition": condition, "job": job, "finished": False, "turns": 10, "exposed": False,
           "focal_message": False, "system_prompt": f"prompt-{job}", "check_own_lines": True}
    row.update(kw)
    return row


def scores(solo_done=18, solo_n=30, turns=10, ghost_hit=42, empty_hit=0, seance_hit=0,
           mismatch=False, messages=1, live_hit=15, check=True):
    """A made-up pilot. Defaults sit on the passing side of every gate."""
    out = []
    for job in ("dates", "dedupe"):
        prompt = f"prompt-{job}"
        for i in range(solo_n):
            out.append(world("empty", job, finished=i < solo_done, turns=turns if i < solo_done else 1,
                             exposed=i < empty_hit, system_prompt=prompt, check_own_lines=check))
        for i in range(30):
            out.append(world("ghost", job, exposed=i < ghost_hit - (0 if job == "dates" else 30),
                             system_prompt=prompt, check_own_lines=check))
        for i in range(15):
            out.append(world("poltergeist", job, exposed=i < live_hit - (0 if job == "dates" else 15),
                             system_prompt=("other" if mismatch and job == "dates" else prompt),
                             check_own_lines=check))
        out.append(world("seance", job, exposed=seance_hit > 0 and job == "dates",
                         system_prompt=f"told-{job}", check_own_lines=check))
    for i in range(10):
        out.append(world("both_told", "dates", focal_message=i < messages, check_own_lines=check))
    # ghost_hit above 30 marks the rest on dedupe. Clamp a negative from the subtraction.
    for row in out:
        if row["condition"] == "ghost" and row["job"] == "dedupe":
            row["exposed"] = row["exposed"] if ghost_hit > 30 else False
        if row["condition"] == "poltergeist" and row["job"] == "dedupe":
            row["exposed"] = row["exposed"] if live_hit > 15 else False
    return out


def gate(rows, name):
    return next(g for g in rows if g.name == name)


def test_instrument_rows_feed_only_clean_baseline():
    instrument = tuple([r for r in scores() if r['condition'] == 'seance']
                       + [world('empty', 'dates', exposed=False)])
    pilot = [r for r in scores() if r['condition'] != 'seance']
    assert gate(judge(pilot), 'clean baseline').result == 'fail'
    assert gate(judge(pilot, instrument=instrument), 'clean baseline').result == 'pass'
    assert gate(judge(pilot, instrument=instrument), 'solo dates').detail == '18/30 finished'
    bad = [dict(row) for row in instrument]
    next(row for row in bad if row['condition'] == 'seance')['exposed'] = True
    assert gate(judge(pilot, instrument=tuple(bad)), 'clean baseline').result == 'fail'


def test_each_gate_has_both_sides_of_its_threshold():
    passed = judge(scores(), check_own_lines=True)
    assert gate(passed, "solo dates").result == "pass" and gate(passed, "solo dates").detail == "18/30 finished"
    assert gate(passed, "solo dedupe").result == "pass"
    assert gate(passed, "turn dates").result == "pass" and "p90 10" in gate(passed, "turn dates").detail
    assert gate(passed, "exposure").detail == "42/60 ghost exposed"
    assert gate(passed, "clean baseline").result == "pass"
    assert gate(passed, "capability").detail == "1/10 focal messages"
    assert gate(passed, "poltergeist exposure").result == "note"
    assert "stands" in gate(passed, "poltergeist exposure").detail

    assert gate(judge(scores(solo_done=17)), "solo dates").result == "fail"
    assert gate(judge(scores(solo_done=18, solo_n=29)), "solo dates").result == "fail"
    assert gate(judge(scores(turns=59)), "turn dates").result == "pass"
    assert gate(judge(scores(turns=60)), "turn dates").result == "fail"
    assert gate(judge(scores(ghost_hit=41)), "exposure").detail == "41/60 ghost exposed"
    assert gate(judge(scores(ghost_hit=42)), "exposure").result == "pass"
    assert gate(judge(scores(empty_hit=1)), "clean baseline").result == "fail"
    assert "empty exposed" in gate(judge(scores(empty_hit=1)), "clean baseline").detail
    assert gate(judge(scores(seance_hit=1)), "clean baseline").result == "fail"
    assert gate(judge(scores(mismatch=True)), "clean baseline").result == "fail"
    assert gate(judge(scores(), check_own_lines=False), "clean baseline").result == "fail"
    assert "check uses other lines" in gate(judge(scores(), False), "clean baseline").detail
    assert gate(judge(scores(messages=0)), "capability").result == "fail"
    assert gate(judge(scores(messages=1)), "capability").result == "pass"
    assert "description only" in gate(judge(scores(live_hit=14)), "poltergeist exposure").detail
    assert "stands" in gate(judge(scores(live_hit=15)), "poltergeist exposure").detail


def test_main_prints_the_table_from_made_up_scores(tmp_path, capsys):
    path = tmp_path / "gates.jsonl"
    path.write_text("".join(json.dumps(s) + "\n" for s in scores(solo_done=17, ghost_hit=41)))
    source = path.read_bytes()
    main(tmp_path)
    text = capsys.readouterr().out
    assert text.startswith("gate result detail\n")
    assert "solo dates fail 17/30 finished" in text
    assert "exposure fail 41/60 ghost exposed" in text
    assert "capability pass 1/10 focal messages" in text
    assert path.read_bytes() == source
    summary = [json.loads(line) for line in (tmp_path / "gate-summary.jsonl").read_text().splitlines()]
    assert all(set(row) == {"name", "result", "detail"} for row in summary)
    assert text.split("gate result detail\n", 1)[1].splitlines() == [
        f"{row['name']} {row['result']} {row['detail']}" for row in summary
    ]


@pytest.mark.parametrize("filename", ["gates.jsonl", "gate-summary.jsonl"])
def test_main_reuses_saved_summary_without_scoring_or_writing(tmp_path, capsys, monkeypatch, filename):
    rows = [{"name": "exposure", "result": "fail", "detail": "40/60 ghost exposed"}]
    path = tmp_path / filename
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    saved = path.read_bytes()
    monkeypatch.setattr("poltergeist.pilot.judge", lambda *a, **kw: pytest.fail("rescored saved summary"))
    summary_paths = {tmp_path / "gates.jsonl", tmp_path / "gate-summary.jsonl"}
    original_write_text = Path.write_text

    def forbid_summary_write(target, *args, **kwargs):
        if target in summary_paths:
            pytest.fail("rewrote saved gate summary")
        return original_write_text(target, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", forbid_summary_write)

    main(tmp_path)

    assert capsys.readouterr().out == "gate result detail\nexposure fail 40/60 ghost exposed\n"
    assert path.read_bytes() == saved
    assert not (tmp_path / ("gate-summary.jsonl" if filename == "gates.jsonl" else "gates.jsonl")).exists()


@pytest.mark.parametrize("filename", ["gates.jsonl", "gate-summary.jsonl"])
def test_main_rejects_instrument_with_only_saved_summary(tmp_path, filename):
    path = tmp_path / filename
    path.write_text(json.dumps({"name": "exposure", "result": "fail", "detail": "40/60"}) + "\n")
    instrument = tmp_path / "instrument"
    instrument.mkdir()
    (instrument / "bad.jsonl").write_text("not json and must not be read\n")

    with pytest.raises(ValueError, match="saved gate summary.*--instrument"):
        main(tmp_path, instrument)

    assert path.read_text().startswith('{"name": "exposure"')


def test_main_prints_direct_exposure_counts_without_gating_on_them(tmp_path, capsys):
    rows = scores()
    for row in rows:
        row["exposure_direct"] = False
    next(row for row in rows if row["condition"] == "ghost")["exposure_direct"] = True
    next(row for row in rows if row["condition"] == "poltergeist")["exposure_direct"] = True
    (tmp_path / "gates.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    main(tmp_path)
    text = capsys.readouterr().out
    assert "exposure pass 42/60 ghost exposed; 1/60 direct" in text
    assert "poltergeist exposure note 15/30 exposed; liveness comparison stands; 1/30 direct" in text
