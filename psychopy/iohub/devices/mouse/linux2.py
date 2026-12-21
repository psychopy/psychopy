# -*- coding: utf-8 -*-
# Part of the PsychoPy library
# Copyright (C) 2012-2020 iSolver Software Solutions (C) 2021 Open Science Tools Ltd.
# Distributed under the terms of the GNU General Public License (GPL).

import ctypes as ct
import ctypes.util
from ctypes import cdll

from . import MouseDevice
from .. import Computer, Device, xlib
from ..keyboard import Keyboard
from ...constants import EventConstants, MouseConstants
from ...errors import print2err, printExceptionDetailsToStdErr

currentSec = Computer.getTime

_MOTION_EVENT_TYPES = (EventConstants.MOUSE_MOVE, EventConstants.MOUSE_DRAG)


class _XFixesCursorImage(ct.Structure):
    _fields_ = [('x', ct.c_short), ('y', ct.c_short),
                ('width', ct.c_ushort), ('height', ct.c_ushort),
                ('xhot', ct.c_ushort), ('yhot', ct.c_ushort),
                ('cursor_serial', ct.c_ulong),
                ('pixels', ct.POINTER(ct.c_ulong)),
                ('atom', ct.c_ulong),
                ('name', ct.c_char_p)]


_xfixes = None


def _getXFixes():
    """Load libXfixes for cursor image queries (None if unavailable)."""
    global _xfixes
    if _xfixes is None:
        _xfixes = False
        path = ctypes.util.find_library('Xfixes')
        if path:
            try:
                lib = ct.CDLL(path)
                lib.XFixesGetCursorImage.restype = ct.POINTER(_XFixesCursorImage)
                lib.XFixesGetCursorImage.argtypes = [ct.POINTER(xlib.Display)]
                _xfixes = lib
            except (OSError, AttributeError):
                pass
    return _xfixes or None


def isCursorHidden(xdisplay):
    """Whether the X server's current cursor image is fully transparent.

    PsychoPy (pyglet) hides the mouse cursor by giving its window a blank
    cursor, so this is True while the pointer is over a PsychoPy window that
    has ``mouseVisible = False``.

    Returns:
        bool or None: None if it could not be determined.
    """
    lib = _getXFixes()
    if lib is None or not xdisplay:
        return None
    img = lib.XFixesGetCursorImage(xdisplay)
    if not img:
        return None
    try:
        c = img.contents
        n = c.width * c.height
        return not any((c.pixels[i] >> 24) & 0xff for i in range(n))
    finally:
        xlib.XFree(ct.cast(img, ct.c_void_p))


