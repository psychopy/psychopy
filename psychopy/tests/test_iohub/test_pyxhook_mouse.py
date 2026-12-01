"""Regression tests for unmapped mouse button handling in pyXHook (Issue #7289)."""

import ctypes as ct
import importlib
import sys
import types
from types import SimpleNamespace

from psychopy.iohub.constants import EventConstants, MouseConstants


def _load_pyxhook_with_stubs(monkeypatch):
    """Import psychopy.iohub.devices.pyXHook with lightweight Xlib stubs on any platform."""
    x_mod = types.ModuleType("Xlib.X")
    x_mod.KeyRelease = 3
    x_mod.KeyPress = 2
    x_mod.ButtonRelease = 5
    x_mod.ButtonPress = 4
    x_mod.MotionNotify = 6

    display_mod = types.ModuleType("Xlib.display")
    display_mod.Display = lambda *a, **kw: SimpleNamespace()

    record_mod = types.ModuleType("Xlib.ext.record")
    record_mod.AllClients = 0

    ext_mod = types.ModuleType("Xlib.ext")
    ext_mod.record = record_mod

    rq_mod = types.ModuleType("Xlib.protocol.rq")
    protocol_mod = types.ModuleType("Xlib.protocol")
    protocol_mod.rq = rq_mod

    xlib_pkg = types.ModuleType("Xlib")
    xlib_pkg.X = x_mod
    xlib_pkg.display = display_mod
    xlib_pkg.ext = ext_mod
    xlib_pkg.protocol = protocol_mod

    dev_xlib = types.ModuleType("psychopy.iohub.devices.xlib")
    dev_xlib.XGetInputFocus = lambda dpy, win_ref, rev_ref: 0

    for mod_name, mod_obj in [
        ("Xlib", xlib_pkg),
        ("Xlib.X", x_mod),
        ("Xlib.display", display_mod),
        ("Xlib.ext", ext_mod),
        ("Xlib.ext.record", record_mod),
        ("Xlib.protocol", protocol_mod),
        ("Xlib.protocol.rq", rq_mod),
        ("psychopy.iohub.devices.xlib", dev_xlib),
    ]:
        monkeypatch.setitem(sys.modules, mod_name, mod_obj)

    import psychopy.iohub.devices as devices_pkg

    monkeypatch.setattr(devices_pkg, "xlib", dev_xlib, raising=False)
    monkeypatch.setitem(sys.modules, "psychopy.iohub.devices.pyXHook", None)
    del sys.modules["psychopy.iohub.devices.pyXHook"]

    pyxhook = importlib.import_module("psychopy.iohub.devices.pyXHook")
    monkeypatch.setattr(pyxhook, "_xlib", dev_xlib)
    return pyxhook


def _make_hook_manager(pyxhook):
    """Create a minimal HookManager instance without opening a real X11 display."""
    hm = object.__new__(pyxhook.HookManager)
    hm._xdisplay = None
    hm._cwin = ct.c_ulong(42)
    hm._revert_to_return = ct.c_int(0)
    hm.ioHubMouseButtonMapping = {
        1: "MOUSE_BUTTON_LEFT",
        2: "MOUSE_BUTTON_MIDDLE",
        3: "MOUSE_BUTTON_RIGHT",
    }
    hm.pressedMouseButtons = 0
    hm.scroll_y = 0
    return hm


def _make_x_event(evt_type, detail, state=0):
    """Build a synthetic X11 pointer button event."""
    return SimpleNamespace(
        type=evt_type,
        detail=detail,
        state=state,
        root_x=100,
        root_y=200,
        time=500,
        iohub_logged_time=0.5,
    )


def test_pyxhook_unmapped_mouse_button_does_not_crash(monkeypatch):
    """Verify extra/unmapped X11 mouse buttons (e.g. detail=8) and scroll-wheel release events
    default currentButtonID to 0 without raising TypeError or corrupting pressedMouseButtons."""
    prev_pyxhook = sys.modules.get("psychopy.iohub.devices.pyXHook")
    try:
        pyxhook = _load_pyxhook_with_stubs(monkeypatch)
        hm = _make_hook_manager(pyxhook)

        # Mapped left button press updates pressedMouseButtons
        press_left = hm.makemousehookevent(_make_x_event(evt_type=4, detail=1))[0]
        assert press_left[4] == EventConstants.MOUSE_BUTTON_PRESS
        assert press_left[12] is True
        assert press_left[13] == MouseConstants.MOUSE_BUTTON_LEFT
        assert hm.pressedMouseButtons == MouseConstants.MOUSE_BUTTON_LEFT

        # Unmapped side button press (detail=8) while left button is held
        press_extra = hm.makemousehookevent(_make_x_event(evt_type=4, detail=8))[0]
        assert press_extra[4] == EventConstants.MOUSE_BUTTON_PRESS
        assert press_extra[13] == MouseConstants.MOUSE_BUTTON_NONE
        assert hm.pressedMouseButtons == MouseConstants.MOUSE_BUTTON_LEFT

        # Unmapped side button release (detail=8) and scroll wheel release (detail=4, type=5)
        release_extra = hm.makemousehookevent(_make_x_event(evt_type=5, detail=8))[0]
        assert release_extra[4] == EventConstants.MOUSE_BUTTON_RELEASE
        assert release_extra[13] == MouseConstants.MOUSE_BUTTON_NONE
        assert hm.pressedMouseButtons == MouseConstants.MOUSE_BUTTON_LEFT

        release_scroll = hm.makemousehookevent(_make_x_event(evt_type=5, detail=4))[0]
        assert release_scroll[13] == MouseConstants.MOUSE_BUTTON_NONE
        assert hm.pressedMouseButtons == MouseConstants.MOUSE_BUTTON_LEFT

        # Mapped left button release clears pressedMouseButtons back to 0
        release_left = hm.makemousehookevent(_make_x_event(evt_type=5, detail=1))[0]
        assert release_left[12] is False
        assert release_left[13] == MouseConstants.MOUSE_BUTTON_LEFT
        assert hm.pressedMouseButtons == 0
    finally:
        if prev_pyxhook is None:
            sys.modules.pop("psychopy.iohub.devices.pyXHook", None)
        else:
            sys.modules["psychopy.iohub.devices.pyXHook"] = prev_pyxhook
