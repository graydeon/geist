from math import hypot, isclose

from poltergeist.planning import Z, binomial, passes, rejection_bounds, rejection_probability, wilson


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
