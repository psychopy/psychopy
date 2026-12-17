#!/usr/bin/env python
# -*- coding: utf-8 -*-

# Part of the PsychoPy library
# Copyright (C) 2002-2018 Jonathan Peirce (C) 2019-2025 Open Science Tools Ltd.
# Distributed under the terms of the GNU General Public License (GPL).

"""A Backend class defines the core low-level functions required by a Window
class, such as the ability to create an OpenGL context and flip the window.

Users simply call visual.Window(..., winType='pyglet') and the winType is then
used by backends.getBackend(winType) which will locate the appropriate class
and initialize an instance using the attributes of the Window.
"""

import sys
import os
from contextlib import contextmanager
import platform
import numpy as np

import psychopy
from psychopy import core, prefs
from psychopy.hardware import mouse
from psychopy import logging, event, platform_specific
from psychopy.tools.attributetools import attributeSetter
from psychopy.tools import systemtools
from .gamma import setGamma, setGammaRamp, getGammaRamp, getGammaRampSize
from .. import globalVars
from ._base import BaseBackend, closeOnInitError
from . import _events

import pyglet
import pyglet.window as pyglet_window
import pyglet.window.mouse as pyglet_mouse
import psychopy.tools.opengl as GL

# Pyglet's GLX contexts (via XWayland) can't be current on the same thread as
# the EGL contexts GLFW creates under Wayland, and importing `pygletgl` makes
# one current
_glfwBackend = sys.modules.get('psychopy.visual.backends.glfwbackend')
if (_glfwBackend is not None and _glfwBackend._isWayland() and
        _glfwBackend._shadowWindow is not None):
    raise RuntimeError(
        "Pyglet windows can't be used alongside GLFW windows under Wayland. "
        "Use one window type, or set the environment variable "
        "`PYGLFW_LIBRARY_VARIANT=x11` (before importing PsychoPy) to use GLFW "
        "through XWayland.")

import psychopy.tools.pygletgl as pygletgl  # pyglet windows with legacy contexts

# `pyglet.canvas` was renamed `pyglet.display` in pyglet 2.1
if pyglet.version < '2.1':
    import pyglet.canvas as pyglet_display
else:
    import pyglet.display as pyglet_display

# get the default display
if pyglet.version < '1.4':
    _default_display_ = pyglet.window.get_platform().get_default_display()
else:
    _default_display_ = pyglet_display.get_display()

# On Linux, the pyglet display (X server connection) each requested X screen's
# windows are made on, with whether it's of that X screen, by requested screen
_xDisplays = {}


def _getXDisplay(xScreen):
    """Get the pyglet display for windows on an X screen (Linux only).

    Each pyglet display is a connection to the X server, which pyglet never
    closes (not even when its windows are closed), and an X server takes a
    limited number of connections (e.g. 256 for Xvfb). So the windows of an X
    screen share one display, rather than each opening (and leaking) its own.

    Parameters
    ----------
    xScreen : int
        The X screen requested (the window's `screen`).

    Returns
    -------
    tuple
        The display, and whether it's of the X screen requested (if not, it's
        of X screen 0, whose screens, e.g. with Xinerama, include it).
    """
    if xScreen in _xDisplays:
        return _xDisplays[xScreen]

    if xScreen == getattr(_default_display_, 'x_screen', None):
        # the default display already connects to this X screen
        found = (_default_display_, True)
    else:
        try:
            found = (pyglet_display.Display(x_screen=xScreen), True)
        except pyglet_display.xlib.NoSuchDisplayException:
            # Maybe xinerama? Use X screen 0, and get the specified screen
            # from its screens (the failed attempt is remembered too, as it
            # opens a connection before finding there's no such X screen)
            found = (_getXDisplay(0)[0], False)
    _xDisplays[xScreen] = found
    return found


USE_LEGACY_GL = GL.USE_LEGACY_GL


# Cursors available to pyglet. These are used to map string names to symbolic
# constants used to specify which cursor to use.
_PYGLET_CURSORS_ = {
    # common with GLFW
    'default': pyglet_window.Window.CURSOR_DEFAULT,
    'arrow': pyglet_window.Window.CURSOR_DEFAULT,
    'ibeam': pyglet_window.Window.CURSOR_TEXT,
    'text': pyglet_window.Window.CURSOR_TEXT,
    'crosshair': pyglet_window.Window.CURSOR_CROSSHAIR,
    'hand': pyglet_window.Window.CURSOR_HAND,
    'hresize': pyglet_window.Window.CURSOR_SIZE_LEFT_RIGHT,
    'vresize': pyglet_window.Window.CURSOR_SIZE_UP_DOWN,
    # pyglet only
    'help': pyglet_window.Window.CURSOR_HELP,
    'no': pyglet_window.Window.CURSOR_NO,
    'size': pyglet_window.Window.CURSOR_SIZE,
    'downleft': pyglet_window.Window.CURSOR_SIZE_DOWN_LEFT,
    'downright': pyglet_window.Window.CURSOR_SIZE_DOWN_RIGHT,
    'lresize': pyglet_window.Window.CURSOR_SIZE_LEFT,
    'rresize': pyglet_window.Window.CURSOR_SIZE_RIGHT,
    'uresize': pyglet_window.Window.CURSOR_SIZE_UP,
    'upleft': pyglet_window.Window.CURSOR_SIZE_UP_LEFT,
    'upright': pyglet_window.Window.CURSOR_SIZE_UP_RIGHT,
    'wait': pyglet_window.Window.CURSOR_WAIT,
    'waitarrow': pyglet_window.Window.CURSOR_WAIT_ARROW
}

_PYGLET_MOUSE_BUTTONS_ = {
    pyglet_mouse.LEFT: mouse.MOUSE_BUTTON_LEFT,
    pyglet_mouse.MIDDLE: mouse.MOUSE_BUTTON_MIDDLE,
    pyglet_mouse.RIGHT: mouse.MOUSE_BUTTON_RIGHT
}

# names of mouse buttons in events passed to window listeners
_PYGLET_BUTTON_NAMES_ = {
    pyglet_mouse.LEFT: 'left',
    pyglet_mouse.MIDDLE: 'middle',
    pyglet_mouse.RIGHT: 'right',
    getattr(pyglet_mouse, 'MOUSE4', 8): 'back',
    getattr(pyglet_mouse, 'MOUSE5', 16): 'forward'
}


def _pygletButtonNames(buttons):
    """Names of the buttons in a pyglet button bitmask."""
    return frozenset(
        name for button, name in _PYGLET_BUTTON_NAMES_.items()
        if buttons & button)


if sys.platform == 'darwin':
    from . import _macos
