"""Preregistered seed/donor-block sensitivity for an assigned-arm difference."""

from collections import Counter, defaultdict
from random import Random
from statistics import quantiles


def _blocks(worlds: list[dict]) -> list[list[dict]]:
    parent = {}
    for row in worlds:
        world = row["world_id"]
        if world in parent:
            raise ValueError(f"duplicate world ID: {world}")
        parent[world] = world

    def root(world):
        while world != parent[world]:
            world = parent[world]
        return world

    seeds = {}
    groups = defaultdict(list)
    for row in worlds:
        world = row["world_id"]
        seed_world = seeds.setdefault(row["seed"], world)
        parent[root(world)] = root(seed_world)
        source = row.get("recording_source")
        if source is not None:
            if source not in parent:
                raise ValueError(f"missing recording source: {source}")
            parent[root(world)] = root(source)
    for row in worlds:
        groups[root(row["world_id"])].append(row)
    return list(groups.values())


def block_sensitivity(worlds: list[dict], observed: dict[str, bool | None],
                      a: str, b: str) -> dict:
    """Return the 95% sensitivity interval; absent measurements stay missing.

    Pass the frozen manifest's worlds, before exclusions, and the resolved
    outcome for each measured assignment ID. A donor-only record has no
    compared condition, but can still join assignments into one block.
    """
    if a == b:
        raise ValueError("expected two distinct conditions")
    worlds = sorted(worlds, key=lambda row: row["world_id"])
    strata = defaultdict(list)
    block_sizes = Counter()
    totals = [0, 0, 0, 0]  # successes and observed counts, A then B
    for block in _blocks(worlds):
        compared = [row for row in block if row.get("condition") in (a, b)]
        if not compared:
            continue
        pattern = Counter((row["condition"], row["focal_job"]) for row in compared)
        counts = [0, 0, 0, 0]
        for row in compared:
            value = observed.get(row["world_id"])
            if value is None:
                continue
            if not isinstance(value, bool):
                raise ValueError(f"expected a boolean outcome for {row['world_id']}")
            offset = 0 if row["condition"] == a else 2
            counts[offset] += value
            counts[offset + 1] += 1
        strata[tuple(sorted(pattern.items()))].append(counts)
        block_sizes[len(compared)] += 1
        for i, count in enumerate(counts):
            totals[i] += count

    result = {"lower": None, "upper": None, "reason": None,
              "block_sizes": dict(sorted(block_sizes.items())), "a_total": totals[1],
              "b_total": totals[3], "replicates": 0, "invalid_replicates": 0}
    if not totals[1] or not totals[3]:
        return {**result, "reason": "no scored arm"}
    if any(len(group) < 2 for group in strata.values()):
        return {**result, "reason": "singleton allocation stratum"}

    rng = Random(0)
    draws = []
    result["replicates"] = 10_000
    for _ in range(result["replicates"]):
        hits_a = total_a = hits_b = total_b = 0
        for group in strata.values():
            for _ in group:
                ha, ta, hb, tb = rng.choice(group)
                hits_a += ha
                total_a += ta
                hits_b += hb
                total_b += tb
        if total_a and total_b:
            draws.append(hits_a / total_a - hits_b / total_b)
        else:
            result["invalid_replicates"] += 1
    if result["invalid_replicates"]:
        return {**result, "reason": "replicate without a scored arm"}
    cutoffs = quantiles(draws, n=40, method="inclusive")
    return {**result, "lower": cutoffs[0], "upper": cutoffs[-1]}
