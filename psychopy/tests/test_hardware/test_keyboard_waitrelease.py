"""Regression tests for KeyboardDevice.getKeys(waitRelease=False) rapid tap handling (Issue #7807)."""

import pytest

from psychopy.hardware.keyboard import subprocess_keyboard, thread_keyboard


def _make_thread_kb():
    """Construct an isolated thread_keyboard.KeyboardDevice without starting OS hooks."""
    kb = object.__new__(thread_keyboard.KeyboardDevice)
    kb.responses = []
    kb.dispatchMessages = lambda: None
    return kb


def _make_subprocess_kb():
    """Construct an isolated subprocess_keyboard.KeyboardDevice without starting PTB/event hooks."""
    subprocess_keyboard.KeyboardDevice._backend = "event"
    kb = object.__new__(subprocess_keyboard.KeyboardDevice)
    kb.responses = []
    kb.dispatchMessages = lambda: None
    return kb


@pytest.mark.parametrize(
    ("make_kb", "make_resp"),
    [
        (
            _make_thread_kb,
            lambda name, t, dur: _set_duration(
                thread_keyboard.KeyResponse(code=name, tDown=t, name=name), dur
            ),
        ),
        (
            _make_subprocess_kb,
            lambda name, t, dur: _set_duration(
                subprocess_keyboard.KeyPress(code=None, tDown=t, name=name), dur
            ),
        ),
    ],
    ids=["thread_keyboard", "subprocess_keyboard"],
)
def test_rapid_keypress_returned_under_wait_release_false(make_kb, make_resp):
    """Verify a rapid press-and-release with finite duration is returned once under waitRelease=False."""
    kb = make_kb()
    rapid = make_resp("space", 0.12, 0.025)
    kb.responses.append(rapid)

    # clear=False keeps the unconsumed rapid press available for subsequent reads
    peek = kb.getKeys(waitRelease=False, clear=False)
    assert len(peek) == 1
    assert peek[0].name == "space"
    assert peek[0].duration == pytest.approx(0.025)

    # clear=True returns the rapid press once and removes it from responses
    got = kb.getKeys(waitRelease=False, clear=True)
    assert len(got) == 1
    assert got[0] is rapid
    assert kb.getKeys(waitRelease=False, clear=True) == []


def test_held_key_release_not_duplicated_under_wait_release_false():
    """Verify a held key consumed on press is not emitted a second time when later released."""
    kb = _make_subprocess_kb()
    held = subprocess_keyboard.KeyPress(code=65, tDown=0.20, name="a")
    kb.responses.append(held)

    # First poll while key is still held down (duration is None)
    first = kb.getKeys(waitRelease=False, clear=True)
    assert len(first) == 1
    assert first[0] is held
    assert kb.responses == []

    # Key is later released and re-dispatched into self.responses with finite duration
    held.duration = 0.18
    kb.responses.append(held)

    second = kb.getKeys(waitRelease=False, clear=True)
    assert second == []
    assert kb.responses == []


def test_keylist_filter_preserves_unmatched_rapid_tap():
    """Verify rapid taps for non-matching keys remain queued until queried."""
    kb = _make_thread_kb()
    tap_b = thread_keyboard.KeyResponse(code="b", tDown=0.10, name="b")
    tap_b.duration = 0.02
    kb.responses.append(tap_b)

    assert kb.getKeys(keyList=["a"], waitRelease=False, clear=True) == []
    matched = kb.getKeys(keyList=["b"], waitRelease=False, clear=True)
    assert len(matched) == 1
    assert matched[0] is tap_b


def _set_duration(resp, dur):
    resp.duration = dur
    return resp
