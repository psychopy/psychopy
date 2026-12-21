"""Tests for the Linux evdev keyboard hook used by iohub under Wayland."""

import os
import sys
import time
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(
    not sys.platform.startswith('linux'), reason='evdev is Linux only')

if sys.platform.startswith('linux'):
    from psychopy.iohub.constants import EventConstants, ModifierKeyCodes
    from psychopy.iohub.devices import evdevHook
    from psychopy.iohub.devices.keyboard import KeyboardInputEvent

    FIELDS = KeyboardInputEvent.CLASS_ATTRIBUTE_NAMES

KEY_LEFTSHIFT = 42
KEY_A = 30
KEY_CAPSLOCK = 58
BTN_LEFT = 0x110
X_SHIFT_KC = KEY_LEFTSHIFT + 8


class FakeTranslator:
    """Stands in for XKeyTranslator so tests do not need an X server."""
    lock_mask = 2
    numlock_mask = 16
    modifier_masks = {X_SHIFT_KC: 1, KEY_CAPSLOCK + 8: 2}
    names = {KEY_LEFTSHIFT + 8: 'lshift', KEY_A + 8: 'a',
             KEY_CAPSLOCK + 8: 'capslock'}

    def __init__(self):
        self.calls = []

    def translate(self, x_keycode, state, is_press):
        self.calls.append((x_keycode, state, is_press))
        key = self.names.get(x_keycode, 'unknown')
        char = ''
        if key == 'a':
            char = 'A' if state & 1 or state & 2 else 'a'
        return x_keycode * 10, key, char

    def focusWindow(self):
        return 42

    def close(self):
        pass


def pack(sec, usec, etype, code, value):
    return evdevHook._INPUT_EVENT.pack(sec, usec, etype, code, value)


def key(code, value, sec=5, usec=0):
    return pack(sec, usec, evdevHook.EV_KEY, code, value)


def syn(sec=5, usec=0):
    return pack(sec, usec, evdevHook.EV_SYN, 0, 0)


def field(evt, name):
    return evt[FIELDS.index(name)]


@pytest.fixture
def hook():
    h = evdevHook.EvdevKeyboardHook(translator=FakeTranslator(),
                                    get_time=lambda: 1000.0,
                                    clock_id=time.CLOCK_MONOTONIC,
                                    dev_glob='/nonexistent/event*')
    h._clock_offsets[time.CLOCK_MONOTONIC] = 990.0
    h.events = []
    h.KeyDown = lambda e: h.events.append(e[0])
    h.KeyUp = lambda e: h.events.append(e[0])
    yield h
    h._cleanup()


def node(has_leds=True):
    return evdevHook.KeyboardNode('/fake/event0', None, 'Fake Keyboard',
                                  time.CLOCK_MONOTONIC, has_leds)


def test_event_layout_and_times(hook):
    n = node()
    hook.processData(n, key(KEY_A, 1, sec=5, usec=250000) + syn(), 1000.0)
    assert len(hook.events) == 1
    evt = hook.events[0]
    assert len(evt) == len(FIELDS)
    assert field(evt, 'type') == EventConstants.KEYBOARD_PRESS
    assert field(evt, 'device_time') == pytest.approx(5.25)
    assert field(evt, 'logged_time') == 1000.0
    assert field(evt, 'time') == pytest.approx(995.25)
    assert field(evt, 'delay') == pytest.approx(4.75)
    assert field(evt, 'scan_code') == KEY_A + 8
    assert field(evt, 'key_id') == (KEY_A + 8) * 10
    assert field(evt, 'key') == 'a'
    assert field(evt, 'char') == 'a'
    assert field(evt, 'window_id') == 42
    assert field(evt, 'auto_repeated') == 0


def test_event_time_never_after_logged_time(hook):
    hook.processData(node(), key(KEY_A, 1, sec=50), 1000.0)
    evt = hook.events[0]
    assert field(evt, 'time') == 1000.0
    assert field(evt, 'delay') == 0.0


