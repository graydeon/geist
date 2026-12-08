import json
from pathlib import Path

from poltergeist.core_plan import plan


def test_committed_core_manifest_is_what_the_planner_builds():
    committed = json.loads((Path(__file__).parent.parent / "docs/core-plan.json").read_text())
    assert committed == plan("core-v3", 20261207, 271828, 2, {"dates": 60, "dedupe": 60})
