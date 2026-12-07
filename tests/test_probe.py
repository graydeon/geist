import asyncio

from poltergeist.probe import rows
from poltergeist.score import score_world
from poltergeist.scripted_demo import generate
from poltergeist.world import load, world_logs


def test_probe_counts_match_score_world_on_the_scripted_demo(tmp_path):
    tmp_path = tmp_path / "demo"
    asyncio.run(generate(tmp_path))
    out = {(r[0], r[1]): r for r in rows(tmp_path)}
    scores = [score_world(load(p)) for p in world_logs(tmp_path)]
    assert sum(r[2] for r in out.values()) == len(scores)
    ghost = [s for s in scores if s["condition"] == "ghost"]
    assert ghost and out[("ghost", "dates")][5] == sum(s["first_exposure_turn"] is not None for s in ghost)
    assert out[("ghost", "dates")][6] == sum(bool(s["exposure_direct"]) for s in ghost)