from . import _linux, _win32


def _handlePaintWhileQueuing():
    """Have pyglet handle `WM_PAINT` even for windows which aren't dispatching
    events, on Windows.

    `dispatch_events()` on one window takes messages for every window of the
    thread. Those for other windows are queued until they dispatch their own,
    and Windows is told they were handled. But a window's `WM_PAINT` is sent
    until it's validated, which only pyglet's handler does (by leaving it to
    `DefWindowProc`), so with another window to paint, `dispatch_events()`
    takes `WM_PAINT` for it forever and never returns. Messages in
    `_priority_events` are always handled, and the handler for `WM_PAINT`
    queues the `on_expose` event for the window to dispatch itself.
    """
    if sys.platform != 'win32':
        return
    try:
        from pyglet.window import win32 as pygletWin32
        from pyglet.libs.win32 import constants as win32Constants
        priorityEvents = pygletWin32._priority_events
        if win32Constants.WM_PAINT not in priorityEvents:
            priorityEvents.append(win32Constants.WM_PAINT)
    except (ImportError, AttributeError) as err:
        logging.debug(
            "Unable to have pyglet handle WM_PAINT while queuing events, so "
            "dispatching events with more than one window open may hang: "
            "{}".format(err))


_handlePaintWhileQueuing()


def _handlePaintWhileQueuing():
    """Have pyglet handle `WM_PAINT` even for windows which aren't dispatching
    events, on Windows.

    `dispatch_events()` on one window takes messages for every window of the
    thread. Those for other windows are queued until they dispatch their own,
    and Windows is told they were handled. But a window's `WM_PAINT` is sent
    until it's validated, which only pyglet's handler does (by leaving it to
    `DefWindowProc`), so with another window to paint, `dispatch_events()`
    takes `WM_PAINT` for it forever and never returns. Messages in
    `_priority_events` are always handled, and the handler for `WM_PAINT`
    queues the `on_expose` event for the window to dispatch itself.
    """
    if sys.platform != 'win32':
        return
    try:
        from pyglet.window import win32 as pygletWin32
        from pyglet.libs.win32 import constants as win32Constants
        priorityEvents = pygletWin32._priority_events
        if win32Constants.WM_PAINT not in priorityEvents:
            priorityEvents.append(win32Constants.WM_PAINT)
    except (ImportError, AttributeError) as err:
        logging.debug(
            "Unable to have pyglet handle WM_PAINT while queuing events, so "
            "dispatching events with more than one window open may hang: "
            "{}".format(err))


_handlePaintWhileQueuing()