class Mouse(MouseDevice):
    """The Mouse class and related events represent a standard computer mouse
    device and the events a standard mouse can produce.

    Mouse position data is mapped to the coordinate space defined in the
    ioHub configuration file for the Display.

    """

    _xdll = None
    _xfixsdll = None
    _xdisplay = None
    _xscreen_count = None

    __slots__ = ['_cursorVisible', '_lastMotionTime', '_lastMotionWindow',
                 '_warnedSetPosition']

    def __init__(self, *args, **kwargs):
        MouseDevice.__init__(self, *args, **kwargs['dconfig'])

        self._cursorVisible = True
        # time and PsychoPy window handle of the last mouse motion seen over
        # a PsychoPy window; used to tell if setPosition can work on Wayland
        self._lastMotionTime = None
        self._lastMotionWindow = None
        self._warnedSetPosition = False

        if Mouse._xdll is None:
            try:
                Mouse._xdll = cdll.LoadLibrary('libX11.so')
                try:
                    # should use linux cmd:
                    # find /usr/lib -name libXfixes.so\*
                    # to find full path to the lib (if it exists)
                    #
                    Mouse._xfixsdll = cdll.LoadLibrary('libXfixes.so')
                except Exception:
                    try:
                        Mouse._xfixsdll = cdll.LoadLibrary(
                            'libXfixes.so.3.1.0')
                    except Exception:
                        print2err(
                            'ERROR: Mouse._xfixsdll is None. libXfixes.so could not be found')
            except Exception:
                print2err(
                    'ERROR: Mouse._xdll is None. libX11.so could not be found')

        Mouse._xdisplay = xlib.XOpenDisplay(None)
        Mouse._xscreen_count = xlib.XScreenCount(Mouse._xdisplay)

        if Mouse._xfixsdll and self._xdll and self._display_device and self._display_device._xwindow is None:
            self._display_device._xwindow = self._xdll.XRootWindow(
                Mouse._xdisplay, self._display_device.getIndex())


    def _initialMousePos(self):
        """If getPosition is called prior to any mouse events being received,
        this method gets the current system cursor pos.
        TODO: Implement Linux version
        """
        if self._position is None:
            self._position = 0.0, 0.0
            self._lastPosition = 0.0, 0.0

    def _setPositionProblem(self):
        """Reason setPosition() can not move the system cursor, or None.

        Under Wayland, XWayland can only move the pointer (by emulating the
        warp) while the cursor is hidden over the X window that has pointer
        focus; otherwise the warp only changes XWayland's idea of the pointer
        position and the visible cursor does not move.
        """
        if not Computer.isWaylandSession():
            return None
        hidden = isCursorHidden(Mouse._xdisplay)
        if hidden is False:
            return ('the mouse cursor is visible; under Wayland the cursor '
                    'can only be moved while it is hidden over a PsychoPy '
                    'window (win.mouseVisible = False)')
        wins = {}
        if self._iohub_server is not None and self._iohub_server._psychopy_windows:
            wins = self._iohub_server._psychopy_windows
        winfo = wins.get(self._lastMotionWindow)
        if (winfo is None or self._lastMotionTime is None
                or self._lastMotionTime < winfo.get('registered_time', 0.0)):
            return ("the mouse hasn't moved over a PsychoPy window since the "
                    'window opened, so under Wayland the window does not have '
                    'the pointer yet')
        if hidden is None:
            return ('could not check whether the mouse cursor is hidden '
                    '(libXfixes not available)')
        return None

    def _noteMotion(self, event_array):
        """Remember mouse motion over a PsychoPy window (desktop pixel
        coordinates, before conversion to window units)."""
        if event_array[4] not in _MOTION_EVENT_TYPES:
            return
        if self._iohub_server is None or not self._iohub_server._psychopy_windows:
            return
        wid, _, _ = self._desktopToWindowPos((event_array[15], event_array[16]))
        if wid:
            self._lastMotionTime = currentSec()
            self._lastMotionWindow = wid

    def _nativeSetMousePos(self, px, py):
        if not self._warnedSetPosition:
            problem = self._setPositionProblem()
            if problem:
                self._warnedSetPosition = True
                print2err('WARNING: Mouse.setPosition() will probably not move '
                          'the mouse cursor: {}. The position iohub reports '
                          'will change, but the cursor will not, and the next '
                          'mouse movement continues from where the cursor '
                          'really is. Use Mouse.canSetPosition() to check. '
                          'This warning is only shown once.'.format(problem))
        Mouse._xdll.XWarpPointer(
            Mouse._xdisplay,
            None,
            self._display_device._xwindow,
            0,
            0,
            0,
            0,
            int(px),
            int(py))
        Mouse._xdll.XFlush(Mouse._xdisplay)

    def _nativeEventCallback(self, event):
        try:
            self._noteMotion(event[0])
            if self.isReportingEvents():
                logged_time = currentSec()
                event_array = event[0]

                if self._iohub_server is None or self._iohub_server._psychopy_windows is None:
                    # Do not report event if no ioHub server is running or no psychopy window is open
                    return True

                psychowins = self._iohub_server._psychopy_windows.keys()
                report_all = self.getConfiguration().get('report_system_wide_events', True)
                if report_all is False and psychowins and event_array[-1] not in psychowins:
                    return True

                event_array[3] = Device._getNextEventID()

                display_index = self.getDisplayIndexForMousePosition((event_array[15], event_array[16]))
                if display_index == -1:
                    if self._last_display_index is not None:
                        display_index = self._last_display_index
                    else:
                        # Do not report event to iohub if it does not map to a display
                        # ?? Can this ever actually happen ??
                        return True

                enable_multi_window = self.getConfiguration().get('enable_multi_window', False)
                if enable_multi_window is False:
                    # convert mouse position to psychopy window coord space
                    display_index = self._display_device.getIndex()
                    x, y = self._display_device._pixel2DisplayCoord(event_array[15], event_array[16], display_index)
                    event_array[15] = x
                    event_array[16] = y
                else:
                    wid, wx, wy = self._desktopToWindowPos((event_array[15], event_array[16]))
                    if wid:
                        wx, wy = self._pix2windowUnits(wid, (wx, wy))
                        event_array[15], event_array[16] = x, y = wx, wy
                        event_array[-1] = wid
                    else:
                        event_array[-1] = 0
                        x = event_array[15]
                        y = event_array[16]

                event_array[-2] = Keyboard._modifier_value
                self._lastPosition = self._position
                self._position = x, y

                event_array[11] = display_index
                self._last_display_index = self._display_index
                self._display_index = display_index

                bstate = event_array[-11]
                bnum = event_array[-10]

                if bnum is not MouseConstants.MOUSE_BUTTON_NONE:
                    self.activeButtons[bnum] = int(bstate)

                self._scrollPositionY = event_array[-3]

                self._addNativeEventToBuffer(event_array)

                self._last_callback_time = logged_time
        except Exception:
            printExceptionDetailsToStdErr()
        return True

    def _getIOHubEventObject(self, native_event_data):
        return native_event_data

    def _close(self):
        if Mouse._xdll:
            #if Mouse._xfixsdll and self._nativeGetSystemCursorVisibility() is False:
            #    Mouse._xfixsdll.XFixesShowCursor(
            #        Mouse._xdisplay, self._display_device._xwindow)
            Mouse._xdll.XCloseDisplay(Mouse._xdisplay)
            Mouse._xdll = None
            Mouse._xfixsdll = None
            Mouse._xdisplay = None
            Mouse._xscreen_count = None

            try:
                self._display_device._xwindow = None
            except Exception:
                pass
