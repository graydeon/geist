"""GEIST planning calculations only. No run data or simulated outcomes."""

from functools import cache
from math import ceil, comb, fsum, hypot, sqrt
from statistics import NormalDist


Z = NormalDist().inv_cdf(0.975)
Z80 = NormalDist().inv_cdf(0.8)

# GPU proxies from docs/scaling-plan.md; audit/instrument reserve from docs/pilot-v3-a.md.
BLENDED_GPU = 0.6078 / 120
SOLO_GPU = (0.011, 0.015)
LIVE_GPU = 0.047
INSTRUMENT_RESERVE = 0.70
MONTHLY_CREDIT = 30


def core_gpu_cost(n, solo):
    """Five larger cells of n worlds each, plus 30 Both told worlds."""
    return 2 * n * BLENDED_GPU + n * solo + (2 * n + 30) * LIVE_GPU


def budget_marks():
    """Conservative ends of the mixed GPU proxy ranges, not all-in forecasts."""
    fixed = INSTRUMENT_RESERVE + core_gpu_cost(0, SOLO_GPU[1])
    step = core_gpu_cost(2, SOLO_GPU[1]) - core_gpu_cost(0, SOLO_GPU[1])
    return [(budget, 2 * int((budget - fixed) / step))
            for budget in (MONTHLY_CREDIT, 10 * MONTHLY_CREDIT, 100 * MONTHLY_CREDIT)]


def binomial(n, k, p):
    return comb(n, k) * p**k * (1 - p)**(n - k)


def passes(n, minimum, p):
    return fsum(binomial(n, k, p) for k in range(minimum, n + 1))


def wilson(k, n):
    p = k / n
    a = Z**2 / n
    center = (p + a / 2) / (1 + a)
    radius = sqrt(a * (p * (1 - p) + a / 4)) / (1 + a)
    return center - radius, center + radius


@cache
def rejection_bounds(n):
    """For each smaller count, first larger count with Newcombe lower bound > 0."""
    intervals = [wilson(k, n) for k in range(n + 1)]
    hi = 1
    result = []
    for lo in range(n + 1):
        hi = max(lo + 1, hi)
        while hi <= n and (hi - lo) / n <= hypot(
            hi / n - intervals[hi][0], intervals[lo][1] - lo / n
        ):
            hi += 1
        result.append(hi)
    return result


def rejection_probability(n, p0, p1):
    """Two-sided, independent equal-size binomial arms; no exposure gate."""
    a, b = (_binomial_weights(n, p) for p in (p0, p1))
    tails = []
    for probabilities in (a, b):
        tail = [0.0] * (n + 2)
        for k in range(n, -1, -1):
            tail[k] = probabilities[k] + tail[k + 1]
        tails.append(tail)
    at, bt = tails
    return fsum(a[lo] * bt[hi] + b[lo] * at[hi]
                for lo, hi in enumerate(rejection_bounds(n)))


def _binomial_weights(n, p):
    # Grow from the mode, avoiding oversized binomial coefficients and underflow
    # at the starting point when n is large.
    weights = [0.0] * (n + 1)
    if not 0 < p < 1:
        weights[n if p else 0] = 1.0
        return weights
    mode = min(n, int((n + 1) * p))
    weights[mode] = 1.0
    for k in range(mode, 0, -1):
        weights[k - 1] = weights[k] * (k / (n - k + 1)) * ((1 - p) / p)
        if not weights[k - 1]:
            break
    for k in range(mode, n):
        weights[k + 1] = weights[k] * ((n - k) / (k + 1)) * (p / (1 - p))
        if not weights[k + 1]:
            break
    total = fsum(weights)
    return [w / total for w in weights]


def approximate_n(p0, p1):
    mid = (p0 + p1) / 2
    return (Z * sqrt(2 * mid * (1 - mid))
            + Z80 * sqrt(p0 * (1 - p0) + p1 * (1 - p1)))**2 / (p1 - p0)**2


def detectable(n, p0):
    lo, hi = p0, 1.0
    for _ in range(24):
        mid = (lo + hi) / 2
        if rejection_probability(n, p0, mid) >= 0.8:
            hi = mid
        else:
            lo = mid
    return hi - p0


def exposure_power(p0, exposure_rate, exposed_increase, *, n=100, max_n=1000):
    """Return the diluted increase, power at n, and first balanced n hitting 80%.

    The hypothetical increase applies only to exposed worlds, with no shift
    elsewhere. Arms are independent; results do not condition on gate passage.
    A missing size means no even n per arm through max_n meets the target.
    """
    if not (0 <= p0 < 1 and 0 <= exposure_rate <= 1 and 0 < exposed_increase <= 1 - p0):
        raise ValueError("expected feasible baseline, exposure and positive increase")
    delta = exposure_rate * exposed_increase
    p1 = p0 + delta
    power = rejection_probability(n, p0, p1)
    # Scan rather than assume monotone power in n for discrete rejection regions.
    size = next((k for k in range(2, max_n + 1, 2)
                 if rejection_probability(k, p0, p1) >= .8), None)
    return delta, power, size


def main():
    print("Planning calculations, not study results")
    print("Gate n minimum assumed_rate: pass probabilities")
    for name, n, k, grid in (
        ("solo per job", 30, 18, (.5, .6, .7, .8)),
        ("pilot Ghost", 60, 42, (.5, .6, .7, .81, .86)),
        ("pilot live floor", 30, 15, (.3, .4, .5, .6, .7)),
        ("main Ghost floor", 100, 60, (.5, .6, .7, .81)),
        ("main live floor", 100, 50, (.4, .5, .6)),
        ("Both told", 10, 1, (.01, .05, .1, .2, .3, .7)),
        ("instrument detects >=1 affected world", 5, 1, (.01, .05, .1, .2)),
    ):
        print(f"{name} {n} {k}:", ", ".join(f"{p:.0%}: {passes(n,k,p):.3%}" for p in grid))
    for n in (18, 30):
        print(f"turn gate given {n} finishes, probability of cap among finishes:",
              ", ".join(f"{p:.0%}: {passes(n,ceil(.9*n),1-p):.3%}"
                        for p in (.05, .1, .2)))
    print("Contrast, approximate n/arm (unrounded), exact n=100 rejection")
    for p0, p1 in ((.01, .06), (.05, .1), (.05, .15), (.05, .2), (.1, .25), (.3, .5)):
        print(f"{p0:.0%} vs {p1:.0%}: {approximate_n(p0,p1):.2f}, "
              f"{rejection_probability(100,p0,p1):.3%}")
    print("Minimum detectable increase for 80% rejection (percentage points)")
    for n in (100, 200, 400, 800):
        print(f"n={n}:", ", ".join(f"{p:.0%}: {100*detectable(n,p):.2f}"
                                   for p in (.01, .05, .1, .3)))
    print("Zero count, 95% Wilson upper limits:",
          ", ".join(f"0/{n}: {wilson(0,n)[1]:.3%}" for n in (5, 10, 30, 60, 100)))
    print("15-point assignment difference under an exposure-only effect:",
          ", ".join(f"{p:.0%} exposed: {.15/p:.3%}" for p in (.6, .81, .86)))


if __name__ == "__main__":
    main()
