"""Attach preregistered block sensitivity to a nominal analysis report."""
from poltergeist.blocks import block_sensitivity


def _empty_rate() -> dict:
    return {"successes": 0, "total": 0, "rate": None, "lower": None, "upper": None}


def add_block_sensitivity(report: dict, manifest: dict, scored_worlds: list[dict]) -> dict:
    """Add manifest-backed sensitivity and recover assigned counts.

    Nominal interval denominators remain observed outcomes. Unscored assignments
    count as missing in nominal assigned totals and in the sensitivity output.
    Donor-only rows join blocks but never supply outcomes or assignment counts.
    Per-condition ``worlds`` remains the count of score rows; manifest counts
    are exposed separately.
    """
    worlds = manifest.get("worlds")
    if not isinstance(worlds, list):
        raise ValueError("manifest must contain a worlds list")
    assignment_ids = set()
    all_ids = set()
    donor_ids = set()
    for row in worlds:
        if not isinstance(row, dict):
            raise ValueError("manifest worlds must be objects")
        source = row.get("recording_source")
        if source is not None:
            if not isinstance(source, str) or not source:
                raise ValueError("recording_source must be a world id or null")
            donor_ids.add(source)
        world_id = row.get("world_id")
        if not isinstance(world_id, str) or not world_id:
            raise ValueError("manifest world requires a non-empty world_id")
        if world_id in all_ids:
            raise ValueError(f"duplicate manifest world id: {world_id}")
        all_ids.add(world_id)
        if "condition" not in row:
            raise ValueError(f"manifest world {world_id} is missing condition")
        if row["condition"] is not None:
            for field in ("focal_job", "recording_source"):
                if field not in row:
                    raise ValueError(f"assignment {world_id} is missing {field}")
    missing_donors = donor_ids - all_ids
    if missing_donors:
        raise ValueError(f"missing recording source: {min(missing_donors)}")

    by_id = {}
    for row in worlds:
        world_id = row["world_id"]
        by_id[world_id] = row
        if not isinstance(row.get("seed"), int) or isinstance(row.get("seed"), bool):
            raise ValueError(f"manifest world {world_id} requires an integer seed")
        condition = row.get("condition")
        if condition is None:
            if world_id not in donor_ids:
                raise ValueError(f"unreferenced donor-only world: {world_id}")
            if row.get("focal_job") is not None:
                raise ValueError(f"donor-only world {world_id} cannot have a focal job")
            continue
        focal_job = row.get("focal_job")
        if not isinstance(condition, str) or not condition or not isinstance(focal_job, str) or not focal_job:
            raise ValueError(f"assignment {world_id} requires non-empty condition and focal_job")
        assignment_ids.add(world_id)

    scored_by_id = {}
    for row in scored_worlds:
        world_id = row.get("world_id")
        if world_id not in assignment_ids:
            raise ValueError(f"unexpected scored world or donor-only score: {world_id}")
        if world_id in scored_by_id:
            raise ValueError(f"duplicate scored assignment: {world_id}")
        planned = by_id[world_id]
        for field in ("condition", "focal_job", "seed", "recording_source"):
            if field not in row or row[field] != planned.get(field):
                raise ValueError(f"{field} mismatch for {world_id}")
        scored_by_id[world_id] = row

    conditions = {condition: dict(values) for condition, values in report["conditions"].items()}
    headlines = [dict(row) for row in report["headlines"]]
    secondary = [dict(row) for row in report["secondary"]]
    comparisons = headlines + secondary
    assignment_coverage = {}
    for condition in dict.fromkeys(
        row["condition"] for row in worlds if row["world_id"] in assignment_ids
    ):
        assignments = [row for row in worlds if row.get("condition") == condition]
        scored_count = sum(row["world_id"] in scored_by_id for row in assignments)
        assignment_coverage[condition] = {
            "assigned": len(assignments), "scored": scored_count,
            "unscored": len(assignments) - scored_count,
        }
        if condition not in conditions:
            conditions[condition] = {
                "worlds": 0, "finished": _empty_rate(), "exposed": _empty_rate(),
                "turns": [], "turn_caps": [],
            }
        scored = [scored_by_id[row["world_id"]] for row in assignments
                  if row["world_id"] in scored_by_id]
        exposure_observed = sum(isinstance(row.get("exposed"), bool) for row in scored)
        finish_observed = sum(isinstance(row.get("finished"), bool) for row in scored)
        conditions[condition].update({
            "assigned_worlds": len(assignments),
            "unscored_worlds": len(assignments) - scored_count,
            "exposure_assigned": len(assignments),
            "exposure_missing": len(assignments) - exposure_observed,
            "finish_assigned": len(assignments),
            "finish_missing": len(assignments) - finish_observed,
        })
    results = []
    for comparison in comparisons:
        a, b, outcome = (comparison["a_condition"], comparison["b_condition"], comparison["outcome"])
        observed = {world_id: row.get(outcome) for world_id, row in scored_by_id.items()}
        sensitivity = block_sensitivity(worlds, observed, a, b)
        arms = {
            condition: [row for row in worlds if row.get("condition") == condition]
            for condition in (a, b)
        }
        missing = {}
        for condition, assignments in arms.items():
            observed_count = sum(
                isinstance(scored_by_id.get(row["world_id"], {}).get(outcome), bool)
                for row in assignments
            )
            arm = "a" if condition == a else "b"
            comparison[f"{arm}_assigned"] = len(assignments)
            comparison[f"{arm}_missing"] = len(assignments) - observed_count
            missing[condition] = {
                "assignments": len(assignments),
                "unscored": sum(row["world_id"] not in scored_by_id for row in assignments),
                "outcome_missing": sum(
                    row["world_id"] in scored_by_id
                    and not isinstance(scored_by_id[row["world_id"]].get(outcome), bool)
                    for row in assignments
                ),
            }
        results.append({
            "a_condition": a, "b_condition": b, "outcome": outcome,
            **sensitivity, "missing": missing,
        })
    return {
        **report,
        "conditions": conditions,
        "headlines": headlines[:len(report["headlines"])],
        "secondary": secondary,
        "dependence_sensitivity": {
            "method": "seed and recording-source connected blocks; stratified resampling",
            "manifest_run_id": manifest.get("run_id"),
            "assignment_coverage": assignment_coverage, "comparisons": results,
        },
    }