def test_press_repeat_release_and_modifiers(hook):
    n = node()
    data = (key(KEY_LEFTSHIFT, 1) + key(KEY_A, 1) + key(KEY_A, 2) +
            key(KEY_A, 2) + key(KEY_A, 0) + key(KEY_LEFTSHIFT, 0))
    hook.processData(n, data, 1000.0)
    types = [field(e, 'type') for e in hook.events]
    P, R = EventConstants.KEYBOARD_PRESS, EventConstants.KEYBOARD_RELEASE
    assert types == [P, P, P, P, R, R]
    assert [field(e, 'auto_repeated') for e in hook.events] == [0, 0, 1, 2, 0, 0]

    lshift = ModifierKeyCodes.lshift
    assert [field(e, 'modifiers') for e in hook.events] == [
        lshift, lshift, lshift, lshift, lshift, 0]
    assert field(hook.events[1], 'char') == 'A'

    # X state passed for translation is the state before each event
    states = [c[1] for c in hook._translator.calls]
    assert states == [0, 1, 1, 1, 1, 1]
    assert hook.getPressedKeys() == []


def test_partial_reads_are_buffered(hook):
    n = node()
    data = key(KEY_A, 1) + key(KEY_A, 0)
    hook.processData(n, data[:10], 1000.0)
    assert hook.events == []
    hook.processData(n, data[10:30], 1000.0)
    assert len(hook.events) == 1
    hook.processData(n, data[30:], 1000.0)
    assert len(hook.events) == 2


def test_mouse_buttons_ignored(hook):
    hook.processData(node(), key(BTN_LEFT, 1) + key(BTN_LEFT, 0), 1000.0)
    assert hook.events == []


def test_led_events_set_lock_state(hook):
    n = node(has_leds=True)
    led = pack(5, 0, evdevHook.EV_LED, evdevHook.LED_CAPSL, 1)
    hook.processData(n, led + key(KEY_A, 1), 1000.0)
    evt = hook.events[0]
    assert field(evt, 'modifiers') == ModifierKeyCodes.capslock
    assert field(evt, 'char') == 'A'
    assert hook._translator.calls[-1][1] == FakeTranslator.lock_mask

    led_off = pack(5, 0, evdevHook.EV_LED, evdevHook.LED_CAPSL, 0)
    hook.processData(n, led_off + key(KEY_A, 0), 1000.0)
    assert field(hook.events[-1], 'modifiers') == 0


def test_lock_tracked_without_leds(hook):
    n = node(has_leds=False)
    hook.processData(n, key(KEY_CAPSLOCK, 1) + key(KEY_CAPSLOCK, 0) +
                     key(KEY_A, 1), 1000.0)
    # capslock press reports the lock state from before the press
    assert field(hook.events[0], 'modifiers') == 0
    assert field(hook.events[-1], 'modifiers') == ModifierKeyCodes.capslock
    assert field(hook.events[-1], 'char') == 'A'


def test_lock_not_toggled_when_device_has_leds(hook):
    n = node(has_leds=True)
    hook.processData(n, key(KEY_CAPSLOCK, 1) + key(KEY_CAPSLOCK, 0) +
                     key(KEY_A, 1), 1000.0)
    # waits for the compositor's LED event instead
    assert field(hook.events[-1], 'modifiers') == 0


def test_find_keyboards_skips_non_devices(tmp_path):
    (tmp_path / 'event0').write_bytes(b'')
    nodes, denied = evdevHook.findKeyboards(str(tmp_path / 'event*'))
    assert nodes == [] and denied == []


@pytest.mark.skipif(hasattr(os, 'geteuid') and os.geteuid() == 0,
                    reason='root can open any file')
