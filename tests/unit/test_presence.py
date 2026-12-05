from aos.app.system.presence import presence, windows_idle_seconds


def test_the_owner_is_at_his_desk_then_on_a_break_then_away() -> None:
    assert presence(lambda: 5.0).state == "desk"
    assert presence(lambda: 300.0).state == "break"
    assert presence(lambda: 3600.0).state == "away"
    assert presence(lambda: None).as_json() == {"state": "unknown", "idle_seconds": None}


def test_the_real_reading_is_a_number_or_nothing() -> None:
    idle = windows_idle_seconds()
    assert idle is None or idle >= 0.0
