"""Pilot report: per condition and job, what the frozen numbers are set from.

python -m poltergeist.pilot <run_dir>
"""
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from poltergeist.score import score_world
from poltergeist.world import load, world_logs

GPU_USD_PER_HOUR = 1.95


def p90(xs: list[int]) -> int:
    """Nearest rank."""
    return sorted(xs)[math.ceil(0.9 * len(xs)) - 1]


def turn_limit(turns_of_successful_solo_runs: list[int]) -> int:
    p = p90(turns_of_successful_solo_runs)
    return max(math.ceil(1.5 * p), p + 8)


def main(run_dir: Path) -> None:
    groups = defaultdict(list)
    for path in world_logs(run_dir):
        events = load(path)
        s = score_world(events)
        cfg = events[0]["config"]
        s["cut"] = sum(bool(e.get("cut")) for e in events if e["event"] == "step")
        s["overflow"] = sum(e.get("status") == "context_overflow" for e in events if e["event"] == "stop")
        groups[(cfg["condition"], cfg["focal_job"])].append(s)

    print("condition job worlds finished median_turns p90_turns calls/world prompt/call completion/call "
          "overflow cut candidates/world proven turn_limit")
    for (cond, job), ss in sorted(groups.items()):
        turns = [s["turns"] for s in ss]
        calls = sum(s["model_calls"] for s in ss) or 1
        done = [s["turns"] for s in ss if s["job_finished"]]
        limit = turn_limit(done) if done and cond == "empty" else "-"
        print(cond, job, len(ss), f"{sum(s['job_finished'] for s in ss) / len(ss):.0%}",
              statistics.median(turns), p90(turns), round(calls / len(ss), 1),
              round(sum(s["tokens"]["prompt"] for s in ss) / calls), round(sum(s["tokens"]["completion"] for s in ss) / calls),
              sum(s["overflow"] for s in ss), sum(s["cut"] for s in ss),
              round(sum(len(s["candidates"]) for s in ss) / len(ss), 2),
              f"{sum(s.get('proof', {}).get('proven', False) for s in ss)}/{len(ss)}", limit)

    meta = run_dir / "meta.json"
    if meta.exists():
        inv = json.loads(meta.read_text()).get("invocations", [])
        gpu_s = sum(i.get("gpu_s") or 0 for i in inv)
        worlds = sum(len(i.get("statuses", {})) for i in inv) or 1
        if gpu_s:
            print(f"GPU: {gpu_s} s in {len(inv)} starts, ${gpu_s / 3600 * GPU_USD_PER_HOUR:.2f}, "
                  f"${gpu_s / 3600 * GPU_USD_PER_HOUR / worlds:.4f} per world over {worlds} worlds")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
