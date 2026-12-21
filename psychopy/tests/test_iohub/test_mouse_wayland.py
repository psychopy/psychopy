"""Tests for Wayland mouse interface in `iohub`.

"""

import sys
from types import SimpleNamespace

import pytest

linux2 = None
if sys.platform.startswith('linux'):
    try:
        from psychopy.iohub.constants import EventConstants
        from psychopy.iohub.devices.mouse import linux2
    except Exception:  # e.g. libX11 not installed
        linux2 = None

pytestmark = pytest.mark.skipif(linux2 is None,
                                reason='needs Linux with libX11')


def fake_mouse(windows, last_motion_time=None, last_motion_window=None):
    server = SimpleNamespace(_psychopy_windows=windows)
    m = SimpleNamespace(_iohub_server=server,
                        _lastMotionTime=last_motion_time,
                        _lastMotionWindow=last_motion_window)
    m._desktopToWindowPos = lambda pos: (
        (1, 0, 0) if 0 <= pos[0] < 100 and 0 <= pos[1] < 100 else (None, None, None))
    return m


def problem(m):
    return linux2.Mouse._setPositionProblem(m)


@pytest.fixture
def wayland(monkeypatch):
    monkeypatch.setenv('XDG_SESSION_TYPE', 'wayland')


@pytest.fixture
def cursor_hidden(monkeypatch):
    state = {'hidden': True}
    monkeypatch.setattr(linux2, 'isCursorHidden', lambda dpy: state['hidden'])
    return state


WINS = {1: {'handle': 1, 'registered_time': 10.0}}


def test_x11_session_always_ok(monkeypatch, cursor_hidden):
    """Test that the mouse problem check always returns None for X11 sessions."""
    monkeypatch.setenv('XDG_SESSION_TYPE', 'x11')
    monkeypatch.delenv('WAYLAND_DISPLAY', raising=False)
    cursor_hidden['hidden'] = False
    assert problem(fake_mouse({})) is None


def test_visible_cursor(wayland, cursor_hidden):
    cursor_hidden['hidden'] = False
    reason = problem(fake_mouse(WINS, 20.0, 1))
    assert 'visible' in reason


def test_no_motion_since_window_opened(wayland, cursor_hidden):
    """Test that no motion is detected since the window was opened."""
    assert "hasn't moved" in problem(fake_mouse(WINS))
    # motion before the window was registered does not count
    assert "hasn't moved" in problem(fake_mouse(WINS, 5.0, 1))
    # motion over a window that has since closed does not count
    assert "hasn't moved" in problem(fake_mouse({}, 20.0, 1))


def test_hidden_and_moved_ok(wayland, cursor_hidden):
    """Test that motion is detected when the cursor is hidden and has moved."""
    assert problem(fake_mouse(WINS, 20.0, 1)) is None


def test_unknown_cursor_visibility(wayland, cursor_hidden):
    """Test that an unknown cursor visibility state triggers a libXfixes warning."""
    cursor_hidden['hidden'] = None
    assert 'libXfixes' in problem(fake_mouse(WINS, 20.0, 1))


def motion_event(x, y, etype=None):
    """Create a fake motion event with the given coordinates and event type."""
    evt = [0] * 23
    evt[4] = EventConstants.MOUSE_MOVE if etype is None else etype
    evt[15], evt[16] = x, y
    return evt


def test_note_motion_tracks_window(monkeypatch):
    """Test that motion events are correctly tracked with respect to window focus."""
    monkeypatch.setattr(linux2, 'currentSec', lambda: 42.0)
    m = fake_mouse(WINS)
    linux2.Mouse._noteMotion(m, motion_event(500, 500))
    assert m._lastMotionWindow is None
    linux2.Mouse._noteMotion(m, motion_event(50, 50,
                                             EventConstants.MOUSE_BUTTON_PRESS))
    assert m._lastMotionWindow is None
    linux2.Mouse._noteMotion(m, motion_event(50, 50))
    assert (m._lastMotionWindow, m._lastMotionTime) == (1, 42.0)
    linux2.Mouse._noteMotion(m, motion_event(50, 50, EventConstants.MOUSE_DRAG))
    assert m._lastMotionWindow == 1
