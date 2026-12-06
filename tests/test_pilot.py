from poltergeist.pilot import turn_limit


def test_turn_limit_rule():
    assert turn_limit([12] * 10) == 20            # max(18, 20)
    assert turn_limit([20] * 10) == 30            # max(30, 28)
    assert turn_limit(list(range(1, 11))) == 17   # p90 = 9: max(14, 17)