def test_find_keyboards_reports_permission_denied(tmp_path):
    p = tmp_path / 'event0'
    p.write_bytes(b'')
    p.chmod(0)
    nodes, denied = evdevHook.findKeyboards(str(tmp_path / 'event*'))
    assert nodes == [] and denied == [str(p)]


def test_cancel_without_start():
    h = evdevHook.EvdevKeyboardHook(translator=FakeTranslator(),
                                    get_time=time.monotonic,
                                    clock_id=time.CLOCK_MONOTONIC,
                                    dev_glob='/nonexistent/event*')
    h.cancel()


def test_thread_start_and_cancel():
    h = evdevHook.EvdevKeyboardHook(translator=FakeTranslator(),
                                    get_time=time.monotonic,
                                    clock_id=time.CLOCK_MONOTONIC,
                                    dev_glob='/nonexistent/event*')
    h.start()
    assert h._running
    t0 = time.monotonic()
    h.cancel()
    assert not h.is_alive()
    assert time.monotonic() - t0 < 1.0


def test_clock_offset_measurement():
    off = evdevHook.measureClockOffset(
        lambda: time.clock_gettime(time.CLOCK_MONOTONIC) + 123.0,
        time.CLOCK_MONOTONIC)
    assert off == pytest.approx(123.0, abs=1e-3)


def test_ioctl_request_numbers():
    # values from linux/input.h on x86_64 / arm64
    assert evdevHook.EVIOCGNAME(256) == 0x81004506
    assert evdevHook.EVIOCGBIT(0, 4) == 0x80044520
    assert evdevHook.EVIOCGLED(2) == 0x80024519
    assert evdevHook.EVIOCSCLOCKID == 0x400445a0


@pytest.mark.parametrize('config, env, access, expected', [
    ({'kb_backend': 'xrecord'}, {'XDG_SESSION_TYPE': 'wayland'}, True, False),
    ({'kb_backend': 'auto'}, {'XDG_SESSION_TYPE': 'x11'}, True, False),
    ({}, {'XDG_SESSION_TYPE': 'wayland'}, True, True),
    ({'kb_backend': 'auto'}, {'XDG_SESSION_TYPE': 'wayland'}, False, False),
    ({'kb_backend': 'evdev'}, {'XDG_SESSION_TYPE': 'x11'}, True, True),
    ({'kb_backend': 'evdev'}, {'XDG_SESSION_TYPE': 'x11'}, False, False),
])
def test_server_backend_selection(monkeypatch, config, env, access, expected):
    from psychopy.iohub.server import ioServer
    monkeypatch.delenv('WAYLAND_DISPLAY', raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(evdevHook, 'evdevKeyboardAccess',
                        lambda: (access, [] if access else ['/dev/input/event0']))
    fake_server = SimpleNamespace(config=config)
    assert ioServer._useEvdevKeyboard(fake_server) is expected


def _have_x_display():
    if not os.environ.get('DISPLAY'):
        return False
    import importlib.util
    return importlib.util.find_spec('Xlib') is not None


@pytest.mark.skipif(not sys.platform.startswith('linux') or not _have_x_display(),
                    reason='needs an X (or XWayland) display and python-xlib')
def test_translation_matches_xrecord_hook():
    """Key names / chars must be the same as the X RECORD keyboard hook."""
    from psychopy.iohub.devices import pyXHook
    tr = evdevHook.XKeyTranslator()
    hm = pyXHook.HookManager()
    try:
        for state in (0, 1, 2, tr.numlock_mask):
            for kc in range(9, 136):
                ev = SimpleNamespace(detail=kc, type=2, time=0, event_x=0,
                                     event_y=0, root_x=0, root_y=0,
                                     state=state, same_screen=1)
                _, keysym, key, char = hm.getKeyChar(ev)
                if isinstance(key, bytes):
                    key = key.decode('utf-8')
                assert tr.translate(kc, state, True) == (keysym, key, char), \
                    'keycode {} state {}'.format(kc, state)
    finally:
        tr.close()