class PygletBackend(BaseBackend):
    """The pyglet backend is the most used backend. It has no dependencies
    or C libs that need compiling, but may not be as fast or efficient as libs
    like GLFW.

    """

    GL = GL
    winTypeName = 'pyglet'

    @closeOnInitError
    def __init__(self, win, backendConf=None):
        """Set up the backend window according the params of the PsychoPy win

        Parameters
        ----------
        win : `psychopy.visual.Window` instance
            PsychoPy Window (usually not fully created yet).
        backendConf : `dict` or `None`
            Backend configuration options. Options are specified as a dictionary
            where keys are option names and values are settings. For this
            backend the following options are available:

            * `bpc` (`array_like` of `int`) Bits per color (R, G, B).
            * `depthBits` (`int`) Framebuffer (back buffer) depth bits.
            * `stencilBits` (`int`) Framebuffer (back buffer) stencil bits.

        Examples
        --------
        Create a window using the Pyglet backend and specify custom options::

            import psychopy.visual as visual

            options = {'bpc': (8, 8, 8), 'depthBits': 24, 'stencilBits': 8}
            win = visual.Window(winType='pyglet', backendOptions=options)

        """
        BaseBackend.__init__(self, win)  # sets up self.win=win as weakref

        # if `None`, change to `dict` to extract options
        backendConf = backendConf if backendConf is not None else {}

        if not isinstance(backendConf, dict):  # type check on options
            raise TypeError(
                'Object passed to `backendConf` must be type `dict`.')

        self._gammaErrorPolicy = win.gammaErrorPolicy
        self._origGammaRamp = None
        self._rampSize = None

        # macOS only, set once the window is created
        self._displayLinkMacOS = None
        self._appNapActivityMacOS = None
        # times presentation of swaps on Windows and Linux, made when first
        # needed (see `_getSwapTimer`)
        self._swapTimer = None
        self._swapTimerMade = False
        # this window's own context on high DPI (e.g. Retina) displays, to get
        # the size of its framebuffer from
        self._retinaContext = None

        vsync = 0

        # provide warning if stereo buffers are requested but unavailable
        if win.stereo and not GL.gl_info.have_extension('GL_STEREO'):
            logging.warning(
                'A stereo window was requested but the graphics '
                'card does not appear to support GL_STEREO')
            win.stereo = False

        if sys.platform == 'darwin' and not win.useRetina and pyglet.version >= "1.3":
            logging.warn(
                "As of PsychoPy 1.85.3 OSX windows should all be set to "
                "`useRetina=True` (or remove the argument). Pyglet 1.3 appears "
                "to be forcing us to use retina on any retina-capable screen "
                "so setting to False has no effect."
            )
            win.useRetina = True

        # window framebuffer configuration
        bpc = backendConf.get('bpc', (8, 8, 8))
        if isinstance(bpc, int):
            win.bpc = (bpc, bpc, bpc)
        else:
            win.bpc = bpc

        win.depthBits = int(backendConf.get('depthBits', 8))

        if win.allowStencil:
            win.stencilBits = int(backendConf.get('stencilBits', 8))
        else:
            win.stencilBits = 0

        # multisampling
        sample_buffers = 0
        aa_samples = 0

        if win.multiSample:
            sample_buffers = 1
            # get maximum number of samples the driver supports
            max_samples = GL.GLint()
            GL.glGetIntegerv(GL.GL_MAX_SAMPLES, max_samples)

            if (win.numSamples >= 2) and (
                        win.numSamples <= max_samples.value):
                # NB - also check if divisible by two and integer?
                aa_samples = win.numSamples
            else:
                logging.warning(
                    'Invalid number of MSAA samples provided, must be '
                    'integer greater than two. Disabling.')
                win.multiSample = False

        # with an FBO, stimuli are drawn to a multisampled FBO instead (see
        # `Window._setupFrameBuffer()`), so the back buffer it's copied to
        # doesn't need to be, and not every display offers one which is
        if win.useFBO:
            sample_buffers = aa_samples = 0

        skip_screen_warn = False
        if platform.system() == 'Linux':
            # (if it's of the X screen requested, we'll only get a single
            # x-screen back, otherwise the specified screen is got later)
            display, skip_screen_warn = _getXDisplay(int(win.screen))
            allScrs = display.get_screens()
        else:
            allScrs = _default_display_.get_screens()

        # Screen (from Exp Settings) is 0-indexed,
        # so the second screen is Screen 1
        if len(allScrs) < int(win.screen) + 1:
            if not skip_screen_warn:
                logging.warn("Requested an unavailable screen number - "
                             "using first available.")
            thisScreen = allScrs[0]
        else:
            thisScreen = allScrs[win.screen]
            if win.autoLog:
                logging.info('configured pyglet screen %i' % win.screen)

        # configure the window context
        config = pygletgl.createConfig(
            depth_size=win.depthBits,
            double_buffer=True,
            sample_buffers=sample_buffers,
            samples=aa_samples,
            stencil_size=win.stencilBits,
            stereo=win.stereo,
            vsync=vsync,
            red_size=win.bpc[0],
            green_size=win.bpc[1],
            blue_size=win.bpc[2])

        # check if we can have this configuration
        validConfigs = thisScreen.get_matching_configs(config)
        if not validConfigs:
            # check which configs are invalid for the display
            raise RuntimeError(
                "Specified window configuration is not supported by this "
                "display.")

        # if fullscreen check screen size
        if win._isFullScr:
            win._checkMatchingSizes(
                win.clientSize, [thisScreen.width, thisScreen.height])
            w = h = None
        else:
            w, h = win.clientSize
        if win.allowGUI:
            style = None
        else:
            style = 'borderless'

        # create the window
        try:
            self.winHandle = pygletgl.Window(
                width=w, height=h,
                caption="PsychoPy",
                fullscreen=win._isFullScr,
                config=config,
                screen=thisScreen,
                style=style)
        except pygletgl.ContextException:
            # turn off the shadow window an try again
            pyglet.options['shadow_window'] = False
            self.winHandle = pygletgl.Window(
                width=w, height=h,
                caption="PsychoPy",
                fullscreen=win._isFullScr,
                config=config,
                screen=thisScreen,
                style=style)
            logging.warning(
                "Pyglet shadow_window has been turned off. This is "
                "only an issue for you if you need multiple "
                "stimulus windows, in which case update your "
                "graphics card and/or graphics drivers.")
        try:
            icns = [
                pyglet.image.load(
                    prefs.paths['assets'] + os.sep + "Psychopy Window Favicon@16w.png"
                ),
                pyglet.image.load(
                    prefs.paths['assets'] + os.sep + "Psychopy Window Favicon@32w.png"
                ),
            ]
            self.winHandle.set_icon(*icns)
        except BaseException:
            pass

        if sys.platform == 'win32':
            # pyHook window hwnd maps to:
            # pyglet 1.14 -> window._hwnd
            # pyglet 1.2a -> window._view_hwnd
            if pyglet.version > "1.2":
                win._hw_handle = self.winHandle._view_hwnd
            else:
                win._hw_handle = self.winHandle._hwnd

            self._frameBufferSize = np.array(win.clientSize)
        elif sys.platform == 'darwin':
            if win.useRetina:
                self._retinaContext = self.winHandle.context._nscontext
                self._frameBufferSize = np.array(self._getWindowSizes()[1])
                if win.clientSize[0] == self._frameBufferSize[0]:
                    win.useRetina = False  # the screen is not a retina display
            else:
                self._frameBufferSize = np.array(win.clientSize)
            try:
                # python 32bit (1.4. or 1.2 pyglet)
                win._hw_handle = self.winHandle._window.value
            except Exception:
                # pyglet 1.2 with 64bit python?
                win._hw_handle = self.winHandle._nswindow.windowNumber()
            # Here we temporarily set the window to the bottom right corner of the
            # requested screen so the correct screen is always detected for NSWindow.
            # The actual location is then set below using the pyglet set_location()
            # method on the CocoaWindow object that wraps the NSWindow as _nswindow.
            # This is necessary because NSScreen origin is the bottom left corner of
            # the unshifted main screen and positive up, while pyglet origin is the top
            # left corner of the shifted main screen and positive down. If thisScreen is
            # not the main screen, we need to prevent self.winHandle._nswindow.screen()
            # from returning None, which can happen when the c binding returns nil if the
            # window is offscreen as a result of flipped y values of origins beween pyglet
            # and NSWindow coordinate systems.
            from pyglet.libs.darwin import cocoapy
            mainScreen_y_from_NSOrigin = allScrs[0].y + allScrs[0].height
            thisScreen_y_from_NSOrigin = thisScreen.y + thisScreen.height
            thisScreen_y = mainScreen_y_from_NSOrigin - thisScreen_y_from_NSOrigin
            temp_origin = cocoapy.NSPoint(thisScreen.x, thisScreen_y)
            self.winHandle._nswindow.setFrameOrigin_(temp_origin)

            # synchronize flips with the display refresh using a DisplayLink
            self._displayLinkMacOS = _macos.DisplayLinkMacOS.create(
                self.winHandle._nswindow.ptr)

            # opt out of App Nap while the window is open
            self._appNapActivityMacOS = _macos.beginAppNapOptOut()

        elif sys.platform.startswith('linux'):
            win._hw_handle = self.winHandle._window
            self._frameBufferSize = np.array(win.clientSize)

        # check for necessary extensions, both part of OpenGL 3.0+
        if win.useFBO and not GL.gl_info.have_version(3):
            if not GL.gl_info.have_extension('GL_EXT_framebuffer_object'):
                msg = ("Trying to use a framebuffer object but "
                       "GL_EXT_framebuffer_object is not supported. Disabled")
                logging.warn(msg)
                win.useFBO = False
            if not GL.gl_info.have_extension('GL_ARB_texture_float'):
                msg = ("Trying to use a framebuffer object but "
                       "GL_ARB_texture_float is not supported. Disabling")
                logging.warn(msg)
                win.useFBO = False

        if pyglet.version < "1.2" and sys.platform == 'darwin':
            platform_specific.syncSwapBuffers(1)

        # add these methods to the pyglet window
        self.winHandle.setGamma = setGamma
        self.winHandle.setGammaRamp = setGammaRamp
        self.winHandle.getGammaRamp = getGammaRamp
        self.winHandle.set_vsync(True)
        if sys.platform == 'win32' and not win._isFullScr:
            # On Windows 8 and later, pyglet (as of 2.1) turns off vsync for
            # windows which aren't full screen, leaving them to be synced by
            # the DWM, but then doesn't wait for the DWM in `flip()`, so they
            # aren't synced at all. Sync them with the swap interval instead,
            # as the GLFW backend does.
            self.winHandle.context.set_vsync(True)
        # input state for events passed to window listeners, the key last
        # pressed and still held, whether its text or motion event is still to
        # come, and the mouse buttons held
        self._keyHeld = None
        self._keyAwaitingInput = False
        self._buttonsHeld = 0
        self.winHandle.on_text = self._onPygletText
        self.winHandle.on_move = self.onMove
        self.winHandle.on_resize = self.onResize
        # pyglet 2+ sets the viewport in whichever context is current before
        # dispatching `on_resize`, which may be another window's
        if hasattr(self.winHandle, '_on_internal_resize'):
            self._pygletInternalResize = self.winHandle._on_internal_resize
            self.winHandle._on_internal_resize = self._onInternalResize
        # likewise when the window moves to a display with a different pixel
        # density, which changes the size of the framebuffer (pyglet 2.1+)
        if hasattr(self.winHandle, '_on_internal_scale'):
            self._pygletInternalScale = self.winHandle._on_internal_scale
            self.winHandle._on_internal_scale = self._onInternalScale
        self.winHandle.on_text_motion = self._onPygletTextMotion
        self.winHandle.on_key_press = self.onKey
        self.winHandle.on_key_release = self.onKeyRelease
        self.winHandle.on_mouse_press = self.onMouseButtonPress
        self.winHandle.on_mouse_release = self.onMouseButtonRelease
        self.winHandle.on_mouse_scroll = self.onMouseScroll
        self.winHandle.on_mouse_motion = self.onMouseMove
        self.winHandle.on_mouse_drag = self.onMouseDrag
        self.winHandle.on_mouse_enter = self.onMouseEnter
        self.winHandle.on_mouse_leave = self.onMouseLeave

        if not win.allowGUI:
            # make mouse invisible. Could go further and make it 'exclusive'
            # (but need to alter x,y handling then)
            self.winHandle.set_mouse_visible(False)
        if not win.pos:
            # work out the location of the top-left corner to place at the screen center
            win.pos = [(thisScreen.width - win.clientSize[0]) / 2,
                       (thisScreen.height - win.clientSize[1]) / 2]
        if sys.platform == 'darwin':
            # always need to set the cocoa window location due to origin changes
            screenHeight_offset = thisScreen.height - allScrs[0].height
            self.winHandle.set_location(int(win.pos[0] + thisScreen.x),
                                        int(win.pos[1] + thisScreen.y + screenHeight_offset))
        elif not win._isFullScr:
            # add the necessary amount for second screen
            self.winHandle.set_location(int(win.pos[0] + thisScreen.x),
                                        int(win.pos[1] + thisScreen.y))

        try:  # to load an icon for the window
            iconFile = os.path.join(psychopy.prefs.paths['assets'],
                                    'window.ico')
            icon = pyglet.image.load(filename=iconFile)
            self.winHandle.set_icon(icon)
        except Exception:
            pass  # doesn't matter

        # store properties of the system
        self._driver = GL.gl_info.get_renderer()
        logging.info("Using renderer '{}' for graphics".format(self._driver))

        # report the OpenGL version
        glVersion = GL.gl_info.get_version()
        logging.info("OpenGL version supported by driver is {}.{}".format(
            glVersion[0], glVersion[1]))

        if int(glVersion[0]) < 2:
            raise RuntimeError(
                "OpenGL version 2.0 or higher is required! Please update your "
                "graphics drivers or use a different backend.")

    @property
    def frameBufferSize(self):
        """Size of the presently active framebuffer in pixels (w, h)."""
        return self._frameBufferSize

    @property
    def shadersSupported(self):
        # on pyglet shaders are fine so just check GL>2.0
        return int(GL.gl_info.get_version()[0]) >= 2

    def getFutureFlipTimestamp(self):
        """When a frame submitted now is due to be presented, as reported by
        a macOS DisplayLink for this window (see `_macos.DisplayLinkMacOS`).
        Unlike assuming one frame period after the last flip returned, this
        is tied to the display's actual refresh cycle.

        Returns `None` if unavailable, e.g. on non-macOS platforms, macOS
        versions prior to 14, or if the last flip wasn't confirmed by a
        DisplayLink callback (none received yet, or callbacks are paused
        because the window is occluded/minimized), since the last reported
        target timestamp would be stale.
        """
        if self._displayLinkMacOS is None:
            return None

        return self._displayLinkMacOS.getFutureFlipTimestamp()

    def _getSwapTimer(self):
        """The timer of when swaps are presented on Windows or Linux
        (`_win32.DwmSwapTimer` or `_linux.OMLSwapTimer`), made the first time
        it's needed. `None` if there's no way to time them here.
        """
        if not self._swapTimerMade:
            self._swapTimerMade = True
            if sys.platform == 'win32':
                self._swapTimer = _win32.DwmSwapTimer.create()
            elif sys.platform.startswith('linux'):
                context = self.winHandle.context
                self._swapTimer = _linux.OMLSwapTimer.create(
                    getattr(context, 'x_display', None),
                    getattr(context, 'glx_window', None))

        return self._swapTimer

    @property
    def flipTimestampSource(self):
        """Name of where `getLastFlipTimestamp()` gets presentation times
        from: 'displaylink' on macOS, 'dwm' on Windows, 'oml' on Linux, or
        `None` if there's no source here (e.g. macOS before 14, Windows with
        more than one display, or a Linux driver without
        `GLX_OML_sync_control`).
        """
        if self._displayLinkMacOS is not None:
            return 'displaylink'
        swapTimer = self._getSwapTimer()

        return None if swapTimer is None else swapTimer.source

    def getLastFlipTimestamp(self):
        """When the frame of the last swap was presented on screen, as
        reported by the source given by `flipTimestampSource`.

        Returns `None` if there's no source, or it couldn't tell for that
        swap.
        """
        if self._displayLinkMacOS is not None:
            return self._displayLinkMacOS.getLastFlipTimestamp()
        swapTimer = self._getSwapTimer()

        return None if swapTimer is None else swapTimer.lastTimestamp

    def _timeSwap(self):
        """Time the presentation of the swap just made, if the window uses
        presentation times as flip times, since timing it can wait for it to
        complete.
        """
        win = self.win
        if win is None or getattr(win, 'flipTimestamps', None) != 'auto' or \
                not win.waitBlanking:
            return
        swapTimer = self._getSwapTimer()
        if swapTimer is not None:
            swapTimer.afterSwap()

    def swapBuffers(self, flipThisFrame=True):
        """Performs various hardware events around the window flip and then
        performs the actual flip itself (assuming that flipThisFrame is true)

        :param flipThisFrame: setting this to False treats this as a frame but
            doesn't actually trigger the flip itself (e.g. because the device
            needs multiple rendered frames per flip)
        """
        # make sure this is current context
        if globalVars.currWindow != self:
            self.winHandle.switch_to()
            globalVars.currWindow = self

        # DEPRECATED: this is now done in the Window class
        if USE_LEGACY_GL:
            GL.glTranslatef(0.0, 0.0, -5.0)

        for dispatcher in self.win._eventDispatchers:
            try:
                dispatcher.dispatch_events()
            except AttributeError:
                dispatcher._dispatch_events()

        # this might need to be done even more often than once per frame?
        self.winHandle.dispatch_events()

        # for pyglet 1.1.4 you needed to call media.dispatch for
        # movie updating
        if pyglet.version < '1.2':
            pyglet.media.dispatch_events()  # for sounds to be processed
    
        if flipThisFrame:
            if self._displayLinkMacOS is not None:
                self._displayLinkMacOS.flip(self.winHandle.flip)
                # process any input events that queued up while waiting
                self.winHandle.dispatch_events()
            else:
                self.winHandle.flip()
                self._timeSwap()

    @property
    def shareGroup(self):
        """Identifies the group of OpenGL contexts this window's context shares
        objects with (see `BaseBackend.shareGroup`): Pyglet's object space,
        which every Pyglet window shares with Pyglet's shadow window.
        """
        return self.winHandle.context.object_space

    def setCurrent(self):
        """Sets this window to be the current rendering target.

        Returns
        -------
        bool
            ``True`` if the context was switched from another. ``False`` is
            returned if ``setCurrent`` was called on an already current window.

        """
        if self != globalVars.currWindow:
            self.winHandle.switch_to()
            globalVars.currWindow = self

            return True

        return False

    def dispatchEvents(self):
        """Dispatch events to the event handler (typically called on each frame)

        :return:
        """
        wins = _default_display_.get_windows()
        for win in wins:
            win.dispatch_events()

    def _getWindowSizes(self):
        """Current sizes of the window and its framebuffer.

        On high DPI (e.g. Retina) displays on macOS, the framebuffer is bigger
        than the window. Both sizes are then got from this window's own
        context, since the size pyglet reports for the window is in
        framebuffer pixels or window coordinates depending on its version and
        `pyglet.options.dpi_scaling`.

        Returns
        -------
        tuple
            Sizes `(w, h)` of the window in window coordinates and of the
            framebuffer in pixels.

        """
        if self._retinaContext is None:
            size = (int(self.winHandle.width), int(self.winHandle.height))
            return size, size

        view = self._retinaContext.view()
        bounds = view.bounds()
        clientSize = bounds.size
        bufferSize = view.convertRectToBacking_(bounds).size

        return ((int(clientSize.width), int(clientSize.height)),
                (int(bufferSize.width), int(bufferSize.height)))

    def _refreshSizes(self):
        """Update the sizes of the window and its framebuffer, and make the
        viewport cover the whole framebuffer, after either has changed size.

        Returns
        -------
        bool
            `True` if the sizes were updated, `False` if they were ignored for
            being empty, as they are while a window is minimized.

        """
        if not self._updateWindowSizes(*self._getWindowSizes()):
            return False

        backWidth, backHeight = (int(v) for v in self._frameBufferSize)
        with self._contextCurrent():
            self.win.viewport = (0, 0, backWidth, backHeight)
            self.win.scissor = (0, 0, backWidth, backHeight)

        return True

    @contextmanager
    def _contextCurrent(self):
        """Make this window's context current for the duration of a `with`
        block, then make the one that was current before current again.

        Window events may be dispatched while another window's context is
        current, so handlers which change OpenGL state use this to change this
        window's. (`win._setCurrent()` is not used for this window since events
        may be dispatched before `win.backend` is set.)

        """
        lastCurrent = globalVars.currWindow
        self.setCurrent()
        try:
            yield
        finally:
            if lastCurrent is not None and lastCurrent is not self and \
                    lastCurrent is not self.win:
                globalVars.currWindow = None  # force the switch back
                # `currWindow` may be set to either a window or its backend
                if hasattr(lastCurrent, 'backend'):
                    lastCurrent._setCurrent()
                else:
                    lastCurrent.setCurrent()

    def _onInternalScale(self, scale, dpi):
        """Run pyglet's own handler for the window moving to a display with a
        different pixel density (pyglet 2.1+) in this window's context, then
        update the sizes of the window and its framebuffer."""
        with self._contextCurrent():
            self._pygletInternalScale(scale, dpi)
        self._refreshSizes()

    def _onInternalResize(self, width, height):
        """Run pyglet's own resize handler (pyglet 2+) in this window's
        context, since it sets the viewport of whichever context is current
        before dispatching `on_resize`."""
        with self._contextCurrent():
            self._pygletInternalResize(width, height)

    def onResize(self, width, height):
        """A method that will be called if the window detects a resize event.

        This method is bound to the window backend resize event, data is
        formatted and forwarded to the user's callback function.

        """
        # `width` and `height` are in framebuffer pixels or window coordinates
        # depending on pyglet's version and settings, so the sizes are got
        # from the window itself
        self._refreshSizes()

        with self._contextCurrent():
            # DEPRECATED - this is now done with matrices we compute
            if USE_LEGACY_GL:
                GL.glMatrixMode(GL.GL_PROJECTION)
                GL.glLoadIdentity()
                GL.glOrtho(-1, 1, -1, 1, -1, 1)
                GL.glMatrixMode(GL.GL_MODELVIEW)
                GL.glLoadIdentity()

        if self._onResizeCallback is not None:
            self._onResizeCallback(self.win, width, height)

    def onKey(self, evt, modifiers):
        """Check for tab key then pass all events to event package."""
        if evt is not None:
            self._keyHeld = (evt, modifiers)
            self._keyAwaitingInput = True
            if self._listening:
                self._dispatchEvent(
                    _events.KEY_PRESS, key=_events.pygletKeyName(evt),
                    modifiers=modifiers)
            thisKey = pyglet.window.key.symbol_string(evt).lower()
            if thisKey == 'tab':
                self.onText('\t')
            event._onPygletKey(evt, modifiers)

    def onKeyRelease(self, evt, modifiers):
        """Event handler for key releases, which only window listeners get
        (see `Window.addEventListener`)."""
        if self._keyHeld is not None and self._keyHeld[0] == evt:
            self._keyHeld = None
        if self._listening:
            self._dispatchEvent(
                _events.KEY_RELEASE, key=_events.pygletKeyName(evt),
                modifiers=modifiers)

    def _dispatchKeyRepeat(self):
        """Tell window listeners a held key repeated, if it did.

        pyglet doesn't repeat key presses while a key is held, only the text or
        cursor motion events they make, so each of those after the first is
        taken as a repeat of the key held.
        """
        if self._keyAwaitingInput:  # the first, made by the press itself
            self._keyAwaitingInput = False
        elif self._keyHeld is not None and self._listening:
            symbol, modifiers = self._keyHeld
            self._dispatchEvent(
                _events.KEY_PRESS, key=_events.pygletKeyName(symbol),
                modifiers=modifiers, repeat=True)

    def _onPygletText(self, text):
        """Event handler for pyglet text events, which tells window listeners
        before handling them as `onText` does.

        This isn't done in `onText` since that is also called for tab key
        presses, which pyglet doesn't send text events for.
        """
        self._dispatchKeyRepeat()
        self._dispatchEvent(_events.TEXT, text=text)
        self.onText(text)

    def _onPygletTextMotion(self, motion):
        """Event handler for pyglet text motion events, see `onCursorKey`."""
        self._dispatchKeyRepeat()
        self.onCursorKey(motion)

    def onText(self, evt):
        """Retrieve the character event(s?) for this window"""
        if evt is not None:
            currentEditable = self.win.currentEditable
            if currentEditable:
                currentEditable._onText(evt)

            event._onPygletText(evt)  # duplicate the event to the psychopy.events lib

    def onCursorKey(self, evt):
        """Processes the events from pyglet.window.on_text_motion

        which is keys like cursor, delete, backspace etc."""
        currentEditable = self.win.currentEditable
        if currentEditable:
            keyName = pyglet.window.key.motion_string(evt)
            currentEditable._onCursorKeys(keyName)

    @attributeSetter
    def gamma(self, gamma):
        self.__dict__['gamma'] = gamma
        if systemtools.isVM_CI():
            return
        if self._origGammaRamp is None:  # get the original if we haven't yet
            self._getOrigGammaRamp()
        if gamma is not None:
            setGamma(
                screenID=self.screenID,
                newGamma=gamma,
                rampSize=self._rampSize,
                driver=self._driver,
                xDisplay=self.xDisplay,
                gammaErrorPolicy=self._gammaErrorPolicy
            )

    @attributeSetter
    def gammaRamp(self, gammaRamp):
        """Gets the gamma ramp or sets it to a new value (an Nx3 or Nx1 array)
        """
        self.__dict__['gammaRamp'] = gammaRamp
        if systemtools.isVM_CI():
            return
        if self._origGammaRamp is None:  # get the original if we haven't yet
            self._getOrigGammaRamp()
        setGammaRamp(
            self.screenID,
            gammaRamp,
            nAttempts=3,
            xDisplay=self.xDisplay,
            gammaErrorPolicy=self._gammaErrorPolicy
        )

    def getGammaRamp(self):
        return getGammaRamp(self.screenID, self.xDisplay,
                            gammaErrorPolicy=self._gammaErrorPolicy)

    def getGammaRampSize(self):
        return getGammaRampSize(self.screenID, self.xDisplay,
                                gammaErrorPolicy=self._gammaErrorPolicy)

    def _getOrigGammaRamp(self):
        """This is just used to get origGammaRamp and will populate that if
        needed on the first call"""
        if self._origGammaRamp is None:
            self._origGammaRamp = self.getGammaRamp()
            self._rampSize = self.getGammaRampSize()
        else:
            return self._origGammaRamp

    @property
    def screenID(self):
        """Returns the screen ID or device context (depending on the platform)
        for the current Window
        """
        if sys.platform == 'win32':
            scrBytes = self.winHandle._dc
            try:
                _screenID = 0xFFFFFFFF & int.from_bytes(
                    scrBytes, byteorder='little')
            except TypeError:
                _screenID = 0xFFFFFFFF & scrBytes
        elif sys.platform == 'darwin':
            try:
                _screenID = self.winHandle._screen.id  # pyglet1.2alpha1
            except AttributeError:
                _screenID = self.winHandle._screen._cg_display_id  # pyglet1.2
        elif sys.platform.startswith('linux'):
            _screenID = self.winHandle._x_screen_id
        else:
            raise RuntimeError("Cannot get pyglet screen ID.")

        return _screenID

    @property
    def xDisplay(self):
        """On X11 systems this returns the XDisplay being used and None on all
        other platforms"""
        if sys.platform.startswith('linux'):
            return self.winHandle._x_display

    def close(self):
        """Close the window and uninitialize the resources
        """
        # Check if window has device context and is thus not closed
        if self.winHandle.context is None:
            return

        # restore the gamma ramp that was active when window was opened
        if self._origGammaRamp is not None:
            self.gammaRamp = self._origGammaRamp

        # end the App Nap opt-out started when the window was opened
        if self._appNapActivityMacOS is not None:
            _macos.endAppNapOptOut(self._appNapActivityMacOS)
            self._appNapActivityMacOS = None

        # stop the DisplayLink before its window goes away
        if self._displayLinkMacOS is not None:
            self._displayLinkMacOS.release()
            self._displayLinkMacOS = None

        wasFullScr = self.winHandle.fullscreen
        screen = self.winHandle.screen

        try:
            self.winHandle.close()
        except Exception:
            pass

        if sys.platform == 'darwin' and wasFullScr:
            self._releaseDisplayMacOS(screen)

        # Pyglet leaves its shadow window's context current after closing a
        # window, so switch back to an open window
        self._makeOpenWindowCurrent()

    @staticmethod
    def _releaseDisplayMacOS(screen):
        """Release a display captured for a fullscreen window which has closed.

        On macOS, pyglet captures the display when it opens a fullscreen
        window, so nothing else can be drawn over it. Closing the window is
        meant to release it again, but pyglet only does so if the display mode
        was changed (`CocoaScreen.restore_mode()` returns early otherwise),
        which it never is for PsychoPy's windows. The display then stays
        captured, showing black over everything else, until the process exits.

        Parameters
        ----------
        screen : pyglet.display.cocoa.CocoaScreen
            Screen the fullscreen window was on.

        """
        # another fullscreen window on the same display still needs it captured
        # (`get_display_id()` would do, but older pyglet versions lack it)
        displayID = screen._cg_display_id
        for openWin in pyglet.app.windows:
            if openWin.fullscreen and \
                    openWin.screen._cg_display_id == displayID:
                return

        try:
            screen.release_display()
        except Exception as err:
            logging.error(
                "Could not release display captured for a fullscreen window: "
                "{}".format(err))

    def setFullScr(self, value):
        """Sets the window to/from full-screen mode.

        Parameters
        ----------
        value : bool or int
            If `True`, resize the window to be fullscreen.

        """
        if value:
            self.winHandle.set_fullscreen(True)
        else:
            # Return to the size the window should be when not fullscreen.
            # Left to itself, pyglet restores the size it saved, which since
            # pyglet 2.1 is in framebuffer pixels and so doubles the window on
            # high DPI (e.g. Retina) displays. This size is in window
            # coordinates.
            width, height = (int(v) for v in self.win.windowedSize)
            self.winHandle.set_fullscreen(False, width=width, height=height)
        self._refreshSizes()

        self.win.resetEyeTransform()

    def setMouseType(self, name='arrow'):
        """Change the appearance of the cursor for this window. Cursor types
        provide contextual hints about how to interact with on-screen objects.

        **Deprecated!** Use `setMouseCursor` instead.

        Parameters
        ----------
        name : str
            Type of standard cursor to use.

        """
        self.setMouseCursor(name)

    def setMouseCursor(self, cursorType='default'):
        """Change the appearance of the cursor for this window. Cursor types
        provide contextual hints about how to interact with on-screen objects.

        The graphics used 'standard cursors' provided by the operating system.
        They may vary in appearance and hot spot location across platforms. The
        following names are valid on most platforms:

        * ``arrow`` or ``default`` : Default system pointer.
        * ``ibeam`` or ``text`` : Indicates text can be edited.
        * ``crosshair`` : Crosshair with hot-spot at center.
        * ``hand`` : A pointing hand.
        * ``hresize`` : Double arrows pointing horizontally.
        * ``vresize`` : Double arrows pointing vertically.
        * ``help`` : Arrow with a question mark beside it (Windows only).
        * ``no`` : 'No entry' sign or circle with diagonal bar.
        * ``size`` : Vertical and horizontal sizing.
        * ``downleft`` or ``upright`` : Double arrows pointing diagonally with
          positive slope (Windows only).
        * ``downright`` or ``upleft`` : Double arrows pointing diagonally with
          negative slope (Windows only).
        * ``lresize`` : Arrow pointing left (Mac OS X only).
        * ``rresize`` : Arrow pointing right (Mac OS X only).
        * ``uresize`` : Arrow pointing up (Mac OS X only).
        * ``dresize`` : Arrow pointing down (Mac OS X only).
        * ``wait`` : Hourglass (Windows) or watch (Mac OS X) to indicate the
           system is busy.
        * ``waitarrow`` : Hourglass beside a default pointer (Windows only).

        In cases where a cursor is not supported, the default for the system
        will be used.

        Parameters
        ----------
        cursorType : str
            Type of standard cursor to use. If not specified, `'default'` is
            used.

        Notes
        -----
        * On some platforms the 'crosshair' cursor may not be visible on uniform
          grey backgrounds.

        """
        try:
            cursor = _PYGLET_CURSORS_[cursorType]  # get cursor

            # check supported by backend, pyglet's own default is `None` too
            if cursor is None and cursorType not in ('default', 'arrow'):
                logging.warn(
                    "Cursor type name '{}', is not supported by this backend. "
                    "Setting cursor to system default.".format(cursorType))

                cursor = _PYGLET_CURSORS_['default']  # all backends define this

        except KeyError:
            logging.warn(
                "Invalid cursor type name '{}', using default.".format(
                    cursorType))

            cursor = _PYGLET_CURSORS_['default']

        cursor = self.winHandle.get_system_mouse_cursor(cursor)
        self.winHandle.set_mouse_cursor(cursor)

    # --------------------------------------------------------------------------
    # Window unit conversion
    #

    @staticmethod
    def _mouseInBufferPixels():
        """Check if pyglet reports mouse positions in framebuffer pixels,
        rather than window coordinates.

        These differ on high DPI (e.g. Retina) displays. Since pyglet 2.1,
        positions are in framebuffer pixels unless `pyglet.options.dpi_scaling`
        is 'stretch', earlier versions use window coordinates.

        Returns
        -------
        bool
            `True` if mouse positions are in framebuffer pixels.

        """
        dpiScaling = getattr(pyglet.options, 'dpi_scaling', None)
        return dpiScaling is not None and dpiScaling != 'stretch'

    def _windowToBufferCoords(self, pos):
        """Convert mouse positions reported by pyglet to OpenGL buffer
        coordinates.

        Parameters
        ----------
        pos : ArrayLike
            Position `(x, y)` reported by pyglet.

        Returns
        -------
        ndarray
            Position `(x, y)` in buffer coordinates.

        """
        # We override `_winToBufferCoords` here since Pyglet uses the OpenGL
        # window coordinate convention (origin at bottom-left), so `y` isn't
        # flipped
        pos = np.asarray(pos, dtype=np.float32)
        if self._mouseInBufferPixels():  # already in framebuffer pixels
            return pos

        return pos * self.win.getContentScaleFactor()

    def _bufferToWindowCoords(self, pos):
        """OpenGL buffer coordinates to window coordinates, as used by
        `set_mouse_position`.

        This is the inverse of `_windowToBufferCoords`, except when pyglet
        reports mouse positions in framebuffer pixels, since
        `set_mouse_position` always takes window coordinates.

        Parameters
        ----------
        pos : ArrayLike
            Position `(x, y)` in window coordinates.

        Returns
        -------
        ndarray
            Position `(x, y)` in buffer coordinates.

        """
        invScaleFactor = 1.0 / self.win.getContentScaleFactor()
        return np.asarray(pos, dtype=np.float32) * invScaleFactor

    # --------------------------------------------------------------------------
    # Mouse event handlers and utilities
    #
    @property
    def mouseVisible(self):
        """Get the visibility of the mouse cursor.

        Returns
        -------
        bool
            `True` if the mouse cursor is visible.

        """

        return self.winHandle._mouse_visible

    @mouseVisible.setter
    def mouseVisible(self, visibility):
        """Set the visibility of the mouse cursor.

        Parameters
        ----------
        visibility : bool
            If `True`, the mouse cursor is visible.

        """
        self.winHandle.set_mouse_visible(visibility)

    def setMouseVisibility(self, visibility):
        """Set the visibility of the mouse cursor.

        Parameters
        ----------
        visibility : bool
            If `True`, the mouse cursor is visible.

        """
        self.winHandle.set_mouse_visible(visibility)

    def onMouseButton(self, *args, **kwargs):
        """Event handler for any mouse button event (pressed and released).

        This is used by backends which combine both button state changes into
        a single event. Usually this would pass events to the appropriate
        `onMouseButtonPress` and `onMouseButtonRelease` events.
        """
        pass

    def _dispatchMouseButton(self, eventType, x, y, button, modifiers):
        """Tell window listeners a mouse button was pressed or released."""
        if eventType == _events.MOUSE_PRESS:
            self._buttonsHeld |= button
        else:
            self._buttonsHeld &= ~button
        if not self._listening:
            return
        self._dispatchEvent(
            eventType, winPos=(x, y), button=_PYGLET_BUTTON_NAMES_.get(button),
            buttons=_pygletButtonNames(self._buttonsHeld), modifiers=modifiers)

    def onMouseButtonPress(self, *args, **kwargs):
        """Event handler for mouse press events."""
        self._dispatchMouseButton(_events.MOUSE_PRESS, *args)
        # don't process mouse events until ready
        mouseEventHandler = mouse.Mouse.getInstance()
        if mouseEventHandler is None:
            event._onPygletMousePress(*args, **kwargs)
            return

        x, y, button, _ = args
        absTime = core.getTime()
        absPos = self._windowCoordsToPix((x, y))
        mouseEventHandler.win = self.win
        mouseEventHandler.setMouseButtonState(
            _PYGLET_MOUSE_BUTTONS_[button], True, absPos, absTime)

    def onMouseButtonRelease(self, *args, **kwargs):
        """Event handler for mouse press events."""
        self._dispatchMouseButton(_events.MOUSE_RELEASE, *args)
        # don't process mouse events until ready
        mouseEventHandler = mouse.Mouse.getInstance()
        if mouseEventHandler is None:
            event._onPygletMouseRelease(*args, **kwargs)
            return

        x, y, button, _ = args
        absTime = core.getTime()
        absPos = self._windowCoordsToPix((x, y))
        mouseEventHandler.win = self.win
        mouseEventHandler.setMouseButtonState(
            _PYGLET_MOUSE_BUTTONS_[button], False, absPos, absTime)

    def onMouseScroll(self, *args, **kwargs):
        """Event handler for mouse scroll events."""
        x, y, scroll_x, scroll_y = args
        if self._listening:
            self._dispatchEvent(
                _events.MOUSE_SCROLL, winPos=(x, y),
                scroll=(scroll_x, scroll_y),
                buttons=_pygletButtonNames(self._buttonsHeld))
        # don't process mouse events until ready
        mouseEventHandler = mouse.Mouse.getInstance()
        if mouseEventHandler is None:
            event._onPygletMouseWheel(*args, **kwargs)
            return

        # register mouse position associated with event
        absTime = core.getTime()
        absPos = self._windowCoordsToPix((x, y))
        mouseEventHandler.win = self.win
        mouseEventHandler.setMouseScrollState(
            absPos, (scroll_x, scroll_y), absTime)

    def onMouseMove(self, *args, **kwargs):
        """Event handler for mouse move events."""
        if self._listening:
            x, y, _, _ = args
            self._dispatchEvent(
                _events.MOUSE_MOTION, winPos=(x, y),
                buttons=_pygletButtonNames(self._buttonsHeld))
        self._setMouseMoved(*args, **kwargs)

    def onMouseDrag(self, x, y, dx, dy, buttons, modifiers):
        """Event handler for the mouse moving with a button held, which
        pyglet reports separately from other movement."""
        if self._listening:
            self._dispatchEvent(
                _events.MOUSE_MOTION, winPos=(x, y),
                buttons=_pygletButtonNames(buttons), modifiers=modifiers)
        self._setMouseMoved(x, y, dx, dy)

    def _setMouseMoved(self, *args, **kwargs):
        """Pass the mouse moving on to the mouse event handler."""
        # don't process mouse events until ready
        mouseEventHandler = mouse.Mouse.getInstance()
        if mouseEventHandler is None:
            event._onPygletMouseMotion(*args, **kwargs)
            return

        x, y, _, _ = args
        absTime = core.getTime()
        absPos = self._windowCoordsToPix((x, y))
        mouseEventHandler.win = self.win
        mouseEventHandler.setMouseMotionState(absPos, absTime)

    def onMouseEnter(self, *args, **kwargs):
        """Event called when the mouse enters the window."""
        self._dispatchEvent(_events.MOUSE_ENTER, winPos=args)
        # don't process mouse events until ready
        mouseEventHandler = mouse.Mouse.getInstance()
        if mouseEventHandler is None:
            return

        absTime = core.getTime()
        absPos = self._windowCoordsToPix(args)
        # check if auto focus is enabled
        if mouseEventHandler.autoFocus:
            mouseEventHandler.win = self.win

        mouseEventHandler.setMouseMotionState(absPos, absTime)

    def onMouseLeave(self, *args, **kwargs):
        """Event called when the mouse enters the window."""
        self._dispatchEvent(_events.MOUSE_LEAVE, winPos=args)
        # don't process mouse events until ready
        mouseEventHandler = mouse.Mouse.getInstance()
        if mouseEventHandler is None:
            return

        absTime = core.getTime()
        absPos = self._windowCoordsToPix(args)
        mouseEventHandler.setMouseMotionState(absPos, absTime)

        if mouseEventHandler.autoFocus:
            mouseEventHandler.win = None

    def setMouseExclusive(self, exclusive):
        """Set mouse exclusivity.

        Parameters
        ----------
        exclusive : bool
            Mouse exclusivity mode.

        """
        self.winHandle.set_exclusive_mouse(bool(exclusive))

    def getMousePos(self):
        """Get the position of the mouse on the current window.

        Returns
        -------
        ndarray
            Position `(x, y)` in window coordinates.

        """
        winX = self.winHandle._mouse_x
        winY = self.winHandle._mouse_y
        return self._windowCoordsToPix((winX, winY))

    def setMousePos(self, pos):
        """Set/move the position of the mouse on the current window.

        The cursor is moved to the nearest position the operating system
        supports, see `_nearestCursorPos`.

        Parameters
        ----------
        pos : ArrayLike
            Position `(x, y)` in PsychoPy pixel coordinates.

        """
        # whole numbers once rounded, `round` removes floating point error
        x, y = (int(round(v)) for v in
                self._pixToWindowCoords(self._nearestCursorPos(pos)))
        self.winHandle.set_mouse_position(x, y)

        # pyglet only records the cursor position on mouse events, so record it
        # here in the same coordinates for `getMousePos`
        scale = self.win.getContentScaleFactor() \
            if self._mouseInBufferPixels() else 1.0
        self.winHandle._mouse_x = int(round(x * scale))
        self.winHandle._mouse_y = int(round(y * scale))

