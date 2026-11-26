from poltergeist.conditions import plan_worlds

def test_plan_worlds_is_deterministic_and_named():
    a = plan_worlds("pilot1", "empty", "dates", worlds=3, turn_cap=40, notes_field=False)
    assert [w.world_id for w in a] == ["pilot1-empty-dates-1000", "pilot1-empty-dates-1001", "pilot1-empty-dates-1002"]
    assert a[0].roles.partner == "none" and a[0].focal_job == "dates" and a[0].turn_cap == 40
