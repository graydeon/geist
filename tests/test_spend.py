import pytest
from poltergeist.spend import SpendCapReached, SpendLog

def test_spend_log_totals_and_stops_at_the_cap(tmp_path):
    log = SpendLog(tmp_path / "usage.jsonl", cap_usd=0.05)
    log.check()
    log.add("m", 0.02); log.add("m", 0.02)
    assert abs(log.total_this_month() - 0.04) < 1e-9
    log.check()
    log.add("m", 0.02)
    with pytest.raises(SpendCapReached):
        log.check()
    assert abs(SpendLog(tmp_path / "usage.jsonl", cap_usd=0.05).total_this_month() - 0.06) < 1e-9   # survives restart

def test_spend_log_ignores_other_months(tmp_path):
    path = tmp_path / "usage.jsonl"
    path.write_text('{"ts": "2020-01-15T00:00:00", "model": "m", "cost": 99.0}\n')
    SpendLog(path, cap_usd=1.0).check()

def test_spend_log_totals_one_model(tmp_path):
    log = SpendLog(tmp_path / "usage.jsonl", cap_usd=1.0)
    log.add("a", 0.01); log.add("b", 0.02); log.add("a", 0.03)
    assert abs(log.total_this_month("a") - 0.04) < 1e-9
