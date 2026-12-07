from math import hypot, isclose

from poltergeist.planning import Z, binomial, passes, rejection_bounds, rejection_probability, wilson


def test_exposure_power_dilutes_assignment_effect_and_finds_even_arm_sizes():
    from poltergeist.planning import exposure_power

    for effect, expected_power, expected_n in (
        (.10, .3750, 266), (.15, .6584, 136), (.20, .8580, 90), (.30, .9882, 48),
    ):
        delta, power, n = exposure_power(.05, 40 / 60, effect)
        assert isclose(delta, effect * 2 / 3)
        assert round(power, 4) == expected_power
        assert n == expected_n
        assert rejection_probability(n - 2, .05, .05 + delta) < .8
        assert rejection_probability(n, .05, .05 + delta) >= .8
    zero_delta, _, size = exposure_power(.05, 0, .15, max_n=20)
    assert zero_delta == 0 and size is None


def test_compute_budget_marks_match_high_cost_scenarios():
    from poltergeist.planning import INSTRUMENT_RESERVE, SOLO_GPU, budget_marks, core_gpu_cost

    assert budget_marks() == [(30, 234), (300, 2500), (3000, 25164)]
    for dollars, n in budget_marks():
        assert INSTRUMENT_RESERVE + core_gpu_cost(n, SOLO_GPU[1]) <= dollars
        assert INSTRUMENT_RESERVE + core_gpu_cost(n + 2, SOLO_GPU[1]) > dollars


def test_large_arm_detectable_increase_brackets_target_power():
    from poltergeist.planning import detectable

    n, baseline = 25164, .30
    increase = detectable(n, baseline)
    assert .01 < increase < .013
    assert rejection_probability(n, baseline, baseline + increase + 1e-6) >= .8
    assert rejection_probability(n, baseline, baseline + increase - 1e-6) < .8


def test_planning_arithmetic():
    assert passes(10, 1, 0) == 0
    assert isclose(passes(10, 1, 0.1), 1 - 0.9**10)
    assert isclose(passes(2, 1, 0.5), 0.75)
    assert wilson(0, 100)[1] == Z**2 / (100 + Z**2)
    assert rejection_probability(100, 0, 0) == 0
    assert rejection_probability(1, 0, 1) == 0
    assert rejection_probability(10, 0, 1) == 1
    # At n=10, four but not three successes versus zero exclude zero.
    assert rejection_bounds(10)[0] == 4
    assert isclose(rejection_probability(10, 0.0, 0.5), 848 / 1024)
    # Verify the inferred monotone cutoffs against direct enumeration.
    n, p0, p1 = 25, 0.1, 0.25
    reference = 0.0
    for x in range(n + 1):
        for y in range(n + 1):
            lo, hi = sorted((x, y))
            if (hi - lo) / n > hypot(hi / n - wilson(hi, n)[0],
                                      wilson(lo, n)[1] - lo / n):
                reference += binomial(n, x, p0) * binomial(n, y, p1)
    assert isclose(rejection_probability(n, p0, p1), reference)


def test_design_planning_values():
    assert round(passes(60, 42, .81), 5) == .98684
    assert round(passes(60, 42, .60), 5) == .07188
    assert round(rejection_probability(100, .05, .20), 5) == .91681
    assert round(rejection_probability(100, .10, .25), 5) == .81109
    assert round(rejection_probability(100, .30, .50), 5) == .83201
    assert round(rejection_probability(100, .05, .10), 5) == .23812


def test_passes_matches_exact_rational_binomial_recomputation():
    from fractions import Fraction
    from math import comb

    cases = [
        (30, 18, 60, 100),
        (60, 42, 81, 100),
        (60, 42, 60, 100),
        (30, 15, 50, 100),
        (10, 1, 70, 100),
        (100, 60, 81, 100),
        (100, 50, 50, 100),
    ]
    for n, k_min, num, den in cases:
        p = Fraction(num, den)
        exact = sum(comb(n, k) * (p ** k) * ((1 - p) ** (n - k)) for k in range(k_min, n + 1))
        assert isclose(passes(n, k_min, num / den), float(exact), abs_tol=1e-14), (n, k_min, num, den)
