"""Regression tests for the ioHub mouse simulated eye tracker."""

import gc

import pytest

from psychopy.iohub.devices.eyetracker.hw.mouse.eyetracker import EyeTracker


def _make_dconfig(move=(), blink=(), sampling_rate=50, saccade_threshold=0.5):
    return {
        "name": "tracker",
        "event_buffer_length": 1024,
        "device_number": 0,
        "manufacturer_name": "MouseGaze",
        "model_name": "MouseGaze",
        "runtime_settings": {
            "sampling_rate": sampling_rate,
        },
        "controls": {
            "move": move,
            "blink": blink,
            "saccade_threshold": saccade_threshold,
        },
    }


@pytest.fixture(autouse=True)
def _reset_eyetracker_class_state():
    """Restore class-level EyeTracker state around each test."""
    prev_instance = EyeTracker._INSTANCE
    prev_move = (
        list(EyeTracker._move_eye_buttons)
        if isinstance(EyeTracker._move_eye_buttons, list)
        else EyeTracker._move_eye_buttons
    )
    prev_blink = (
        list(EyeTracker._blink_eye_buttons)
        if isinstance(EyeTracker._blink_eye_buttons, list)
        else EyeTracker._blink_eye_buttons
    )
    prev_isi = EyeTracker._ISI
    prev_threshold = EyeTracker._saccade_threshold

    EyeTracker._INSTANCE = None
    try:
        yield
    finally:
        gc.collect()
        EyeTracker._INSTANCE = prev_instance
        EyeTracker._move_eye_buttons = prev_move
        EyeTracker._blink_eye_buttons = prev_blink
        EyeTracker._ISI = prev_isi
        EyeTracker._saccade_threshold = prev_threshold


def test_recreating_mouse_eyetracker_does_not_fail_or_leak_buttons():
    """Creating a second EyeTracker instance must rebuild button tuples cleanly."""
    tracker1 = EyeTracker(
        dconfig=_make_dconfig(
            move=["LEFT_BUTTON"],
            blink=["LEFT_BUTTON", "RIGHT_BUTTON"],
        )
    )
    assert tracker1._move_eye_buttons == (True, False, False)
    assert tracker1._blink_eye_buttons == (True, False, True)

    del tracker1
    gc.collect()
    EyeTracker._INSTANCE = None

    # Creating a second instance previously crashed with TypeError because the
    # class attributes had been replaced with immutable tuples.
    tracker2 = EyeTracker(
        dconfig=_make_dconfig(
            move=["RIGHT_BUTTON"],
            blink=["MIDDLE_BUTTON"],
        )
    )
    assert tracker2._move_eye_buttons == (False, False, True)
    assert tracker2._blink_eye_buttons == (False, True, False)
    assert EyeTracker._move_eye_buttons == (False, False, True)
    assert EyeTracker._blink_eye_buttons == (False, True, False)


def test_continuous_or_empty_controls_do_not_inherit_previous_buttons():
    """CONTINUOUS or empty button lists must clear previously configured buttons."""
    tracker1 = EyeTracker(
        dconfig=_make_dconfig(
            move="MIDDLE_BUTTON",
            blink="RIGHT_BUTTON",
        )
    )
    assert tracker1._move_eye_buttons == (False, True, False)
    assert tracker1._blink_eye_buttons == (False, False, True)

    del tracker1
    gc.collect()
    EyeTracker._INSTANCE = None

    tracker2 = EyeTracker(
        dconfig=_make_dconfig(
            move="CONTINUOUS",
            blink=[],
        )
    )
    assert tracker2._move_eye_buttons == (False, False, False)
    assert tracker2._blink_eye_buttons == (False, False, False)


def test_unknown_button_names_are_ignored_safely():
    """Unknown button names must not raise TypeError during initialization."""
    tracker = EyeTracker(
        dconfig=_make_dconfig(
            move=["UNKNOWN_BUTTON", "LEFT_BUTTON"],
            blink=["NOT_A_BUTTON"],
        )
    )
    assert tracker._move_eye_buttons == (True, False, False)
    assert tracker._blink_eye_buttons == (False, False, False)


def test_none_controls_default_to_no_buttons():
    """None move or blink control values must produce empty button masks."""
    tracker = EyeTracker(
        dconfig=_make_dconfig(
            move=None,
            blink=None,
        )
    )
    assert tracker._move_eye_buttons == (False, False, False)
    assert tracker._blink_eye_buttons == (False, False, False)
