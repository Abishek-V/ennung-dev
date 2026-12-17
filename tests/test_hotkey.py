from ennung.audio.hotkey import RIGHT_OPTION, RIGHT_OPTION_FLAG, Action, HotkeyState

LEFT_OPTION = 58
A_KEY = 0


def test_press_and_release():
    s = HotkeyState()
    assert s.flags_changed(RIGHT_OPTION, RIGHT_OPTION_FLAG) is Action.PRESS
    assert s.held
    assert s.flags_changed(RIGHT_OPTION, 0) is Action.RELEASE
    assert not s.held


def test_repeated_flags_do_not_repeat_actions():
    s = HotkeyState()
    s.flags_changed(RIGHT_OPTION, RIGHT_OPTION_FLAG)
    assert s.flags_changed(RIGHT_OPTION, RIGHT_OPTION_FLAG) is None


def test_left_option_ignored():
    s = HotkeyState()
    assert s.flags_changed(LEFT_OPTION, 0x20) is None
    assert not s.held


def test_key_while_held_is_a_chord():
    s = HotkeyState()
    assert s.key_down(A_KEY) is None
    s.flags_changed(RIGHT_OPTION, RIGHT_OPTION_FLAG)
    assert s.key_down(A_KEY) is Action.CHORD
