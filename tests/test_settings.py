from focus_exe.core.settings import Settings, validate_value


def test_defaults():
    s = Settings()
    assert (s.focus_minutes, s.short_break_minutes, s.long_break_minutes, s.sessions_before_long_break) == (25, 5, 15, 4)
    d = s.durations()
    assert (d.focus, d.short_break, d.long_break) == (1500, 300, 900)
    assert s.theme == "dark"


def test_values_are_clamped_and_sanitised():
    s = Settings.from_dict({
        "focus_minutes": 999, "short_break_minutes": -4, "sessions_before_long_break": "abc",
        "accent_color": "red", "theme": "neon", "sound_name": "airhorn", "sound_enabled": "yes",
        "unknown_key": 1, "daily_goal_minutes": 30.7,
    })
    assert s.focus_minutes == 180
    assert s.short_break_minutes == 1
    assert s.sessions_before_long_break == 4
    assert s.accent_color == "#8b5cf6"
    assert s.theme == "dark"
    assert s.sound_name == "chime"
    assert s.sound_enabled is True
    assert s.daily_goal_minutes == 30


def test_copy_with_validates():
    s = Settings().copy_with(focus_minutes=0, accent_color="#ABCDEF")
    assert s.focus_minutes == 1
    assert s.accent_color == "#abcdef"


def test_copy_with_unknown_key():
    import pytest

    with pytest.raises(KeyError):
        Settings().copy_with(nope=1)


def test_bool_parsing():
    assert validate_value("auto_start_breaks", "false") is False
    assert validate_value("auto_start_breaks", 1) is True
    assert validate_value("auto_start_breaks", None) is False
