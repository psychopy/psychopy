#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""A class representing a window for displaying one or more stimuli"""

# Part of the PsychoPy library
# Copyright (C) 2002-2018 Jonathan Peirce (C) 2019-2025 Open Science Tools Ltd.
# Distributed under the terms of the GNU General Public License (GPL).

import ctypes
import inspect
import os
import sys
import threading
import weakref
import atexit
from itertools import product
from collections import deque

from psychopy.tools import colorspacetools as ct

from psychopy.contrib.lazy_import import lazy_import
from psychopy import colors, event
from psychopy.localization import _translate
from psychopy.tools.systemtools import getCurrentPID, registerPID
import math
# from psychopy.clock import monotonicClock

# try to find avbin (we'll overload pyglet's load_library tool and then
# add some paths
from ..colors import Color, colorSpaces
from .textbox2 import TextBox2

import psychopy.tools.opengl as GL


haveAvbin = False

# on windows try to load avbin now (other libs can interfere)
if sys.platform == 'win32':
    # make sure we also check in SysWOW64 if on 64-bit windows
    if 'C:\\Windows\\SysWOW64' not in os.environ['PATH']:
        os.environ['PATH'] += ';C:\\Windows\\SysWOW64'

    try:
        from pyglet.media import avbin
        haveAvbin = True
    except ImportError:
        haveAvbin = False
        # either avbin isn't installed or scipy.stats has been imported
        # (prevents avbin loading)
    except AttributeError:
        # avbin is not found, causing exception in pyglet 1.2??
        # (running psychopy 1.81 standalone on windows 7):
        #
        # File "C:\Program Files (x86)\PsychoPy2\lib\site-packages\
        #           pyglet\media\avbin.py", line 158, in <module>
        # av.avbin_get_version.restype = ctypes.c_int
        # AttributeError: 'NoneType' object has no attribute
        # 'avbin_get_version'
        haveAvbin = False
    except Exception:
        # WindowsError on some systems
        # AttributeError if using avbin5 from pyglet 1.2?
        haveAvbin = False

    # for pyglet 1.3
    if not haveAvbin:
        try:
            from pyglet.media.sources import avbin
            haveAvbin = True
        except ImportError:
            haveAvbin = False
        except AttributeError:
            haveAvbin = False
        except Exception:
            haveAvbin = False

import psychopy  # so we can get the __path__
from psychopy import core, platform_specific, logging, prefs, monitors, layout
import psychopy.event
from . import backends, image
from ._presentcalls import PresentCall, PresentCallScheduler
from .backends._base import closeOnInitError
from .backends._events import WindowEvent, WINDOW_CLOSE

# tools must only be imported *after* event or MovieStim breaks on win32
# (JWP has no idea why!)
from psychopy.tools.attributetools import attributeSetter, setAttribute
from psychopy.tools.arraytools import val2array
from psychopy.tools.monitorunittools import convertToPix
import psychopy.tools.viewtools as viewtools
import psychopy.tools.gltools as gltools
import psychopy.tools.mathtools as mathtools
from .text import TextStim
from .grating import GratingStim
from .helpers import setColor
from . import globalVars

try:
    from PIL import Image
except ImportError:
    import Image

import numpy

from psychopy.core import rush

reportNDroppedFrames = 5  # stop raising warning after this

from . import shaders as _shaders
try:
    from pyglet import media
    havePygletMedia = True
except Exception:
    havePygletMedia = False

# lazy_import puts pygame into the namespace but delays import until needed
lazy_import(globals(), "import pygame")

DEBUG = False
IOHUB_ACTIVE = False
IDENTITY_MATRIX4 = numpy.identity(4, dtype=numpy.float32)  # 4x4 identity matrix to copy

# values for `Window.depthFunc`
_DEPTH_FUNCS = {
    'never': GL.GL_NEVER, 'less': GL.GL_LESS,
    'equal': GL.GL_EQUAL, 'lequal': GL.GL_LEQUAL,
    'greater': GL.GL_GREATER, 'notequal': GL.GL_NOTEQUAL,
    'gequal': GL.GL_GEQUAL, 'always': GL.GL_ALWAYS}

# File extensions `Window.saveMovieFrames()` encodes with a `MovieWriter` from
# `psychopy.tools.movietools`. Anything else is written by Pillow, either as an
# animated GIF or as one image file per captured frame.
MOVIE_FILE_EXTENSIONS = ('.mp4', '.mov', '.mpg', '.mpeg', '.avi', '.mkv')

# OpenCV, looked up once by `_getOpenCV()` and kept here. `False` means it has
# been looked for and is not installed, which is remembered so that a failed
# import is not retried on every frame.
_cv2 = None


def _getOpenCV():
    """Get the OpenCV module, if it is installed.

    OpenCV converts whole images far faster than Numpy can, so it is used where
    it is available. It is a core dependency, but PsychoPy runs without it, so
    callers take the Numpy path when this gives back `None`.

    Returns
    -------
    module or None
        The `cv2` module, or `None` if it is not installed.

    """
    global _cv2

    if _cv2 is None:
        try:
            import cv2
            _cv2 = cv2
        except ImportError:
            # remembered so that the import, which searches the whole path
            # before it fails, is not retried by a per-frame caller
            _cv2 = False

    return _cv2 or None


def _rgbToLuminance(colorData):
    """Convert an array of 8-bit RGB(A) pixels to 8-bit luminance.

    Uses the ITU-R BT.601 luma coefficients, which weight the channels by how
    much each contributes to perceived brightness.

    Parameters
    ----------
    colorData : numpy.ndarray
        Pixels as an 8-bit array of shape `(height, width, 3)` or
        `(height, width, 4)`, with channels in RGB(A) order. Any alpha channel
        is ignored, since it says nothing about how bright a pixel looks.

    Returns
    -------
    numpy.ndarray
        Luminance as an 8-bit array of shape `(height, width)`.

    """
    cv2 = _getOpenCV()

    if cv2 is not None:
        # OpenCV needs the rows laid out end to end, which a sliced-down view
        # of a larger image is not
        colorData = numpy.ascontiguousarray(colorData)

        return cv2.cvtColor(
            colorData,
            cv2.COLOR_RGBA2GRAY if colorData.shape[2] == 4
            else cv2.COLOR_RGB2GRAY)

    # Fallback, weighting the channels in integers rather than floats: the
    # obvious `numpy.dot()` against float coefficients promotes the whole image
    # to float64 and costs an order of magnitude more time and memory than the
    # read which produced it. The weights are the BT.601 coefficients scaled by
    # 256 (and so summing to it), and 128 is added before the shift to round to
    # nearest rather than truncate. The largest total is 255 * 256 + 128, which
    # a 16-bit accumulator holds.
    rgb = colorData[:, :, :3].astype(numpy.uint16)
    lum = rgb[:, :, 0] * 77 + rgb[:, :, 1] * 150 + rgb[:, :, 2] * 29

    return ((lum + 128) >> 8).astype(numpy.uint8)


class OpenWinList(list):
    """Class to keep keep track of windows that have been opened.

    Uses a list of weak references so that we don't stop the window
    being deleted.

    """
    def append(self, item):
        list.append(self, weakref.ref(item))

    def remove(self, item):
        """Remove a window from the list, also purging any dead references.

        Does not raise if `item` is not present.

        """
        # build the survivors then slice-assign, removing in-place while
        # iterating skips entries
        keep = []
        for ref in self:
            obj = ref()
            if obj is None or obj is item:
                continue
            keep.append(ref)

        self[:] = keep

    def getOpen(self):
        """Get the windows which are still open, skipping any which have been
        closed or deleted.

        Returns
        -------
        list of :class:`~psychopy.visual.Window`
            Open windows, in the order they were opened.

        """
        wins = (ref() for ref in self)
        return [win for win in wins if win is not None and not win._closed]


openWindows = core.openWindows = OpenWinList()  # core needs this for wait()


class Window():
    """Used to set up a context in which to draw objects,
    using either `pyglet <http://www.pyglet.org>`_,
    `pygame <http://www.pygame.org>`_, or `glfw <https://www.glfw.org>`_.

    The pyglet backend allows multiple windows to be created, allows the user
    to specify which screen to use (if more than one is available, duh!) and
    allows movies to be rendered.

    The GLFW backend is a new addition which provides most of the same features
    as pyglet, but provides greater flexibility for complex display
    configurations.

    Pygame may still work for you but it's officially deprecated in this
    project (we won't be fixing pygame-specific bugs).

    """
    USE_LEGACY_GL = GL.USE_LEGACY_GL
    # framebuffer the multisampled `frameBuffer` is resolved into, if there is
    # one, see `_setupFrameBuffer()`
    _frameBufferResolve = None

    @closeOnInitError
    def __init__(self,
                 size=(800, 600),
                 pos=None,
                 color=(0, 0, 0),
                 colorSpace='rgb',
                 backgroundImage=None,
                 backgroundFit="cover",
                 rgb=None,
                 dkl=None,
                 lms=None,
                 fullscr=None,
                 allowGUI=None,
                 monitor=None,
                 bitsMode=None,
                 winType=None,
                 units=None,
                 gamma=None,
                 blendMode='avg',
                 screen=0,
                 viewScale=None,
                 viewPos=None,
                 viewOri=0.0,
                 waitBlanking=True,
                 allowStencil=False,
                 multiSample=False,
                 numSamples=2,
                 stereo=False,
                 name='window1',
                 title="PsychoPy",
                 checkTiming=True,
                 useFBO=False,
                 useRetina=True,
                 autoLog=True,
                 gammaErrorPolicy='raise',
                 bpc=(8, 8, 8),
                 depthBits=8,
                 stencilBits=8,
                 backendConf=None,
                 infoMsg=None,
                 outOfGamut='noise',
                 flipTimestamps='software'):
        """
        These attributes can only be set at initialization. See further down
        for a list of attributes which can be changed after initialization
        of the Window, e.g. color, colorSpace, gamma etc.

        Parameters
        ----------
        size : array-like of int
            Size of the window in pixels [x, y].
        pos : array-like of int
            Location of the top-left corner of the window on the screen [x, y].
        color : array-like of float
            Color of background as [r, g, b] list or single value. Each gun can
            take values between -1.0 and 1.0.
        fullscr : bool or None
            Create a window in 'full-screen' mode. Better timing can be achieved
            in full-screen mode.
        allowGUI : bool or None
            If set to False, window will be drawn with no frame and no buttons
            to close etc., use `None` for value from preferences.
        winType : str or None
            Set the window type or back-end to use. If `None` then PsychoPy will
            revert to user/site preferences.
        monitor : :class:`~psychopy.monitors.Monitor` or None
            The monitor to be used during the experiment. If `None` a default
            monitor profile will be used.
        units : str or None
            Defines the default units of stimuli drawn in the window (can be
            overridden by each stimulus). Values can be *None*, 'height' (of the
            window), 'norm' (normalised), 'deg', 'cm', 'pix'. See :ref:`units`
            for explanation of options.
        blendMode : str
            How the colors of stimuli are combined with what has already been
            drawn to the window. Either 'avg' (default) or 'add':

            * 'avg' - Each stimulus is blended with what is behind it,
              weighted by the stimulus' opacity (i.e., an opaque stimulus
              replaces what is behind it).
            * 'add' - The (signed) color of each stimulus, scaled by its
              opacity, is added to what is behind it. For example, drawing two
              overlapping stimuli of color 0.5 on a background of 0.0 yields
              1.0 where they overlap, and negative colors darken whatever they
              are drawn over. This requires ``useFBO=True``, otherwise a
              warning is logged and 'avg' is used instead. How pixels that end
              up outside the displayable range are shown is set by
              `outOfGamut`.

            Can be changed after the window is created by setting
            :py:attr:`~Window.blendMode`. See :ref:`blendMode` for more
            details.
        outOfGamut : str
            How pixels whose color is outside the displayable range are shown
            when ``useFBO=True``, either 'noise' (default) or 'clip'. With
            'noise', pixels which are too high are shown as red noise and those
            too low as blue noise, making it obvious that the stimuli requested
            cannot be displayed as specified. With 'clip', each channel of the
            pixel is clipped to the nearest displayable value instead. Has no
            effect if `useFBO` is `False`, since colors are always clipped in
            that case. Can be changed after the window is created by setting
            :py:attr:`~Window.outOfGamut`.
        screen : int
            Specifies the physical screen that stimuli will appear on ('pyglet'
            and 'glfw' `winType` only). Values can be >0 if more than one screen
            is present.
        viewScale : array-like of float or None
            Scaling factors [x, y] to apply custom scaling to the current units
            of the :class:`~psychopy.visual.Window` instance.
        viewPos : array-like of float or None
            If not `None`, redefines the origin within the window, in the units
            of the window. Values outside the borders will be clamped to lie on
            the border.
        viewOri : float
            A single value determining the orientation of the view in degrees.
        waitBlanking : bool or None
            After a call to :py:attr:`~Window.flip()` should we wait for the
            blank before the script continues.
        bitsMode : bool
            DEPRECATED in 1.80.02. Use BitsSharp class from pycrsltd
            instead.
        checkTiming : bool
            Whether to calculate frame duration on initialization. Estimated
            duration is saved in :py:attr:`~Window.monitorFramePeriod`. The
            message displayed on the screen can be set with the `infoMsg`
            argument.
        allowStencil : bool
            When set to `True`, this allows operations that use the OpenGL
            stencil buffer (notably, allowing the
            :class:`~psychopy.visual.Aperture` to be used).
        multiSample : bool
            If `True` and your graphics driver supports multisample buffers,
            multiple color samples will be taken per-pixel, providing an
            anti-aliased image through spatial filtering. This setting cannot
            be changed after opening a window. Only works with 'pyglet' and
            'glfw' `winTypes`. With ``useFBO=True``, the FBO is multisampled
            too, if the graphics driver supports multisampling floating point
            buffers (otherwise a warning is logged and stimuli drawn to the FBO
            are not anti-aliased).
        numSamples : int
            A single value specifying the number of samples per pixel if
            multisample is enabled. The higher the number, the better the
            image quality, but can delay frame flipping. The largest number of
            samples is determined by ``GL_MAX_SAMPLES``, usually 16 or 32 on
            newer hardware, will crash if number is invalid.
        stereo : bool
            If `True` and your graphics card supports quad buffers then
            this will be enabled. You can switch between left and right-eye
            scenes for drawing operations using
            :py:attr:`~psychopy.visual.Window.setBuffer()`.
        title : str
            Name of the Window according to your Operating System. This is
            the text which appears on the title sash.
        useFBO : bool
            If `True`, stimuli are drawn to an off-screen framebuffer object
            (FBO) with floating point color precision instead of directly to
            the back buffer. The FBO is then copied to the back buffer when
            :py:attr:`~Window.flip()` is called. Since colors in the FBO are
            not clipped to the displayable range while drawing, intermediate
            results can go out of range and back again, which is required for
            ``blendMode='add'``. When copied to the back buffer, any pixels
            still out of range are shown as noise or clipped, depending on
            `outOfGamut`. Requires a graphics driver supporting floating point
            framebuffers, otherwise a warning is logged and the window is
            created with `useFBO` set to `False`. Note that reading the 'back'
            buffer (e.g., with :py:attr:`~Window.getMovieFrame()`) returns the
            contents of the FBO before it is copied to the back buffer. Default
            is `False`.
        useRetina : bool
            In PsychoPy >1.85.3 this should always be `True` as pyglet
            (or Apple) no longer allows us to create a non-retina display.
            NB when you use Retina display the initial win size
            request will be in the larger pixels but subsequent use of
            ``units='pix'`` should refer to the tiny Retina pixels. Window.size
            will give the actual size of the screen in Retina pixels.
        gammaErrorPolicy: str
            If `raise`, an error is raised if the gamma table is unable to be
            retrieved or set. If `warn`, a warning is raised instead. If
            `ignore`, neither an error nor a warning are raised.
        bpc : array_like or int
            Bits per color (BPC) for the back buffer as a tuple to specify
            bit depths for each color channel separately (red, green, blue), or
            a single value to set all of them to the same value. Valid values
            depend on the output color depth of the display (screen) the window
            is set to use and the system graphics configuration. By default, it
            is assumed the display has 8-bits per color (8, 8, 8). Behaviour may
            be undefined for non-fullscreen windows, or if multiple screens are
            attached with varying color output depths.
        depthBits : int
            Back buffer depth bits. Default is 8, but can be set higher (eg. 24)
            if drawing 3D stimuli to minimize artifacts such a 'Z-fighting'.
        stencilBits : int
            Back buffer stencil bits. Default is 8.
        backendConf : dict or None
            Additional options to pass to the backend specified by `winType`.
            Each backend may provide unique functionality which may not be
            available across all of them. This allows you to pass special
            configuration options to a specific backend to configure the
            feature.
        infoMsg : str or None
            Message to display during frame rate measurement (i.e., when
            ``checkTiming=True``). Default is None, which means that a default
            message is displayed. If you want to hide the message, pass an
            empty string.
        flipTimestamps : str
            Where the time of each flip comes from. 'software' (default) reads
            the clock once the flip has returned. 'auto' uses the time the
            operating system reports the frame being presented at, where the
            window's backend can get one (see `flipTimestampSource`), falling
            back to 'software' for any flip without a usable one.

        Notes
        -----
        * Some parameters (e.g. units) can now be given default values in the
          user/site preferences and these will be used if `None` is given here.
          If you do specify a value here it will take precedence over
          preferences.

        Attributes
        ----------
        size : array-like (float)
            Dimensions of the window's drawing area/buffer in pixels [w, h].
        monitorFramePeriod : float
            Refresh rate of the display if ``checkTiming=True`` on window
            instantiation.

        """
        # what local vars are defined (these are the init params) for use by
        # __repr__
        self._initParams = dir()
        self._closed = False
        # the thread the window's OpenGL context is made on, and calls made
        # from other threads to run on it, see `_callOnGLThread`
        self._glThread = threading.current_thread()
        self._glThreadCalls = deque()
        # weak references to the functions given each input event, see
        # `addEventListener` (made before the backend, which can send events)
        self._eventListeners = []
        self.backend = None  # this will be set later
        for unecess in ['self', 'checkTiming', 'rgb', 'dkl', ]:
            self._initParams.remove(unecess)

        # Check autoLog value
        if autoLog not in (True, False):
            raise ValueError(
                'autoLog must be either True or False for visual.Window')

        self.autoLog = False  # to suppress log msg during init
        self.name = name
        self.clientSize = numpy.array(size, int)  # size of window, not buffer
        # size of the window when restored (not fullscreen)
        self._windowedSize = self.clientSize.copy()

        self.pos = pos
        # this will get overridden once the window is created
        self.winHandle = None
        self.useFBO = useFBO
        # `useFBO` is set to False if an FBO turns out not to be supported
        self._requestedFBO = useFBO
        self.useRetina = useRetina and sys.platform == 'darwin'

        if gammaErrorPolicy not in ['raise', 'warn', 'ignore']:
            raise ValueError('Unexpected `gammaErrorPolicy`')
        self.gammaErrorPolicy = gammaErrorPolicy

        self._toLog = []
        self._toCall = []
        # calls to make when the next frame is presented, see `callOnPresent`,
        # and those of the last frame flipped, to check once they've been made
        self._presentCalls = []
        self._presentCallsFlipped = []
        self._presentScheduler = None  # started once the window is open
        self.nEarlyPresentCalls = 0
        # time from the reported presentation of a frame to it being on screen
        # (e.g. the response time of the display), see `presentationLatency`
        self.presentationLatency = 0.0
        # settings for the monitor: local settings (if available) override
        # monitor
        # if we have a monitors.Monitor object (psychopy 0.54 onwards)
        # convert to a Monitor object
        if not monitor:
            self.monitor = monitors.Monitor('__blank__', autoLog=autoLog)
        elif isinstance(monitor, str):
            self.monitor = monitors.Monitor(monitor, autoLog=autoLog)
        elif hasattr(monitor, 'keys'):
            # convert into a monitor object
            self.monitor = monitors.Monitor('temp', currentCalib=monitor,
                                            verbose=False, autoLog=autoLog)
        else:
            self.monitor = monitor

        # Register lms and dkl conversion matrices for colorspacetools to grab if it wants
        # ARW 020825
        try:
            lms_mat = self.monitor.getLMS_RGB()
        except Exception:
            lms_mat = None
        try:
            dkl_mat = self.monitor.getDKL_RGB()
        except Exception:
            dkl_mat = None

        ct._register_active_cone_matrices(lms_mat, dkl_mat)
        # otherwise monitor will just be a dict
        self.scrWidthCM = self.monitor.getWidth()
        self.scrDistCM = self.monitor.getDistance()

        scrSize = self.monitor.getSizePix()
        if scrSize is None:
            self.scrWidthPIX = None
        else:
            self.scrWidthPIX = scrSize[0]

        # if fullscreen not specified, get from prefs
        if fullscr is None:
            fullscr = prefs.general['fullscr']
        self._isFullScr = fullscr

        self.units = units

        if allowGUI is None:
            allowGUI = prefs.general['allowGUI']
        self.allowGUI = allowGUI

        self.screen = screen
        self.stereo = stereo  # use quad buffer if requested (and if possible)

        # enable multisampling
        self.multiSample = multiSample
        self.numSamples = numSamples

        # load color conversion matrices
        self.dkl_rgb = self.monitor.getDKL_RGB()
        self.lms_rgb = self.monitor.getLMS_RGB()

        # set screen color
        self.__dict__['colorSpace'] = colorSpace
        if rgb is not None:
            logging.warning("Use of rgb arguments to stimuli are deprecated. "
                            "Please use color and colorSpace args instead")
            color = rgb
            colorSpace = 'rgb'
        elif dkl is not None:
            logging.warning("Use of dkl arguments to stimuli are deprecated. "
                            "Please use color and colorSpace args instead")
            color = dkl
            colorSpace = 'dkl'
        elif lms is not None:
            logging.warning("Use of lms arguments to stimuli are deprecated. "
                            "Please use color and colorSpace args instead")
            color = lms
            colorSpace = 'lms'
        self.setColor(color, colorSpace=colorSpace, log=False)

        self.allowStencil = allowStencil
        # check whether FBOs are supported
        if blendMode == 'add' and not self.useFBO:
            logging.warning('User requested a blendmode of "add" but '
                            'window requires useFBO=True')
            # resort to the simpler blending without float rendering
            self.__dict__['blendMode'] = 'avg'
        else:
            self.__dict__['blendMode'] = blendMode
            # then set up gl context and then call self.setBlendMode
        self.outOfGamut = outOfGamut

        # Only one kind of `winType` can be used at a time, so new windows must
        # use the same `winType` as those already open. Another `winType` can
        # be used once all windows are closed.
        activeWindows = openWindows.getOpen()
        activeWinType = activeWindows[0].winType if activeWindows else None

        if winType is None:  # use the open windows' type, or the default
            winType = activeWinType or "pyglet"
        elif activeWinType is not None and winType != activeWinType:
            raise ValueError(
                "Cannot open a window with `winType='{}'` while windows with "
                "`winType='{}'` are open. Only one `winType` can be used at a "
                "time, close all open windows first.".format(
                    winType, activeWinType))
        self.winType = winType

        # backend specific options are passed as a dictionary
        backendConf = backendConf if backendConf is not None else {}

        # Enable context sharing with the first open window. The context to
        # share is passed as an option to `backendConf`.
        if activeWindows:
            # Allow for context sharing, only used by the GLFW backend, Pyglet
            # uses `shadow_window` by default here so we don't need to worry
            # about it.
            backendConf['share'] = activeWindows[0]

        if not isinstance(backendConf, dict):  # type check on options
            raise TypeError(
                'Object passed to `backendConf` must be type `dict`.')

        # augment settings with dedicated attributes
        backendConf['bpc'] = bpc
        backendConf['depthBits'] = depthBits
        backendConf['stencilBits'] = stencilBits

        # check the view transform parameters before the backend creates the
        # native window, so an invalid combination doesn't leave one open
        if viewPos is not None and self.units is None:
            raise ValueError('You must define the window units to use viewPos')
        if float(viewOri) != 0. and viewPos is not None:
            msg = "Window: viewPos & viewOri are currently incompatible"
            raise NotImplementedError(msg)

        # get the backend, pass the options to it
        self.backend = backends.getBackend(win=self, backendConf=backendConf)

        self.winHandle = self.backend.winHandle
        global GL
        GL = self.backend.GL

        # if there's a keyboard, attach keypresses from this window to it
        from psychopy.hardware.keyboard import KeyboardDevice
        if hasattr(KeyboardDevice._instance, "attachWindow"):
            KeyboardDevice._instance.attachWindow(self.backend.winHandle)

        # check whether shaders are supported
        # also will need to check for ARB_float extension,
        # but that should be done after context is created
        self._haveShaders = self.backend.shadersSupported

        self._setupGL()

        self.blendMode = self.blendMode

        # now that we have a window handle, set title
        self.title = title

        # scaling factor for HiDPI displays, `None` until initialized (this is
        # done before `viewPos` is set, since converting it to framebuffer
        # pixels needs the scaling factor)
        self._contentScaleFactor = None

        # parameters for transforming the overall view
        self.viewScale = val2array(viewScale)
        self.viewPos = val2array(viewPos, withScalar=False)
        self.viewOri = float(viewOri)

        # Code to allow iohub to know id of any psychopy windows created
        # so kb and mouse event filtering by window id can be supported.
        #
        # If an iohubConnection is active, give this window os handle to
        # to the ioHub server. If windows were already created before the
        # iohub was active, also send them to iohub.
        #
        if IOHUB_ACTIVE:
            from psychopy.iohub.client import ioHubConnection as ioconn
            if ioconn.ACTIVE_CONNECTION:
                from psychopy.iohub.client import windowInfoDict
                win_infos = []
                win_handles = []
                for w in openWindows:
                    winfo = windowInfoDict(w())
                    win_infos.append(winfo)
                    win_handles.append(w()._hw_handle)

                if self._hw_handle not in win_handles:
                    winfo = windowInfoDict(self)
                    win_infos.append(winfo)
                    win_handles.append(self._hw_handle)
                ioconn.ACTIVE_CONNECTION.registerWindowHandles(*win_infos)
                self.backend.onMoveCallback = ioconn.ACTIVE_CONNECTION.updateWindowPos

        # near and far clipping planes
        self._nearClip = 0.1
        self._farClip = 100.0

        # 3D rendering related attributes
        self.frontFace = 'ccw'
        self.depthFunc = 'less'
        self.depthMask = False
        self.cullFace = False
        self.cullFaceMode = 'back'
        self.draw3d = False

        # gl viewport and scissor
        self._viewport = self._scissor = None  # set later

        self._fboVerts = numpy.ascontiguousarray(
            [[-1, -1], [-1, 1], [1, 1], [1, -1]], dtype=numpy.float32)
        self._fboTexCoords = numpy.ascontiguousarray(
            [[0, 0], [0, 1], [1, 1], [1, 0]], dtype=numpy.float32)

        # scene light sources
        self._lights = []
        self._useLights = False
        self._nLights = 0
        self._ambientLight = numpy.array([0.0, 0.0, 0.0, 1.0],
                                         dtype=numpy.float32)

        # stereo rendering settings, set later by the user
        self._eyeOffset = 0.0
        self._convergeOffset = 0.0

        # gamma
        self.bits = None  # this may change in a few lines time!
        self.__dict__['gamma'] = gamma
        self._setupGamma(gamma)

        # setup bits++ if needed. NB The new preferred method is for this
        # to be handled by the bits class instead. (we pass the Window to
        # bits not passing bits to the window)
        if bitsMode is not None:
            logging.warn("Use of Window(bitsMode=******) is deprecated. See "
                         "the Coder>Demos>Hardware demo for new methods")
            self.bitsMode = bitsMode  # could be [None, 'fast', 'slow']
            logging.warn("calling Window(...,bitsMode='fast') is deprecated."
                         " XXX provide further info")
            from psychopy.hardware.crs.bits import BitsPlusPlus
            self.bits = self.interface = BitsPlusPlus(self)
            self.haveBits = True
            if (hasattr(self.monitor, 'linearizeLums') or
                    hasattr(self.monitor, 'lineariseLums')):
                # rather than a gamma value we could use bits++ and provide a
                # complete linearised lookup table using
                # monitor.linearizeLums(lumLevels)
                self.__dict__['gamma'] = None

        self.frameClock = core.Clock()  # from psycho/core
        self.frames = 0  # frames since last fps calc
        self.movieFrames = []  # list of captured frames (Image objects)
        # last region `_getPixels()` warned about having to crop, so that a
        # caller reading the same region every frame is not warned every frame
        self._lastPixelRectWarning = None

        self.recordFrameIntervals = False
        # Be able to omit the long timegap that follows each time turn it off
        self.recordFrameIntervalsJustTurnedOn = False
        self.nDroppedFrames = 0
        self.frameIntervals = []
        self._frameTimes = deque(maxlen=1000)  # 1000 keeps overhead low

        self._toDraw = []
        self._heldDraw = []
        self._toDrawDepths = []
        self._eventDispatchers = []

        # dict of stimulus:validator pairs
        self.validators = {}

        self.lastFrameT = core.getTime()
        self.waitBlanking = waitBlanking
        if flipTimestamps not in ('software', 'auto'):
            raise ValueError(
                "Window `flipTimestamps` must be 'software' or 'auto', not "
                "{!r}".format(flipTimestamps))
        self.flipTimestamps = flipTimestamps
        # where the time of the last flip came from, see `lastFlipTimeSource`
        self._lastFlipTimeSource = None
        # whether a reported flip time has been rejected, to warn just once
        # (not while measuring the refresh rate, see below)
        self._warnedFlipTimestamp = False
        if flipTimestamps == 'auto':
            logging.info(
                "Window flip times come from: {}".format(
                    self.backend.flipTimestampSource or
                    "software (no source of presentation times for this "
                    "backend and platform)"))

        # set the swap interval if using GLFW
        if self.winType == 'glfw':
            self.backend.setSwapInterval(int(waitBlanking))

        # Start the thread which makes calls on presentation (see
        # `callOnPresent`) now, rather than on the frame of the first call, as
        # starting a thread can hold up the next flip by a couple of refreshes.
        # It waits without using the CPU until it's given calls.
        self._presentScheduler = PresentCallScheduler()
        self._presentScheduler.start()

        self.refreshThreshold = 1.0  # initial val needed by flip()

        # the aperture whose mask is in the stencil buffer, as a weakref (see
        # `Aperture._drawMask`)
        self._stencilMask = None
        # store editable stimuli
        self._editableChildren = []
        self._currentEditableRef = None
        # editables drawn since the last flip, and those on screen (drawn
        # before it), as weakrefs in the order they were drawn (see `flip`)
        self._editablesDrawn = []
        self._editablesOnScreen = []
        # those of the editables on screen which are autoDrawn
        self._editablesAutoDrawn = []
        # store draggable stimuli
        self.currentDraggable = None

        # splash screen
        self._splashTextbox = None  # created on first use
        self._showSplash = False
        self.resetViewport()  # set viewport to full window size

        # Transformation matrices. These buffers are allocated once and always
        # written to in-place, never rebound. That keeps them contiguous and
        # `float32` (which the GL calls in `applyEyeTransform` require) and
        # allows the pointers below to stay valid for the life of the window.
        self._projectionMatrix = numpy.identity(4, dtype=numpy.float32)
        self._viewMatrix = numpy.identity(4, dtype=numpy.float32)
        # the view matrix scaled for drawing in pixels, see `_getPixViewMatrix`
        self._pixScaleMatrix = numpy.identity(4, dtype=numpy.float32)
        self._pixViewMatrix = numpy.identity(4, dtype=numpy.float32)

        # Pointers handed to the GL matrix calls. Deriving these on every call
        # is a measurable cost in the draw loop, so cache them here along with
        # the buffer each was derived from (see `_updateMatrixPointers`).
        self._projectionMatrixPtrSrc = self._projectionMatrix
        self._viewMatrixPtrSrc = self._viewMatrix
        self._projectionMatrixPtr = self._projectionMatrix.ctypes.data_as(
            ctypes.POINTER(ctypes.c_float))
        self._viewMatrixPtr = self._viewMatrix.ctypes.data_as(
            ctypes.POINTER(ctypes.c_float))

        # These flag whether the stored matrices still hold the defaults for
        # the current window settings. Anything that writes a non-default
        # matrix (or changes a setting the default is derived from) must set
        # them so `setDefaultView` knows to recompute.
        self._projectionMatrixNeedsUpdate = True
        self._viewMatrixNeedsUpdate = True

        self.setDefaultView()  # initialize view/proj matrix

        # piloting indicator
        self._pilotingIndicator = None
        self._showPilotingIndicator = False

        # over several frames with no drawing
        self._monitorFrameRate = None
        # for testing when to stop drawing a stim:
        self.monitorFramePeriod = 0.0
        if checkTiming:
            # The first flips can return before their frames are presented
            # (e.g. while the driver lets swaps queue up), so a presentation
            # time can't be used for them. That's not worth warning of.
            warned = self._warnedFlipTimestamp
            self._warnedFlipTimestamp = True
            self._monitorFrameRate = self.getActualFrameRate(infoMsg=infoMsg)
            self._warnedFlipTimestamp = warned

        if self._monitorFrameRate is not None:
            self.monitorFramePeriod = 1.0 / self._monitorFrameRate
        else:
            self.monitorFramePeriod = 1.0 / 60  # assume a flat panel?
        self.refreshThreshold = self.monitorFramePeriod * 1.2
        openWindows.append(self)

        self.autoLog = autoLog
        if self.autoLog and logging.isEnabledFor(logging.EXP):
            logging.exp("Created %s = %s" % (self.name, str(self)))

        # Make sure this window's close method is called when exiting, even in
        # the event of an error we should be able to restore the original gamma
        # table. Note that a reference to this window object will live in this
        # function, preventing it from being garbage collected.
        def close_on_exit():
            if self._closed is False:
                self.close()

        atexit.register(close_on_exit)

        self._mouse = event.Mouse(win=self)
        self.backgroundImage = backgroundImage
        self.backgroundFit = backgroundFit
        if hasattr(self.backgroundImage, "draw"):
            self.backgroundImage.draw()

    def _closeAfterFailedInit(self):
        """Close the window after `__init__` has raised partway through, so
        that its native window isn't left open (see `closeOnInitError`).

        If the backend wasn't created, there's nothing to close here; a backend
        which fails partway closes its own native window.
        """
        if getattr(self, 'backend', None) is None:
            return

        self.close()

    def __del__(self):
        if self._closed is False:
            self.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if not self._closed:
            self.close()

    def __str__(self):
        className = 'Window'
        paramStrings = []
        for param in self._initParams:
            if hasattr(self, param):
                paramStrings.append("%s=%s" %
                                    (param, repr(getattr(self, param))))
            else:
                paramStrings.append("%s=UNKNOWN" % (param))
        # paramStrings = ["%s=%s" %(param, getattr(self, param))
        #                 for param in self._initParams]
        params = ", ".join(paramStrings)
        s = "%s(%s)" % (className, params)
        return s

    @attributeSetter
    def title(self, value):
        self.__dict__['title'] = value
        if hasattr(self.winHandle, "set_caption"):
            # Pyglet backend
            self.winHandle.set_caption(value)
        elif hasattr(self.winHandle, "SetWindowTitle"):
            # GLFW backend
            self.winHandle.SetWindowTitle(value)
        else:
            # Unknown backend
            logging.warning(f"Cannot set Window title in backend {self.winType}")

    @attributeSetter
    def units(self, value):
        """*None*, 'height' (of the window), 'norm', 'deg', 'cm', 'pix'
        Defines the default units of stimuli initialized in the window.
        I.e. if you change units, already initialized stimuli won't change
        their units.

        Can be overridden by each stimulus, if units is specified on
        initialization.

        See :ref:`units` for explanation of options.

        Changing units does not move the view either, so if
        :py:attr:`~Window.viewPos` is set it is given in the new units.

        """
        if value is None:
            value = prefs.general['units']
        oldUnits = self.__dict__.get('units')
        self.__dict__['units'] = value

        # leave the view where it is, giving its position in the new units
        viewPos = self.__dict__.get('viewPos')
        if viewPos is not None and oldUnits not in (None, value):
            try:
                self.__dict__['viewPos'] = getattr(
                    layout.Position(viewPos, oldUnits, self), value)
            except Exception as err:
                logging.warning(
                    "Window: the view has not moved, but its position could "
                    "not be given in '{}' units ({}), so `viewPos` is still "
                    "{} in '{}' units.".format(value, err, viewPos, oldUnits))

    def setUnits(self, value, log=True):
        setAttribute(self, 'units', value, log=log)

    @attributeSetter
    def viewPos(self, value):
        """The origin of the window onto which stimulus-objects are drawn.

        The value should be given in the units defined for the window. NB:
        Never change a single component (x or y) of the origin, instead replace
        the viewPos-attribute in one shot, e.g.::

            win.viewPos = [new_xval, new_yval]  # This is the way to do it
            win.viewPos[0] = new_xval  # DO NOT DO THIS! Errors will result.

        """
        if value is not None:
            # kept as an array, as `__init__` does, whatever it was given as
            # (`list` first, since a generator would otherwise be stored after
            # being used up)
            value = val2array(list(value), withScalar=False)
        self.__dict__['viewPos'] = value
        if value is not None:
            # let setter take care of normalisation
            setattr(self, '_viewPosNorm', value)

    @attributeSetter
    def _viewPosNorm(self, value):
        """Normalised value of viewPos, hidden from user view."""
        # first convert to framebuffer pixels, then normalise to window units
        # ('pix' units are bigger than framebuffer pixels on high DPI displays)
        viewPos_pix = self._windowUnitsToBufferPix(list(value))
        viewPos_norm = viewPos_pix / (self.size / 2.0)
        # Clip to +/- 1; should going out-of-window raise an exception?
        viewPos_norm = numpy.clip(viewPos_norm, a_min=-1., a_max=1.)
        self._viewMatrixNeedsUpdate = True
        self.__dict__['_viewPosNorm'] = viewPos_norm

    def setViewPos(self, value, log=True):
        setAttribute(self, 'viewPos', value, log=log)

    @attributeSetter
    def viewOri(self, value):
        """Set the rotation of the view in degrees.

        The rotation is applied around the origin of the window, which is
        defined by the viewPos attribute. The rotation is applied after scaling
        but before translation.

        """
        self.__dict__['viewOri'] = value
        self._viewMatrixNeedsUpdate = True

    def setViewOri(self, value, log=True):
        setAttribute(self, 'viewOri', value, log=log)

    @attributeSetter
    def viewScale(self, value):
        """Set the scale factors for the view.

        The scaling is applied around the origin of the window, which is defined
        by the viewPos attribute. The scaling is applied before translation and
        rotation.

        """
        self.__dict__['viewScale'] = value
        self._viewMatrixNeedsUpdate = True

    def setViewScale(self, value, log=True):
        setAttribute(self, 'viewScale', value, log=log)

    def _updateDefaultViewMatrix(self, forceUpdate=False):
        """Update the default orthographic view matrix based on the current 
        window settings.

        Parameters
        ----------
        forceUpdate : bool
            If `True`, the view matrix will be updated even if it is not
            marked as needing an update.

        """
        if not (self._viewMatrixNeedsUpdate or forceUpdate):
            return

        if self.viewScale is None:
            sx, sy = 1.0, 1.0
        else:
            sx, sy = self.viewScale

        if self.viewPos is None:
            tx, ty = 0.0, 0.0
        else:
            # The default projection is the identity matrix, so the visible
            # extent of the window is -1 to +1 no matter what `units` is set
            # to. The translation therefore has to be in normalised units,
            # which is what `_viewPosNorm` holds.
            tx, ty = self._viewPosNorm

            # Scaling is applied to the view ahead of the translation, so a
            # mirrored axis reverses the direction the view is offset in.
            tx = -tx if sx < 0 else tx
            ty = -ty if sy < 0 else ty

        if self.viewOri is None:
            viewOri = 0.0
        else:
            viewOri = self.viewOri
            # Likewise, mirroring exactly one axis reverses the direction of
            # rotation.
            if sx * sy < 0:
                viewOri = -viewOri

        # the TSR product written out directly
        c = math.cos(math.radians(viewOri))
        s = math.sin(math.radians(viewOri))

        self._viewMatrix[:, :] = IDENTITY_MATRIX4  # clear any previous view
        self._viewMatrix[0, 0] = sx * c
        self._viewMatrix[0, 1] = sx * s
        self._viewMatrix[1, 0] = -sy * s
        self._viewMatrix[1, 1] = sy * c
        self._viewMatrix[0, 3] = tx
        self._viewMatrix[1, 3] = ty

        self._viewMatrixNeedsUpdate = False

    def _updateDefaultProjectionMatrix(self, forceUpdate=False):
        """Update the default projection matrix based on the current window 
        settings.

        Parameters
        ----------
        forceUpdate : bool
            If `True`, the projection matrix will be updated even if it is not
            marked as needing an update.

        """
        if not (self._projectionMatrixNeedsUpdate or forceUpdate):
            return

        # widthOver2 = self.size[0] / 2.0
        # heightOver2 = self.size[1] / 2.0
        # self._projectionMatrix[:, :] = viewtools.orthoProjectionMatrix(
        #     -widthOver2, widthOver2,    # -X, +X
        #     -heightOver2, heightOver2,  # -Y, +Y
        #     -1.0, 1.0,                  # -Z, +Z
        #     dtype=numpy.float32)
        self._projectionMatrix[:, :] = IDENTITY_MATRIX4[:, :]
        self._projectionMatrixNeedsUpdate = False

    @property
    def fullscr(self):
        """Return whether the window is in fullscreen mode."""
        return self._isFullScr

    @fullscr.setter
    def fullscr(self, value):
        """Set whether fullscreen mode is `True` or `False` (not all backends
        can toggle an open window).
        """
        self.backend.setFullScr(value)
        self._isFullScr = value

    @attributeSetter
    def waitBlanking(self, value):
        """After a call to :py:attr:`~Window.flip()` should we wait for the
        blank before the script continues.

        """
        self.__dict__['waitBlanking'] = value

    @attributeSetter
    def recordFrameIntervals(self, value):
        """Record time elapsed per frame.

        Provides accurate measures of frame intervals to determine
        whether frames are being dropped. The intervals are the times between
        calls to :py:attr:`~Window.flip()`. Set to `True` only during the
        time-critical parts of the script. Set this to `False` while the screen
        is not being updated, i.e., during any slow, non-frame-time-critical
        sections of your code, including inter-trial-intervals,
        ``event.waitkeys()``, ``core.wait()``, or ``image.setImage()``.

        Examples
        --------
        Enable frame interval recording, successive frame intervals will be
        stored::

            win.recordFrameIntervals = True

        Frame intervals can be saved by calling the
        :py:attr:`~Window.saveFrameIntervals` method::

            win.saveFrameIntervals()

        """
        # was off, and now turning it on
        self.recordFrameIntervalsJustTurnedOn = bool(
            not self.recordFrameIntervals and value)
        self.__dict__['recordFrameIntervals'] = value
        self.frameClock.reset()

    def setRecordFrameIntervals(self, value=True, log=None):
        """Usually you can use 'stim.attribute = value' syntax instead,
        but use this method if you need to suppress the log message.
        """
        setAttribute(self, 'recordFrameIntervals', value, log)

    def saveFrameIntervals(self, fileName=None, clear=True):
        """Save recorded screen frame intervals to disk, as comma-separated
        values.

        Parameters
        ----------
        fileName : *None* or str
            *None* or the filename (including path if necessary) in which to
            store the data. If None then 'lastFrameIntervals.log' will be used.
        clear : bool
            Clear buffer frames intervals were stored after saving. Default is
            `True`.

        """
        if not fileName:
            fileName = 'lastFrameIntervals.log'
        if len(self.frameIntervals):
            intervalStr = str(self.frameIntervals)[1:-1]
            f = open(fileName, 'w')
            f.write(intervalStr)
            f.close()
        if clear:
            self.frameIntervals = []
            self.frameClock.reset()

    def _setCurrent(self):
        """Make this window's OpenGL context current.

        If called on a window whose context is current, the function will return
        immediately. This reduces the number of redundant calls if no context
        switch is required. If ``useFBO=True``, the framebuffer is bound after
        the context switch.

        """
        # don't configure if we haven't changed context
        if not self.backend.setCurrent():
            return

        # if we are using an FBO, bind it
        if hasattr(self, 'frameBuffer'):
            GL.glBindFramebufferEXT(GL.GL_FRAMEBUFFER,
                                    self.frameBuffer)
            GL.glReadBuffer(GL.GL_COLOR_ATTACHMENT0)
            GL.glDrawBuffer(GL.GL_COLOR_ATTACHMENT0)

            # NB - check if we need these
            GL.glActiveTexture(GL.GL_TEXTURE0)
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)

        # set these to match the current window or buffer's settings
        fbw, fbh = self.frameBufferSize
        self.viewport = self.scissor = [0, 0, fbw, fbh]
        self.scissorTest = True

        # apply the view transforms for this window
        #self.applyEyeTransform()

    def onResize(self, width, height):
        """A default resize event handler.

        This default handler updates the GL viewport to cover the entire
        window and sets the ``GL_PROJECTION`` matrix to be orthogonal in
        window space.  The bottom-left corner is (0, 0) and the top-right
        corner is the width and height of the :class:`~psychopy.visual.Window`
        in pixels.

        Override this event handler with your own to create another
        projection, for example in perspective.
        """
        # this has to be external so that pyglet can use it too without
        # circular referencing
        self.backend.onResize(width, height)

    def logOnFlip(self, msg, level, obj=None):
        """Send a log message that should be time-stamped at the next
        :py:attr:`~Window.flip()` command.

        Parameters
        ----------
        msg : str
            The message to be logged.
        level : int
            The level of importance for the message.
        obj : object, optional
            The python object that might be associated with this message if
            desired.

        """
        # the repr of `obj` can be slow, so isn't made for a message no log
        # would keep (whether it would is decided now, rather than at the flip)
        if not logging.isEnabledFor(level):
            return
        self._toLog.append({'msg': msg, 'level': level, 'obj': repr(obj)})

    def callOnFlip(self, function, *args, **kwargs):
        """Call a function immediately after the next :py:attr:`~Window.flip()`
        command.

        The first argument should be the function to call, the following args
        should be used exactly as you would for your normal call to the
        function (can use ordered arguments or keyword arguments as normal).

        e.g. If you have a function that you would normally call like this::

            pingMyDevice(portToPing, channel=2, level=0)

        then you could call :py:attr:`~Window.callOnFlip()` to have the function
        call synchronized with the frame flip like this::

            win.callOnFlip(pingMyDevice, portToPing, channel=2, level=0)

        """
        self._toCall.append({'function': function,
                             'args': args,
                             'kwargs': kwargs})

    def timeOnFlip(self, obj, attrib, format=float):
        """Retrieves the time on the next flip and assigns it to the `attrib`
        for this `obj`.

        Parameters
        ----------
        obj : dict or object
            A mutable object (usually a dict of class instance).
        attrib : str
            Key or attribute of `obj` to assign the flip time to.
        format : str, class or None
            Format in which to return time, see clock.Timestamp.resolve() for more info. Defaults to `float`.

        Examples
        --------
        Assign time on flip to the ``tStartRefresh`` key of ``myTimingDict``::

            win.getTimeOnFlip(myTimingDict, 'tStartRefresh')

        """
        self.callOnFlip(self._assignFlipTime, obj, attrib, format)

    def callOnPresent(self, function, *args, **kwargs):
        """Call a function when the next frame flipped is presented on
        screen, e.g. to send a trigger to another device at stimulus onset.

        Unlike :meth:`callOnFlip`, which calls functions once
        :meth:`flip` returns, this calls them at the time the frame is
        predicted to be presented (see :meth:`getFutureFlipTime`), plus
        `presentationLatency`. :meth:`flip` may return after that (if it
        waits for the frame to be presented) or before it (if the frame is
        presented later, e.g. by a compositor).

        The function is called on a thread of its own, so it should be quick,
        and must not draw or change stimuli. Sending a message on a port is
        fine, as long as nothing else uses the port at the same time.

        If the frame is dropped (presented a refresh later than predicted),
        the function is called a refresh early. This is detected once the
        frame has been flipped, with a warning, and counted in
        `nEarlyPresentCalls`. Use `flipTimestamps='auto'` for this check to
        be made against the presentation time reported by the operating
        system, where it's available.

        Parameters
        ----------
        function : callable
            Function to call.
        *args, **kwargs
            Arguments to call it with.

        Returns
        -------
        PresentCall
            Record of the call, giving when the function was called
            (`tCalled`) and when its frame was presented (`tOnset`), once
            each is known.

        Examples
        --------
        Send a trigger on a serial port when a stimulus appears::

            stim.draw()
            trigger = win.callOnPresent(port.write, b'1')
            win.flip()

        """
        call = PresentCall(function, args, kwargs)
        self._presentCalls.append(call)

        return call

    def resetClockOnFlip(self, clock, newT=0.0):
        """Reset a clock at the time of the next flip, as recorded by
        :meth:`flip` (the presentation time reported by the operating system,
        with `flipTimestamps='auto'`), rather than when the flip returns.

        Use this rather than ``win.callOnFlip(clock.reset)`` to time responses
        from when a stimulus appeared.

        Parameters
        ----------
        clock : psychopy.clock.Clock
            Clock to reset.
        newT : float
            As for :meth:`psychopy.clock.Clock.reset`.

        """
        self.callOnFlip(self._resetClockAtFlip, clock, newT)

    def _resetClockAtFlip(self, clock, newT):
        tFlipRaw = float(self._frameTime) + \
            logging.defaultClock.getLastResetTime()
        clock.resetAt(tFlipRaw, newT)

    def _schedulePresentCalls(self):
        """Hand the calls to make on presentation of the frame about to be
        flipped to the thread which makes them, at the time it's predicted to
        be presented. Returns the calls.
        """
        try:
            tTarget = float(self.getFutureFlipTime(clock='ptb'))
        except (AttributeError, IndexError):
            # nothing to predict from (no frame period, or no flip yet), so
            # call them straight away
            tTarget = psychopy.clock.getTime()
        if self._presentScheduler is None:
            self._presentScheduler = PresentCallScheduler()
        calls, self._presentCalls = self._presentCalls, []
        self._presentScheduler.schedule(calls, tTarget)

        return calls

    def _checkPresentCalls(self):
        """Check the calls made on presentation of the last frame flipped
        against the recorded presentation time of that frame, counting and
        warning of any made early because the frame was dropped.
        """
        stillWaiting = []
        for call in self._presentCallsFlipped:
            error = call.error
            if error is None:
                stillWaiting.append(call)
                continue
            if error < -0.5 * self.monitorFramePeriod:
                self.nEarlyPresentCalls += 1
                if self.nEarlyPresentCalls <= reportNDroppedFrames:
                    logging.warning(
                        "{} was called on presentation {:.2f} ms before its "
                        "frame was presented, which was probably dropped."
                        .format(call, -error * 1000))
        self._presentCallsFlipped = stillWaiting

    @property
    def flipTimestampSource(self):
        """Where the window's backend gets the presentation times of frames
        from, which are used as flip times when `flipTimestamps` is 'auto'
        (`str`, or `None` if it has no source on this platform).
        """
        return self.backend.flipTimestampSource

    @property
    def lastFlipTimeSource(self):
        """Where the time of the last flip came from: 'software' if it was
        read from the clock once the flip returned, otherwise the source of
        the presentation time reported for it (see `flipTimestampSource`).
        `None` before the first flip.
        """
        return self._lastFlipTimeSource

    def _getPresentationTime(self, tSubmit, tReturned):
        """The time the backend reports the frame just flipped being presented
        at, if it reports one and it can be for that frame.

        Parameters
        ----------
        tSubmit : float
            Time on the logging clock just before the frame was submitted.
        tReturned : float
            Time on the logging clock once the flip returned.

        Returns
        -------
        Timestamp or None
            Presentation time on the logging clock, or `None` if there isn't
            one to use.

        """
        # without vsync there's no presentation to time, and some sources would
        # wait for one
        if not self.waitBlanking:
            return None

        tRaw = self.backend.getLastFlipTimestamp()
        if tRaw is None:
            return None
        t = logging.defaultClock.timestampFromRaw(tRaw)

        # The frame is presented between being submitted and the flip
        # returning, after the previous one. Outside of that (give or take
        # error in putting the time on our clock), it's not for this frame.
        tolerance = 0.001
        previous = self._frameTimes[-1] if self._frameTimes else None
        if tSubmit - tolerance <= t <= tReturned + tolerance and (
                previous is None or t > previous):
            return t

        if not self._warnedFlipTimestamp:
            self._warnedFlipTimestamp = True
            logging.warning(
                "A presentation time reported by {} wasn't for the frame just "
                "flipped, so its flip time was read in software instead (as "
                "it will be whenever this happens).".format(
                    self.backend.flipTimestampSource))

        return None

    def getFutureFlipTime(self, targetTime=0, clock=None):
        """The expected time of the next screen refresh. This is normally
        calculated as win._lastFrameTime + refreshInterval, but backends
        that can report the display system's own predicted presentation
        time (e.g. macOS's DisplayLink; see
        `BaseBackend.getFutureFlipTimestamp`) are used instead when
        available, since that is tied to the display's actual refresh cycle
        rather than to when the last flip returned. Either way, the window's
        `presentationLatency` (the time from a frame being presented to it
        being on screen, 0 by default) is added.

        Parameters
        -----------
        targetTime: float
            The delay *from now* for which you want the flip time. 0 will give the
            because that the earliest we can achieve. 0.15 will give the schedule
            flip time that gets as close to 150 ms as possible
        clock : None, 'ptb', 'now' or any Clock object
            If True then the time returned is compatible with ptb.GetSecs()
        verbose: bool
            Set to True to view the calculations along the way
        """
        baseClock = logging.defaultClock
        if not self.monitorFramePeriod:
            raise AttributeError("Cannot calculate nextFlipTime due to unknown "
                                 "monitorFramePeriod")
        now = baseClock.getTime()

        # Prefer the display system's own prediction of the next
        # presentation time, if the backend can provide one (e.g. macOS's
        # DisplayLink), which is tied to the display's refresh cycle. Our own
        # `lastFlip + monitorFramePeriod` extrapolation is late by however
        # long the last flip took to return, unless its time was reported by
        # the operating system (see `flipTimestamps`).
        futureFlipTimestamp = self.backend.getFutureFlipTimestamp()
        if futureFlipTimestamp is not None:
            timeNext = futureFlipTimestamp - baseClock.getLastResetTime()
        else:
            lastFlip = self._frameTimes[-1]  # unlike win.lastFrameTime this is always on
            timeNext = lastFlip + self.monitorFramePeriod
        if (now + targetTime) > timeNext:  # target is more than 1 frame in future
            extraFrames = math.ceil((now + targetTime - timeNext)/self.monitorFramePeriod)
            thisT = timeNext + extraFrames*self.monitorFramePeriod
        else:
            thisT = timeNext
        # from the frame being presented to it being on screen
        thisT += self.presentationLatency
        # convert back to target clock timebase
        if clock=='ptb':  # add back the lastResetTime (that's the clock difference)
            output = thisT + baseClock.getLastResetTime()
        elif clock=='now':  # time from now is easy!
            output = thisT - now
        elif clock:
            output = thisT + baseClock.getLastResetTime() - clock.getLastResetTime()
        else:
            output = thisT

        return output

    def _assignFlipTime(self, obj, attrib, format=float):
        """Helper function to assign the time of last flip to the obj.attrib

        Parameters
        ----------
        obj : dict or object
            A mutable object (usually a dict of class instance).
        attrib : str
            Key or attribute of ``obj`` to assign the flip time to.
        format : str, class or None
            Format in which to return time, see clock.Timestamp.resolve() for more info. Defaults to `float`.

        """
        frameTime = self._frameTime.resolve(format=format)
        if hasattr(obj, attrib):
            setattr(obj, attrib, frameTime)
        elif isinstance(obj, dict):
            obj[attrib] = frameTime
        else:
            raise TypeError("Window.getTimeOnFlip() should be called with an "
                            "object and its attribute or a dict and its key. "
                            "In this case it was called with obj={}"
                            .format(repr(obj)))

    def _cleanEditables(self):
        """
        Make sure there are no dead refs in the editables list
        """
        for ref in self._editableChildren:
            obj = ref()
            if obj is None:
                self._editableChildren.remove(ref)

    @property
    def currentEditable(self):
        """The editable (Text?) object that currently has key focus, or None
        if none has. Set to None to take focus away from all editables."""
        if self._currentEditableRef:
            return self._currentEditableRef()

    @currentEditable.setter
    def currentEditable(self, editable):
        """Keeps the current editable stored as a weak ref"""
        # None takes focus away from all editables
        if editable is None:
            self._currentEditableRef = None
            return
        # Ensure that item is added to editables list
        self.addEditable(editable)

        # Set the editable as the current editable stim in the window
        eRef = None
        for ref in weakref.getweakrefs(editable):
            if ref in self._editableChildren:
                eRef = ref
                break
        if eRef:
            self._currentEditableRef = eRef

    def addEditable(self, editable):
        """Adds an editable element to the screen (something to which
        characters can be sent with meaning from the keyboard).

        The current editable object receiving chars is Window.currentEditable

        :param editable:
        :return:
        """
        # Ignore if object is not editable
        if not hasattr(editable, "editable"):
            return
        if not editable.editable:
            return
        # If editable is already present do nothing
        eRef = False
        for ref in weakref.getweakrefs(editable):
            if ref in self._editableChildren:
                eRef = ref
                break
            
        if eRef is False:
            eRef = weakref.ref(editable)
            # If editable is not already present, add it to the editables list
            self._editableChildren.append(eRef)

        # If this is the first editable obj then make it the current
        if len(self._editableChildren) == 1:
            self._currentEditableRef = eRef
        # Clean editables list
        self._cleanEditables()

    def removeEditable(self, editable):
        """Removes an element from the window's editables (e.g. as it's no
        longer editable or drawn), so it no longer receives typed text: if it
        had focus, focus moves on to another editable (or none).

        Anything which isn't one of the window's editables (e.g. a stimulus
        which never was editable, or one removed already) is left alone, as
        every stimulus is removed when its `autoDraw` is set False.

        :param editable:
        :return: Whether it was one of the window's editables.
        """
        # If editable is present, remove it from editables list
        for ref in weakref.getweakrefs(editable):
            if ref in self._editableChildren:
                # If editable was current, move on to next current
                if self.currentEditable == editable:
                    self.nextEditable()
                    # if there's no other to move to, focus comes back to
                    # this one, so take it away from all of them
                    if self.currentEditable is editable:
                        self.currentEditable = None
                self._editableChildren.remove(ref)
                return True
        # Clean editables list
        self._cleanEditables()

        return False
    
    def nextEditable(self):
        """Moves focus of the cursor to the next editable window

        If there are editables on screen (drawn before the last flip), focus
        moves among them, in the order they were drawn, rather than to one
        which isn't shown (e.g. a textbox of a later routine): to the next one
        if the editable with focus is on screen, otherwise to the first.
        """
        # Clean editables list
        self._cleanEditables()
        # the editables focus moves among
        pool = []
        for ref in self._editablesOnScreen:
            obj = ref()
            if obj is not None and getattr(obj, 'editable', False):
                pool.append(obj)
        current = self.currentEditable
        # (with none on screen, all of them, starting from the first only if
        # none has focus)
        nextObj = pool[0] if pool else None
        if not pool:
            pool = [ref() for ref in self._editableChildren if ref() is not None]
            if current is None and pool:
                nextObj = pool[0]
        # Progress
        for i, obj in enumerate(pool):
            if obj is current:
                nextObj = pool[(i + 1) % len(pool)]
                break
        if nextObj is not None:
            self.currentEditable = nextObj
        return self.currentEditable

    def _drawnEditable(self, editable):
        """Note that an editable was drawn (called by editables when they're
        drawn), so that at the next flip it's known to be on screen: only
        editables on screen take focus when clicked, and tab moves focus
        among them (see `flip` and `nextEditable`).
        """
        ref = weakref.ref(editable)
        if ref not in self._editablesDrawn:
            self._editablesDrawn.append(ref)

    @classmethod
    def dispatchAllWindowEvents(cls):
        """
        Dispatches events for all pyglet windows. Used by iohub 2.0
        psychopy kb event integration.
        """
        Window.backend.dispatchEvents()

    def clearAutoDraw(self):
        """
        Remove all autoDraw components, meaning they get autoDraw set to False and are not
        added to any list (as in .stashAutoDraw)
        """
        for thisStim in self._toDraw.copy():
            # set autoDraw to False
            thisStim.autoDraw = False

    def stashAutoDraw(self):
        """
        Put autoDraw components on 'hold', meaning they get autoDraw set to False but
        are added to an internal list to be 'released' when .releaseAutoDraw is called.
        """
        for thisStim in self._toDraw.copy():
            # set autoDraw to False
            thisStim.autoDraw = False
            # add stim to held list
            self._heldDraw.append(thisStim)

    def retrieveAutoDraw(self):
        """
        Add all stimuli which are on 'hold' back into the autoDraw list, and clear the
        hold list.
        """
        for thisStim in self._heldDraw:
            # set autoDraw to True
            thisStim.autoDraw = True
        # clear list
        self._heldDraw = []

    def flip(self, clearBuffer=True):
        """Flip the front and back buffers after drawing everything for your
        frame. (This replaces the :py:attr:`~Window.update()` method, better
        reflecting what is happening underneath).

        Parameters
        ----------
        clearBuffer : bool, optional
            Clear the draw buffer after flipping. Default is `True`.

        Returns
        -------
        float or None
            Wall-clock time in seconds the flip completed. Returns `None` if
            :py:attr:`~Window.waitBlanking` is `False`.

        Notes
        -----
        * The time returned when :py:attr:`~Window.waitBlanking` is `True`
          corresponds to when the graphics driver releases the draw buffer to
          accept draw commands again. This time is usually close to the vertical
          sync signal of the display.

        Examples
        --------

        Results in a clear screen after flipping::

            win.flip(clearBuffer=True)

        The screen is not cleared (so represent the previous screen)::

            win.flip(clearBuffer=False)

        """
        # draw message/splash if needed
        if self._showSplash:
            self._splashTextbox.draw()

        if self._toDraw:
            for thisStim in self._toDraw:
                # draw
                thisStim.draw()
                # editables note themselves as drawn, but in case one doesn't
                if getattr(thisStim, "editable", False):
                    self._drawnEditable(thisStim)
                # draw validation rect if needed
                if thisStim in self.validators:
                    self.validators[thisStim].draw()
                # handle dragging
                if getattr(thisStim, "draggable", False):
                    thisStim.doDragging()
                    
                if getattr(thisStim, "clickable", False):
                    thisStim.doPointerActions()

        else:
            self.backend.setCurrent()

            # set these to match the current window or buffer's settings
            self.viewport = self.scissor = \
                (0, 0, self.frameBufferSize[0], self.frameBufferSize[1])
            if not self.scissorTest:
                self.scissorTest = True

            # clear the projection and modelview matrix for FBO blit
            # DEPRECATED: these are all removed from OpenGL 3.1
            if self.USE_LEGACY_GL:
                GL.glMatrixMode(GL.GL_PROJECTION)
                GL.glLoadIdentity()
                GL.glOrtho(-1, 1, -1, 1, -1, 1)
                GL.glMatrixMode(GL.GL_MODELVIEW)
                GL.glLoadIdentity()

        # disable lighting
        self.useLights = False

        # Decide which editable has focus
        if hasattr(self, '_editablesDrawn'):
            # Make sure the editables lists have actually been created
            # editables on screen are those drawn this frame (autoDrawn or
            # not), as weakrefs, which compare equal while their objects are
            # the same, plus those still on screen if it isn't cleared
            drawn = self._editablesDrawn
            self._editablesDrawn = []
            if not clearBuffer:
                drawn = [
                    ref for ref in self._editablesOnScreen if ref not in drawn
                ] + drawn
            onScreen = []
            for ref in drawn:
                thisObj = ref()
                if thisObj is not None and getattr(thisObj, 'editable', False):
                    onScreen.append(ref)
            self._editablesOnScreen = onScreen
            # If there's only one autoDrawn editable, it starts off with focus,
            # i.e. it's given focus when the autoDrawn editables change (not
            # every flip, so focus can be moved to another editable or taken
            # away)
            autoDrawn = []
            for ref in onScreen:
                autoDraw = ref().autoDraw
                if isinstance(autoDraw, (bool, int, float)) and autoDraw:
                    autoDrawn.append(ref)
            if autoDrawn != self._editablesAutoDrawn:
                self._editablesAutoDrawn = autoDrawn
                if len(autoDrawn) == 1:
                    self.currentEditable = autoDrawn[0]()
            # Only editables on screen can be clicked on
            for ref in onScreen:
                thisObj = ref()
                if self._mouse.isPressedIn(thisObj):
                    # If editable was clicked on, give it focus
                    self.currentEditable = thisObj

        flipThisFrame = self._startOfFlip()
        if self.useFBO and flipThisFrame:
            self.draw3d = False  # disable 3d drawing
            self._resolveFrameBuffer()  # into `frameTexture`, if multisampled
            self._prepareFBOrender()
            # need blit the framebuffer object to the actual back buffer

            # unbind the framebuffer as the render target
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, 0)
            GL.glDisable(GL.GL_BLEND)
            stencilOn = self.stencilTest
            self.stencilTest = False

            if self.bits is not None:
                self.bits._prepareFBOrender()

            # before flipping need to copy the renderBuffer to the
            # frameBuffer
            GL.glActiveTexture(GL.GL_TEXTURE0)
            GL.glEnable(GL.GL_TEXTURE_2D)
            GL.glBindTexture(GL.GL_TEXTURE_2D, self.frameTexture)
            if self.USE_LEGACY_GL:
                GL.glColor3f(1.0, 1.0, 1.0)  # glColor multiplies with texture

            GL.glColorMask(True, True, True, True)

            self._renderFBO()

            GL.glEnable(GL.GL_BLEND)
            self._finishFBOrender()

        # call this before flip() whether FBO was used or not
        self._afterFBOrender()

        # hand the calls to make on presentation of this frame to their thread
        # before submitting it, as after it's submitted the prediction would
        # be of the frame after
        presentCalls = []
        if self._presentCalls and flipThisFrame:
            presentCalls = self._schedulePresentCalls()

        # the frame can't be presented before it's submitted, which is checked
        # of any presentation time reported for it
        tSubmit = logging.defaultClock.getTime()
        self.backend.swapBuffers(flipThisFrame)

        if self.useFBO and flipThisFrame:
            # set rendering back to the framebuffer object
            GL.glBindFramebuffer(
                GL.GL_FRAMEBUFFER, self.frameBuffer)
            GL.glReadBuffer(GL.GL_COLOR_ATTACHMENT0)
            GL.glDrawBuffer(GL.GL_COLOR_ATTACHMENT0)
            # set to no active rendering texture
            GL.glActiveTexture(GL.GL_TEXTURE0)
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
            if stencilOn:
                self.stencilTest = True

        # Rescale, reposition & rotate for the next frame. `setDefaultView`
        # rebuilds this from `viewScale`/`viewPos`/`viewOri` and applies it,
        # which is what the open-coded `glScalef`/`glTranslatef`/`glRotatef`
        # sequence here used to do by hand. It also restores the default
        # projection, so any eye transform the user applied during the frame is
        # reset, as `applyEyeTransform` documents. The depth buffer is left
        # alone; `_endOfFlip` below handles clearing.
        if self.USE_LEGACY_GL:
            self.setDefaultView(clearDepth=False)

        # reset returned buffer for next frame
        self._endOfFlip(clearBuffer)

        # waitBlanking
        if self.waitBlanking and flipThisFrame:
            # DEPRECATED: these are all removed from OpenGL 3.1
            if self.USE_LEGACY_GL:
                GL.glBegin(GL.GL_POINTS)
                GL.glColor4f(0, 0, 0, 0)
                if sys.platform == 'win32' and self.glVendor.startswith('ati'):
                    pass
                else:
                    # this corrupts text rendering on win with some ATI cards :-(
                    GL.glVertex2i(10, 10)
                    pass
                GL.glEnd()
            GL.glFinish()

        # get timestamp, the presentation time reported for the frame if there
        # is one to use, otherwise now
        now = self._frameTimeSoftware = logging.defaultClock.getTime()
        self._lastFlipTimeSource = 'software'
        if self.flipTimestamps == 'auto' and flipThisFrame:
            tPresented = self._getPresentationTime(tSubmit, now)
            if tPresented is not None:
                now = tPresented
                self._lastFlipTimeSource = self.backend.flipTimestampSource
        self._frameTime = now
        self._frameTimes.append(self._frameTime)

        # check calls made on presentation against when the frame was
        for call in presentCalls:
            call.tOnset = now + self.presentationLatency
        self._presentCallsFlipped.extend(presentCalls)
        if self._presentCallsFlipped:
            self._checkPresentCalls()

        # run scheduled functions immediately after flip completes
        n_items = len(self._toCall)
        for i in range(n_items):
            self._toCall[i]['function'](*self._toCall[i]['args'], **self._toCall[i]['kwargs'])
        # leave newly scheduled functions for next flip
        del self._toCall[:n_items]

        # do bookkeeping
        if self.recordFrameIntervals:
            self.frames += 1
            deltaT = now - self.lastFrameT
            self.lastFrameT = now

            if self.recordFrameIntervalsJustTurnedOn:  # don't do anything
                self.recordFrameIntervalsJustTurnedOn = False
            else:  # past the first frame since turned on
                self.frameIntervals.append(deltaT)
                if deltaT > self.refreshThreshold:
                    self.nDroppedFrames += 1
                    if self.nDroppedFrames < reportNDroppedFrames:
                        txt = 't of last frame was %.2fms (=1/%i)'
                        msg = txt % (deltaT * 1000, 1 / deltaT)
                        logging.warning(msg, t=now)
                    elif self.nDroppedFrames == reportNDroppedFrames:
                        logging.warning("Multiple dropped frames have "
                                        "occurred - I'll stop bothering you "
                                        "about them!")

        # log events
        for logEntry in self._toLog:
            # {'msg':msg, 'level':level, 'obj':copy.copy(obj)}
            logging.log(msg=logEntry['msg'],
                        level=logEntry['level'],
                        t=now,
                        obj=logEntry['obj'])
        del self._toLog[:]

        # free whatever was let go of on other threads since the last flip,
        # after the timing-sensitive work above
        self._runGLThreadCalls()

        # keep the system awake (prevent screen-saver or sleep)
        platform_specific.sendStayAwake()

        # draw background (if present) for next frame
        if hasattr(self.backgroundImage, "draw"):
            self.backgroundImage.draw()

        # draw piloting indicator (if piloting) for next frame
        if self._showPilotingIndicator:
            self._pilotingIndicator.draw()

        # raise any OpenGL errors from this frame, after the timing-sensitive
        # work above since reading them may wait for the graphics card (the
        # `GL` of a backend from a plugin may not check)
        checkErrors = getattr(GL, 'checkErrors', None)
        if checkErrors is not None:
            checkErrors('during the last frame')

        #    If self.waitBlanking is True, then return the time that
        # GL.glFinish() returned, set as the 'now' variable. Otherwise
        # return None as before
        #
        if self.waitBlanking is True:
            return now

    def _callOnGLThread(self, func, *args, **kwargs):
        """Call a function on the thread this window's OpenGL context is on.

        On that thread, `func` is called straight away. On any other, it is
        called there at the end of the window's next flip (or when it closes,
        if sooner), since OpenGL calls made from a thread without the context
        crash on some platforms (macOS) and are lost on others.

        This is for freeing OpenGL objects from `__del__`, which runs on
        whichever thread the garbage collector happens to be running on, such
        as a movie's decode thread. Calls from other threads once the window
        has closed are dropped, as its context, and everything in it, has gone.

        Parameters
        ----------
        func : callable
            Function to call.
        *args, **kwargs
            Arguments to call it with.

        """
        if threading.current_thread() is self._glThread:
            func(*args, **kwargs)
        elif not self._closed:
            self._glThreadCalls.append((func, args, kwargs))

    def _runGLThreadCalls(self):
        """Make the calls other threads queued for this window's OpenGL thread,
        see `_callOnGLThread`.
        """
        while self._glThreadCalls:
            func, args, kwargs = self._glThreadCalls.popleft()
            try:
                func(*args, **kwargs)
            except Exception as err:
                # as it would have been ignored in the `__del__` it came from
                logging.debug(
                    "Error in {} called on the OpenGL thread: {}".format(
                        func, err))

    def addEventListener(self, listener):
        """Add a function to be called with each input event this window
        receives.

        Listeners get every key press and release, typed text, mouse button,
        movement, scroll and enter/leave event as the backend receives it,
        described the same way for every backend (see `WindowEvent`), and a
        `'window_close'` event when the window starts closing. Events still
        reach the `event` module, keyboards and editable stimuli as usual.

        Only a weak reference to the listener is kept, so it is removed once
        nothing else refers to it (e.g. when the stimulus whose method it is is
        deleted). Keep a reference to functions made just to listen, such as
        lambdas, for as long as they should be called.

        The pygame backend doesn't send events to listeners.

        Parameters
        ----------
        listener : callable
            Function (or method) to call with each event, taking the
            `WindowEvent` as its only argument. Exceptions it raises are logged
            and otherwise ignored.

        Examples
        --------
        Print where the mouse is clicked::

            def onEvent(evt):
                if evt.type == 'mouse_press':
                    print(evt.button, evt.pos)

            win.addEventListener(onEvent)

        """
        if self._findEventListener(listener) is not None:
            return

        if inspect.ismethod(listener):
            ref = weakref.WeakMethod(listener)
        else:
            ref = weakref.ref(listener)
        self._eventListeners.append(ref)

    def removeEventListener(self, listener):
        """Stop calling a function added with `addEventListener`.

        Parameters
        ----------
        listener : callable
            Function (or method) to stop calling.

        Returns
        -------
        bool
            `True` if the listener was removed, `False` if it wasn't added.

        """
        ref = self._findEventListener(listener)
        if ref is None:
            return False

        self._eventListeners.remove(ref)
        return True

    def _findEventListener(self, listener):
        """Get the weak reference to a listener, or `None` if it wasn't
        added."""
        for ref in self._eventListeners:
            if ref() == listener:
                return ref

        return None

    def _dispatchWindowEvent(self, evt):
        """Call each listener with an input event, see `addEventListener`.

        Parameters
        ----------
        evt : WindowEvent
            Event to pass to the listeners.

        """
        # a copy, as listeners may add or remove listeners
        for ref in list(self._eventListeners):
            listener = ref()
            if listener is None:  # nothing else refers to it any more
                try:
                    self._eventListeners.remove(ref)
                except ValueError:
                    pass
                continue
            try:
                listener(evt)
            except Exception as err:
                # an error here would otherwise end up in the backend's event
                # loop, so the event would not reach anything else
                logging.error(
                    "Error in window event listener {}: {}".format(
                        listener, err))

    def update(self):
        """Deprecated: use Window.flip() instead
        """
        # clearBuffer was the original behaviour for win.update()
        self.flip(clearBuffer=True)

    def multiFlip(self, flips=1, clearBuffer=True):
        """Flip multiple times while maintaining the display constant.
        Use this method for precise timing.

        **WARNING:** This function should not be used. See the `Notes` section
        for details.

        Parameters
        ----------
        flips : int, optional
            The number of monitor frames to flip. Floats will be
            rounded to integers, and a warning will be emitted.
            ``Window.multiFlip(flips=1)`` is equivalent to ``Window.flip()``.
            Defaults to `1`.
        clearBuffer : bool, optional
            Whether to clear the screen after the last flip.
            Defaults to `True`.

        Notes
        -----
        - This function can behave unpredictably, and the PsychoPy authors
          recommend against using it. See
          https://github.com/psychopy/psychopy/issues/867 for more information.

        Examples
        --------
        Example of using ``multiFlip``::

            # Draws myStim1 to buffer
            myStim1.draw()
            # Show stimulus for 4 frames (90 ms at 60Hz)
            myWin.multiFlip(clearBuffer=False, flips=6)
            # Draw myStim2 "on top of" myStim1
            # (because buffer was not cleared above)
            myStim2.draw()
            # Show this for 2 frames (30 ms at 60Hz)
            myWin.multiFlip(flips=2)
            # Show blank screen for 3 frames (buffer was cleared above)
            myWin.multiFlip(flips=3)

        """
        if flips < 1:
            logging.error("flips argument for multiFlip should be "
                          "a positive integer")

        if flips != int(flips):
            flips = int(round(flips))
            logging.warning("Number of flips was not an integer; "
                            "rounding to the next integer. Will flip "
                            "%i times." % flips)

        if flips > 1 and not self.waitBlanking:
            logging.warning("Call to Window.multiFlip() with flips > 1 is "
                            "unnecessary because Window.waitBlanking=False")

        # Do the flipping with last flip as special case
        for _ in range(flips - 1):
            self.flip(clearBuffer=False)
        self.flip(clearBuffer=clearBuffer)



    def setBuffer(self, buffer, clear=True):
        """Choose which buffer to draw to ('left' or 'right').

        Requires the Window to be initialised with stereo=True and requires a
        graphics card that supports quad buffering (e,g nVidia Quadro series)

        PsychoPy always draws to the back buffers, so 'left' will use
        ``GL_BACK_LEFT`` This then needs to be flipped once both eye's buffers
        have been rendered.

        Parameters
        ----------
        buffer : str
            Buffer to draw to. Can either be 'left' or 'right'.
        clear : bool, optional
            Clear the buffer before drawing. Default is ``True``.

        Examples
        --------
        Stereoscopic rendering example using quad-buffers::

            win = visual.Window(...., stereo=True)
            while True:
                # clear may not actually be needed
                win.setBuffer('left', clear=True)
                # do drawing for left eye
                win.setBuffer('right', clear=True)
                # do drawing for right eye
                win.flip()

        """
        if buffer == 'left':
            GL.glDrawBuffer(GL.GL_BACK_LEFT)
        elif buffer == 'right':
            GL.glDrawBuffer(GL.GL_BACK_RIGHT)
        else:
            raise "Unknown buffer '%s' requested in Window.setBuffer" % buffer
        if clear:
            self.clearBuffer()

    def clearBuffer(self, color=True, depth=False, stencil=False):
        """Clear the present buffer (to which you are currently drawing) without
        flipping the window.

        Useful if you want to generate movie sequences from the back buffer
        without actually taking the time to flip the window.

        Set `color` prior to clearing to set the color to clear the color buffer
        to. By default, the depth buffer is cleared to a value of 1.0.

        Parameters
        ----------
        color, depth, stencil : bool
            Buffers to clear.

        Examples
        --------
        Clear the color buffer to a specified color::

            win.color = (1, 0, 0)
            win.clearBuffer(color=True)

        Clear only the depth buffer, `depthMask` must be `True` or else this
        will have no effect. Depth mask is usually `True` by default, but
        may change::

            win.depthMask = True
            win.clearBuffer(color=False, depth=True, stencil=False)

        """
        clearBufferBits = GL.GL_NONE

        if color:
            clearBufferBits |= GL.GL_COLOR_BUFFER_BIT

        if depth:
            clearBufferBits |= GL.GL_DEPTH_BUFFER_BIT

        if stencil:
            clearBufferBits |= GL.GL_STENCIL_BUFFER_BIT
            self._stencilMask = None  # no aperture's mask is there now

        # reset returned buffer for next frame
        GL.glClear(clearBufferBits)

    @property
    def size(self):
        """Size of the drawable area in pixels (w, h)."""
        # report clientSize until we get framebuffer size from
        # the backend, needs to be done properly in the future
        if self.backend is not None:
            return self.viewport[2:]
        else:
            return self.clientSize

    @property
    def frameBufferSize(self):
        """Size of the framebuffer in pixels (w, h)."""
        # Dimensions should match window size unless using a retina display
        return self.backend.frameBufferSize

    @property
    def windowedSize(self):
        """Size of the window to use when not fullscreen (w, h)."""
        return self._windowedSize

    @windowedSize.setter
    def windowedSize(self, value):
        """Size of the window to use when not fullscreen (w, h)."""
        self._windowedSize[:] = value

    def getContentScaleFactor(self):
        """Get the scaling factor required for scaling correctly on high-DPI
        displays.

        If the returned value is 1.0, no scaling needs to be applied to objects
        drawn on the backbuffer. A value >1.0 indicates that the backbuffer is
        larger than the reported client area, requiring points to be scaled to
        maintain constant size across similarly sized displays. In other words,
        the scaling required to convert framebuffer to client coordinates.

        Returns
        -------
        float
            Scaling factor to be applied along both horizontal and vertical
            dimensions.

        Examples
        --------
        Get the size of the client area::

            clientSize = win.frameBufferSize / win.getContentScaleFactor()

        Get the framebuffer size from the client size::

            frameBufferSize = win.clientSize * win.getContentScaleFactor()

        Convert client (window) to framebuffer pixel coordinates (eg., a mouse
        coordinate, vertices, etc.)::

            # `mousePosXY` is an array ...
            frameBufferXY = mousePosXY * win.getContentScaleFactor()
            # you can also use the attribute ...
            frameBufferXY = mousePosXY * win.contentScaleFactor

        Notes
        -----
        * This value is only valid after the window has been fully realized.

        """
        # this might be accessed at lots of points, probably shouldn't compute
        # this all the time
        if self._contentScaleFactor is not None:
            return self._contentScaleFactor

        sx = self.frameBufferSize[0] / float(self.clientSize[0])
        sy = self.frameBufferSize[1] / float(self.clientSize[1])

        if sx != sy:  # messed up DPI settings return 1.0 and show warning
            self._contentScaleFactor = 1.0
        else:
            self._contentScaleFactor = sx

        return self._contentScaleFactor

    @property
    def contentScaleFactor(self):
        """Scaling factor (`float`) to use when drawing to the backbuffer to
        convert framebuffer to client coordinates.

        See Also
        --------
        getContentScaleFactor

        """
        return self.getContentScaleFactor()

    @property
    def pixScaleFactor(self):
        """Number of framebuffer pixels per 'pix' unit (`float`).

        When using `useRetina=True`, 'pix' units are window coordinates (points)
        rather than framebuffer pixels, so this is the content scale factor of
        the display (e.g. 2.0 on Retina displays). Otherwise this is 1.0.

        See Also
        --------
        getContentScaleFactor

        """
        return self.getContentScaleFactor() if self.useRetina else 1.0

    @property
    def aspect(self):
        """Aspect ratio of the current viewport (width / height)."""
        return self._viewport[2] / float(self._viewport[3])

    @property
    def ambientLight(self):
        """Ambient light color for the scene [r, g, b, a]. Values range from 0.0
        to 1.0. Only applicable if `useLights` is `True`.

        Examples
        --------
        Setting the ambient light color::

            win.ambientLight = [0.5, 0.5, 0.5]

            # don't do this!!!
            win.ambientLight[0] = 0.5
            win.ambientLight[1] = 0.5
            win.ambientLight[2] = 0.5

        """
        # TODO - use signed color and colorspace instead
        return self._ambientLight[:3]

    @ambientLight.setter
    def ambientLight(self, value):
        self._ambientLight[:3] = value
        GL.glLightModelfv(GL.GL_LIGHT_MODEL_AMBIENT,
                          numpy.ctypeslib.as_ctypes(self._ambientLight))

    @property
    def lights(self):
        """Scene lights.

        This is specified as an array of `~psychopy.visual.LightSource`
        objects. If a single value is given, it will be converted to a `list`
        before setting. Set `useLights` to `True` before rendering to enable
        lighting/shading on subsequent objects. If `lights` is `None` or an
        empty `list`, no lights will be enabled if `useLights=True`, however,
        the scene ambient light set with `ambientLight` will be still be used.

        Examples
        --------
        Create a directional light source and add it to scene lights::

            dirLight = gltools.LightSource((0., 1., 0.), lightType='directional')
            win.lights = dirLight  # `win.lights` will be a list when accessed!

        Multiple lights can be specified by passing values as a list::

            myLights = [gltools.LightSource((0., 5., 0.)),
                        gltools.LightSource((-2., -2., 0.))
            win.lights = myLights

        """
        return self._lights

    @lights.setter
    def lights(self, value):
        # if None or empty list, disable all lights
        if value is None or not value:
            for index in range(self._nLights):
                GL.glDisable(GL.GL_LIGHT0 + index)

            self._nLights = 0  # set number of lights to zero
            self._lights = value

            return

        # set the lights and make sure it's a list if a single value was passed
        self._lights = value if isinstance(value, (list, tuple,)) else [value]

        # disable excess lights if less lights were specified this time
        oldNumLights = self._nLights
        self._nLights = len(self._lights)  # number of lights enabled
        if oldNumLights > self._nLights:
            for index in range(self._nLights, oldNumLights):
                GL.glDisable(GL.GL_LIGHT0 + index)

        # Setup legacy lights, new spec shader programs should access the
        # `lights` attribute directly to setup lighting uniforms.
        # The index of the lights is defined by the order it appears in
        # `self._lights`.
        for index, light in enumerate(self._lights):
            enumLight = GL.GL_LIGHT0 + index

            # convert data in light class to ctypes
            pos = numpy.ctypeslib.as_ctypes(light.pos)
            diffuse = numpy.ctypeslib.as_ctypes(light._diffuseRGB)
            specular = numpy.ctypeslib.as_ctypes(light._specularRGB)
            ambient = numpy.ctypeslib.as_ctypes(light._ambientRGB)

            # pass values to OpenGL
            GL.glLightfv(enumLight, GL.GL_POSITION, pos)
            GL.glLightfv(enumLight, GL.GL_DIFFUSE, diffuse)
            GL.glLightfv(enumLight, GL.GL_SPECULAR, specular)
            GL.glLightfv(enumLight, GL.GL_AMBIENT, ambient)

            constant, linear, quadratic = light._kAttenuation
            GL.glLightf(enumLight, GL.GL_CONSTANT_ATTENUATION, constant)
            GL.glLightf(enumLight, GL.GL_LINEAR_ATTENUATION, linear)
            GL.glLightf(enumLight, GL.GL_QUADRATIC_ATTENUATION, quadratic)

            # enable the light
            GL.glEnable(enumLight)

    @property
    def useLights(self):
        """Enable scene lighting.

        Lights will be enabled if using legacy OpenGL lighting. Stimuli using
        shaders for lighting should check if `useLights` is `True` since this
        will have no effect on them, and disable or use a no lighting shader
        instead. Lights will be transformed to the current view matrix upon
        setting to `True`.

        Lights are transformed by the present `GL_MODELVIEW` matrix. Setting
        `useLights` will result in their positions being transformed by it.
        If you want lights to appear at the specified positions in world space,
        make sure the current matrix defines the view/eye transformation when
        setting `useLights=True`.

        This flag is reset to `False` at the beginning of each frame. Should be
        `False` if rendering 2D stimuli or else the colors will be incorrect.
        """
        return self._useLights

    @useLights.setter
    def useLights(self, value):
        self._useLights = value

        # Light positions are transformed by the current modelview matrix when
        # set, so update them for the current view. Shaders read positions from
        # `gl_LightSource`, otherwise lights stay wherever the modelview put
        # them when `lights` was assigned (eg. before `setPerspectiveView`).
        if self._useLights and self._lights:
            for index, light in enumerate(self._lights):
                pos = numpy.ctypeslib.as_ctypes(light.pos)
                GL.glLightfv(GL.GL_LIGHT0 + index, GL.GL_POSITION, pos)

    def updateLights(self, index=None):
        """Explicitly update scene lights if they were modified.

        This is required if modifications to objects referenced in `lights` have
        been changed since assignment. If you removed or added items of `lights`
        you must refresh all of them.

        Parameters
        ----------
        index : int, optional
            Index of light source in `lights` to update. If `None`, all lights
            will be refreshed.

        Examples
        --------
        Call `updateLights` if you modified lights directly like this::

            win.lights[1].diffuseColor = [1., 0., 0.]
            win.updateLights(1)

        """
        if self._lights is None:
            return  # nop if there are no lights

        if index is None:
            self.lights = self._lights
        else:
            if index > len(self._lights) - 1:
                raise IndexError('Invalid index for `lights`.')

            enumLight = GL.GL_LIGHT0 + index

            # light object to modify
            light = self._lights[index]

            # convert data in light class to ctypes
            # pos = numpy.ctypeslib.as_ctypes(light.pos)
            diffuse = numpy.ctypeslib.as_ctypes(light.diffuse)
            specular = numpy.ctypeslib.as_ctypes(light.specular)
            ambient = numpy.ctypeslib.as_ctypes(light.ambient)

            # pass values to OpenGL
            # GL.glLightfv(enumLight, GL.GL_POSITION, pos)
            GL.glLightfv(enumLight, GL.GL_DIFFUSE, diffuse)
            GL.glLightfv(enumLight, GL.GL_SPECULAR, specular)
            GL.glLightfv(enumLight, GL.GL_AMBIENT, ambient)

    def resetViewport(self):
        """Reset the viewport to cover the whole framebuffer.

        Set the viewport to match the dimensions of the back buffer or
        framebuffer (if `useFBO=True`). The scissor rectangle is also set to
        match the dimensions of the viewport.

        """
        # use the framebuffer size here, not the window size (hi-dpi compat)
        bufferWidth, bufferHeight = self.frameBufferSize
        self.scissor = self.viewport = [0, 0, bufferWidth, bufferHeight]

    @property
    def viewport(self):
        """Viewport rectangle (x, y, w, h) for the current draw buffer.

        Values `x` and `y` define the origin, and `w` and `h` the size of the
        rectangle in pixels.

        This is typically set to cover the whole buffer, however it can be
        changed for applications like multi-view rendering. Stimuli will draw
        according to the new shape of the viewport, for instance and stimulus
        with position (0, 0) will be drawn at the center of the viewport, not
        the window.

        Examples
        --------
        Constrain drawing to the left and right halves of the screen, where
        stimuli will be drawn centered on the new rectangle. Note that you need
        to set both the `viewport` and the `scissor` rectangle::

            x, y, w, h = win.frameBufferSize  # size of the framebuffer
            win.viewport = win.scissor = [x, y, w / 2.0, h]
            # draw left stimuli ...

            win.viewport = win.scissor = [x + (w / 2.0), y, w / 2.0, h]
            # draw right stimuli ...

            # restore drawing to the whole screen
            win.viewport = win.scissor = [x, y, w, h]

        """
        return self._viewport

    @viewport.setter
    def viewport(self, value):
        # Unpack to Python ints for the GL call. Passing the numpy array
        # through means pyglet converts each numpy scalar individually, which
        # is slower than converting once here. NB - the GL state is not cached
        # for redundancy checks because several places (the legacy `TextBox`,
        # the backend resize handler, `gltools`) call `glViewport` directly.
        x, y, w, h = (int(i) for i in value)
        # (the backend may set the viewport before `__init__` has made this)
        lastViewport = getattr(self, '_viewport', None)
        resized = lastViewport is None or \
            (lastViewport[2], lastViewport[3]) != (w, h)
        self._viewport = numpy.array((x, y, w, h), int)
        GL.glViewport(x, y, w, h)

        # The view is offset in normalised units, which depend on the size of
        # the window, so the offset is worked out again to keep `viewPos`
        # meaning the same thing in the window's units.
        if resized and self.__dict__.get('viewPos') is not None:
            self._viewPosNorm = self.viewPos

    @property
    def scissor(self):
        """Scissor rectangle (x, y, w, h) for the current draw buffer.

        Values `x` and `y` define the origin, and `w` and `h` the size
        of the rectangle in pixels. The scissor operation is only active
        if `scissorTest=True`.

        Usually, the scissor and viewport are set to the same rectangle
        to prevent drawing operations from `spilling` into other regions
        of the screen. For instance, calling `clearBuffer` will only
        clear within the scissor rectangle.

        Setting the scissor rectangle but not the viewport will restrict
        drawing within the defined region (like a rectangular aperture),
        not changing the positions of stimuli.

        """
        return self._scissor

    @scissor.setter
    def scissor(self, value):
        # see `viewport` above
        x, y, w, h = (int(i) for i in value)
        self._scissor = numpy.array((x, y, w, h), int)
        GL.glScissor(x, y, w, h)

    @property
    def scissorTest(self):
        """`True` if scissor testing is enabled."""
        return self._scissorTest

    @scissorTest.setter
    def scissorTest(self, value):
        if value is True:
            GL.glEnable(GL.GL_SCISSOR_TEST)
        elif value is False:
            GL.glDisable(GL.GL_SCISSOR_TEST)
        else:
            raise TypeError("Value must be boolean.")

        self._scissorTest = value

    @property
    def stencilTest(self):
        """`True` if stencil testing is enabled."""
        return self._stencilTest

    @stencilTest.setter
    def stencilTest(self, value):
        if value is True:
            GL.glEnable(GL.GL_STENCIL_TEST)
        elif value is False:
            GL.glDisable(GL.GL_STENCIL_TEST)
        else:
            raise TypeError("Value must be boolean.")

        self._stencilTest = value

    @property
    def nearClip(self):
        """Distance to the near clipping plane in meters."""
        return self._nearClip

    @nearClip.setter
    def nearClip(self, value):
        self._nearClip = value

    @property
    def farClip(self):
        """Distance to the far clipping plane in meters."""
        return self._farClip

    @farClip.setter
    def farClip(self, value):
        self._farClip = value

    @property
    def projectionMatrix(self):
        """Projection matrix defined as a 4x4 numpy array."""
        return self._projectionMatrix

    @projectionMatrix.setter
    def projectionMatrix(self, value):
        value = numpy.asarray(value)
        assert value.shape == (4, 4)
        # Copy into the existing buffer rather than rebinding. A rebind would
        # invalidate `_projectionMatrixPtr` and could leave a non-contiguous or
        # non-`float32` array behind, which the GL calls would misread.
        self._projectionMatrix[:, :] = value
        self._projectionMatrixNeedsUpdate = True  # no longer the default

    @property
    def viewMatrix(self):
        """View matrix defined as a 4x4 numpy array."""
        return self._viewMatrix

    @viewMatrix.setter
    def viewMatrix(self, value):
        value = numpy.asarray(value)
        assert value.shape == (4, 4)
        # see `projectionMatrix` above for why this is written in-place
        self._viewMatrix[:, :] = value
        self._viewMatrixNeedsUpdate = True  # no longer the default

    @property
    def eyeOffset(self):
        """Eye offset in centimeters.

        This value is used by `setPerspectiveView` to apply a lateral
        offset to the view, therefore it must be set prior to calling it. Use a
        positive offset for the right eye, and a negative one for the left.
        Offsets should be the distance to from the middle of the face to the
        center of the eye, or half the inter-ocular distance.

        """
        return self._eyeOffset * 100.0

    @eyeOffset.setter
    def eyeOffset(self, value):
        self._eyeOffset = value / 100.0

    @property
    def convergeOffset(self):
        """Convergence offset from monitor in centimeters.

        This is value corresponds to the offset from screen plane to set the
        convergence plane (or point for `toe-in` projections). Positive offsets
        move the plane farther away from the viewer, while negative offsets
        nearer. This value is used by `setPerspectiveView` and should be set
        before calling it to take effect.

        Notes
        -----
        * This value is only applicable for `setToeIn` and `setOffAxisView`.

        """
        return self._convergeOffset * 100.0

    @convergeOffset.setter
    def convergeOffset(self, value):
        self._convergeOffset = value / 100.0

    def _clearDepthBuffer(self):
        """Clear the depth buffer.
        """
        oldDepthMask = self.depthMask
        GL.glDepthMask(GL.GL_TRUE)
        GL.glClear(GL.GL_DEPTH_BUFFER_BIT)

        if oldDepthMask is False:   # return to old state if needed
            GL.glDepthMask(GL.GL_FALSE)

    def _getFrustumScreen(self):
        """Get the physical size of the area being drawn to, for computing
        perspective projections.

        Returns
        -------
        tuple
            Distance to the screen and width of the area being drawn to in
            meters, and the aspect ratio of the area.

        """
        scrDistM = 0.5 if self.scrDistCM is None else self.scrDistCM / 100.0
        scrWidthM = 0.5 if self.scrWidthCM is None else self.scrWidthCM / 100.0

        # Not in full screen mode? Need to compute the dimensions of the display
        # area to ensure disparities are correct even when in windowed-mode.
        # The width of the screen in pixels is in 'pix' units, which are bigger
        # than the framebuffer pixels `size` is in on high DPI (e.g. Retina)
        # displays. If it isn't known, the window is taken to fill the screen.
        aspect = self.size[0] / self.size[1]
        if not self._isFullScr and self.scrWidthPIX:
            widthPix = self.size[0] / self.pixScaleFactor
            scrWidthM = (widthPix / self.scrWidthPIX) * scrWidthM

        return scrDistM, scrWidthM, aspect

    def setOffAxisView(self, applyTransform=True, clearDepth=True):
        """Set an off-axis projection.

        Create an off-axis projection for subsequent rendering calls. Sets the
        `viewMatrix` and `projectionMatrix` accordingly so the scene origin is
        on the screen plane. If `eyeOffset` is correct and the view distance and
        screen size is defined in the monitor configuration, the resulting view
        will approximate `ortho-stereo` viewing.

        The convergence plane can be adjusted by setting `convergeOffset`. By
        default, the convergence plane is set to the screen plane. Any points
        on the screen plane will have zero disparity.

        Parameters
        ----------
        applyTransform : bool
            Apply transformations after computing them in immediate mode. Same
            as calling :py:attr:`~Window.applyEyeTransform()` afterwards.
        clearDepth : bool, optional
            Clear the depth buffer.

        """
        scrDistM, scrWidthM, aspect = self._getFrustumScreen()

        frustum = viewtools.computeFrustum(
            scrWidthM,  # width of screen
            aspect,  # aspect ratio
            scrDistM,  # distance to screen
            eyeOffset=self._eyeOffset,
            convergeOffset=self._convergeOffset,
            nearClip=self._nearClip,
            farClip=self._farClip)

        # Write through `out` so the result lands in the existing `float32`
        # buffer. Letting `viewtools` allocate would yield a `float64` array,
        # which `applyEyeTransform` would then misread as `float32`.
        viewtools.perspectiveProjectionMatrix(
            *frustum, out=self._projectionMatrix)

        # translate away from screen
        self._viewMatrix[:, :] = IDENTITY_MATRIX4
        self._viewMatrix[0, 3] = -self._eyeOffset  # apply eye offset
        self._viewMatrix[2, 3] = -scrDistM  # displace scene away from viewer

        # these are no longer the default matrices
        self._projectionMatrixNeedsUpdate = True
        self._viewMatrixNeedsUpdate = True

        if applyTransform:
            self.applyEyeTransform(clearDepth=clearDepth)

    def setToeInView(self, applyTransform=True, clearDepth=True):
        """Set toe-in projection.

        Create a toe-in projection for subsequent rendering calls. Sets the
        `viewMatrix` and `projectionMatrix` accordingly so the scene origin is
        on the screen plane. The value of `convergeOffset` will define the
        convergence point of the view, which is offset perpendicular to the
        center of the screen plane. Points falling on a vertical line at the
        convergence point will have zero disparity.

        Parameters
        ----------
        applyTransform : bool
            Apply transformations after computing them in immediate mode. Same
            as calling :py:attr:`~Window.applyEyeTransform()` afterwards.
        clearDepth : bool, optional
            Clear the depth buffer.

        Notes
        -----
        * This projection mode is only 'correct' if the viewer's eyes are
          converged at the convergence point. Due to perspective, this
          projection introduces vertical disparities which increase in magnitude
          with eccentricity. Use `setOffAxisView` if you want to display
          something the viewer can look around the screen comfortably.

        """
        scrDistM, scrWidthM, aspect = self._getFrustumScreen()

        frustum = viewtools.computeFrustum(
            scrWidthM,  # width of screen
            aspect,  # aspect ratio
            scrDistM,  # distance to screen
            nearClip=self._nearClip,
            farClip=self._farClip)

        # see `setOffAxisView` for why these are written through `out`
        viewtools.perspectiveProjectionMatrix(
            *frustum, out=self._projectionMatrix)

        # translate away from screen
        eyePos = (self._eyeOffset, 0.0, scrDistM)
        convergePoint = (0.0, 0.0, self.convergeOffset)
        viewtools.lookAt(eyePos, convergePoint, out=self._viewMatrix)

        # these are no longer the default matrices
        self._projectionMatrixNeedsUpdate = True
        self._viewMatrixNeedsUpdate = True

        if applyTransform:
            self.applyEyeTransform(clearDepth=clearDepth)

    def setPerspectiveView(self, applyTransform=True, clearDepth=True):
        """Set the projection and view matrix to render with perspective.

        Matrices are computed using values specified in the monitor
        configuration with the scene origin on the screen plane. Calculations
        assume units are in meters. If `eyeOffset != 0`, the view will be
        transformed laterally, however the frustum shape will remain the
        same.

        Note that the values of :py:attr:`~Window.projectionMatrix` and
        :py:attr:`~Window.viewMatrix` will be replaced when calling this
        function.

        Parameters
        ----------
        applyTransform : bool
            Apply transformations after computing them in immediate mode. Same
            as calling :py:attr:`~Window.applyEyeTransform()` afterwards if
            `False`.
        clearDepth : bool, optional
            Clear the depth buffer.

        """
        # NB - we should eventually compute these matrices lazily since they may
        # not change over the course of an experiment under most circumstances.
        #
        scrDistM, scrWidthM, aspect = self._getFrustumScreen()

        frustum = viewtools.computeFrustum(
            scrWidthM,  # width of screen
            aspect,  # aspect ratio
            scrDistM,  # distance to screen
            nearClip=self._nearClip,
            farClip=self._farClip)

        viewtools.perspectiveProjectionMatrix(
            *frustum, out=self._projectionMatrix)

        # translate away from screen
        self._viewMatrix[:, :] = IDENTITY_MATRIX4
        self._viewMatrix[0, 3] = -self._eyeOffset  # apply eye offset
        self._viewMatrix[2, 3] = -scrDistM  # displace scene away from viewer

        # these are no longer the default matrices
        self._projectionMatrixNeedsUpdate = True
        self._viewMatrixNeedsUpdate = True

        if applyTransform:
            self.applyEyeTransform(clearDepth=clearDepth)

    def setDefaultView(self, applyTransform=True, clearDepth=True):
        """Set the projection and view matrix to PsychoPy's default.

        This is the mode which is typically used for rendering 2D stimuli. It should
        be called prior to rendering any 2D stimuli if the projection has been
        changed.

        """
        # No `forceUpdate` here: the dirty flags already track whether the
        # stored matrices still hold the defaults, so an unchanged view costs
        # nothing to restore.
        self._updateDefaultProjectionMatrix()
        self._updateDefaultViewMatrix()

        if applyTransform:
            self.applyEyeTransform(clearDepth=clearDepth)

    def setOrthographicView(self, applyTransform=True, clearDepth=True):
        """Set the projection and view matrix to render with orthographic view.

        Orthographic projection is used to render 3D objects without perspective
        distortion. The scene origin is centered on the screen plane. The
        frustum is defined by the size of the window in pixels, with the origin
        at the center of the window. 2D stimuli are typically drawn using this
        projection.

        Note that the values of :py:attr:`~Window.projectionMatrix` and
        :py:attr:`~Window.viewMatrix` will be replaced when calling this
        function.

        Parameters
        ----------
        applyTransform : bool
            Apply transformations after computing them in immediate mode. Same
            as calling :py:attr:`~Window.applyEyeTransform()` afterwards if
            `False`.
        clearDepth : bool, optional
            Clear the depth buffer.

        """
        self._updateDefaultProjectionMatrix()
        self._updateDefaultViewMatrix()

        if applyTransform:
            self.applyEyeTransform(clearDepth=clearDepth)

    def _updateMatrixPointers(self):
        """Ensure the cached GL matrix pointers match the current buffers.

        `Window` always writes `projectionMatrix` and `viewMatrix` in-place, so
        the pointers derived in `__init__` normally stay valid for the life of
        the window. Subclasses (eg. :class:`~psychopy.visual.nnlvs.
        VisualSystemHD`) and user code may rebind the private attributes
        outright though, which would otherwise leave the cached pointers
        referring to the old buffers. Re-derive them when that happens,
        coercing to the contiguous `float32` layout the GL calls require.

        """
        if self._projectionMatrix is not self._projectionMatrixPtrSrc:
            self._projectionMatrix = self._projectionMatrixPtrSrc = \
                numpy.ascontiguousarray(self._projectionMatrix, numpy.float32)
            self._projectionMatrixPtr = self._projectionMatrix.ctypes.data_as(
                ctypes.POINTER(ctypes.c_float))

        if self._viewMatrix is not self._viewMatrixPtrSrc:
            self._viewMatrix = self._viewMatrixPtrSrc = \
                numpy.ascontiguousarray(self._viewMatrix, numpy.float32)
            self._viewMatrixPtr = self._viewMatrix.ctypes.data_as(
                ctypes.POINTER(ctypes.c_float))

    def applyEyeTransform(self, clearDepth=True):
        """Apply the current view and projection matrices.

        Matrices specified by attributes :py:attr:`~Window.viewMatrix` and
        :py:attr:`~Window.projectionMatrix` are applied using 'immediate mode'
        OpenGL functions. Subsequent drawing operations will be affected until
        :py:attr:`~Window.flip()` is called.

        All transformations in ``GL_PROJECTION`` and ``GL_MODELVIEW`` matrix
        stacks will be cleared (set to identity) prior to applying. After this 
        is called, the current matrix mode will be set to ``GL_MODELVIEW``.

        Parameters
        ----------
        clearDepth : bool
            Clear the depth buffer. This may be required prior to rendering 3D
            objects.

        Examples
        --------
        Using a custom view and projection matrix::

            # Must be called every frame since these values are reset after
            # `flip()` is called!
            win.viewMatrix = viewtools.lookAt( ... )
            win.projectionMatrix = viewtools.perspectiveProjectionMatrix( ... )
            win.applyEyeTransform()
            # draw 3D objects here ...

        """
        if self.USE_LEGACY_GL:
            self._updateMatrixPointers()

            # Apply the projection and view transformations. Loading the
            # matrices outright avoids the redundant multiply against identity
            # that `glLoadIdentity` + `glMultTransposeMatrixf` performed.
            GL.glMatrixMode(GL.GL_PROJECTION)
            GL.glLoadTransposeMatrixf(self._projectionMatrixPtr)

            GL.glMatrixMode(GL.GL_MODELVIEW)
            GL.glLoadTransposeMatrixf(self._viewMatrixPtr)

        oldDepthMask = self.depthMask
        if clearDepth:
            GL.glDepthMask(GL.GL_TRUE)
            GL.glClear(GL.GL_DEPTH_BUFFER_BIT)

            if oldDepthMask is False:   # return to old state if needed
                GL.glDepthMask(GL.GL_FALSE)

    def resetEyeTransform(self, clearDepth=True):
        """Restore the default projection and view settings to PsychoPy
        defaults. Call this prior to drawing 2D stimuli objects (i.e.
        GratingStim, ImageStim, Rect, etc.) if any eye transformations were
        applied for the stimuli to be drawn correctly.

        Parameters
        ----------
        clearDepth : bool
            Clear the depth buffer upon reset. This ensures successive draw
            commands are not affected by previous data written to the depth
            buffer. Default is `True`.

        Notes
        -----
        * Calling :py:attr:`~Window.flip()` automatically resets the view and
          projection to defaults. So you don't need to call this unless you are
          mixing 3D and 2D stimuli.

        Examples
        --------
        Going between 3D and 2D stimuli::

            # 2D stimuli can be drawn before setting a perspective projection
            win.setPerspectiveView()
            # draw 3D stimuli here ...
            win.resetEyeTransform()
            # 2D stimuli can be drawn here again ...
            win.flip()

        """
        # `setOrthographicView` applies the transform itself, so there is no
        # need to follow it with `applyEyeTransform`.
        self.setOrthographicView(applyTransform=True, clearDepth=clearDepth)

    def coordToRay(self, screenXY):
        """Convert a screen coordinate to a direction vector.

        Takes a screen/window coordinate and computes a vector which projects
        a ray from the viewpoint through it (line-of-sight). Any 3D point
        touching the ray will appear at the screen coordinate.

        Uses the current `viewport` and `projectionMatrix` to calculate the
        vector. The vector is in eye-space, where the origin of the scene is
        centered at the viewpoint and the forward direction aligned with the -Z
        axis. A ray of (0, 0, -1) results from a point at the very center of the
        screen assuming symmetric frustums.

        Note that if you are using a flipped/mirrored view, you must invert your
        supplied screen coordinates (`screenXY`) prior to passing them to this
        function.

        Parameters
        ----------
        screenXY : array_like
            X, Y screen coordinate. Must be in units of the window.

        Returns
        -------
        ndarray
            Normalized direction vector [x, y, z].

        Examples
        --------
        Getting the direction vector between the mouse cursor and the eye::

            mx, my = mouse.getPos()
            dir = win.coordToRay((mx, my))

        Set the position of a 3D stimulus object using the mouse, constrained to
        a plane. The object origin will always be at the screen coordinate of
        the mouse cursor::

            # the eye position in the scene is defined by a rigid body pose
            win.viewMatrix = camera.getViewMatrix()
            win.applyEyeTransform()

            # get the mouse location and calculate the intercept
            mx, my = mouse.getPos()
            ray = win.coordToRay([mx, my])
            result = intersectRayPlane(   # from mathtools
                orig=camera.pos,
                dir=camera.transformNormal(ray),
                planeOrig=(0, 0, -10),
                planeNormal=(0, 1, 0))

            # if result is `None`, there is no intercept
            if result is not None:
                pos, dist = result
                objModel.thePose.pos = pos
            else:
                objModel.thePose.pos = (0, 0, -10)  # plane origin

        If you don't define the position of the viewer with a `RigidBodyPose`,
        you can obtain the appropriate eye position and rotate the ray by doing
        the following::

            pos = numpy.linalg.inv(win.viewMatrix)[:3, 3]
            ray = win.coordToRay([mx, my]).dot(win.viewMatrix[:3, :3])
            # then ...
            result = intersectRayPlane(
                orig=pos,
                dir=ray,
                planeOrig=(0, 0, -10),
                planeNormal=(0, 1, 0))

        """
        scrX, scrY = self._windowUnitsToBufferPix(screenXY)

        return viewtools.cursorToRay(
            scrX, scrY, self.size, self.viewport, self.projectionMatrix)

    def getMouseRay(self, pos=None):
        """Get a ray from the viewer through the mouse cursor, in scene
        coordinates.

        The ray can be used to find what is under the mouse in a 3D scene, by
        passing it to the ray intersection functions in
        :mod:`~psychopy.tools.mathtools` (e.g.
        :func:`~psychopy.tools.mathtools.intersectRaySphere`) or methods of 3D
        stimuli (e.g. `getRayIntersectBounds`).

        The ray is computed using the current `projectionMatrix`, `viewMatrix`
        and `viewport`, so the view should be set (e.g. by calling
        :meth:`setPerspectiveView`) before calling this.

        Parameters
        ----------
        pos : array_like or None
            Position `(x, y)` in the units of the window to cast the ray
            through. If `None`, the current position of the mouse is used.

        Returns
        -------
        tuple
            Origin and direction of the ray as arrays `[x, y, z]`. The origin
            is the position of the viewer. For orthographic projections, where
            rays are parallel, it's the point under `pos` on the near clipping
            plane. The direction is normalized.

        See Also
        --------
        coordToRay : Get the direction of the ray relative to the viewer.

        Examples
        --------
        Check if the mouse is over a sphere::

            win.setPerspectiveView()
            rayOrig, rayDir = win.getMouseRay()
            if sphere.getRayIntersectSphere(rayOrig, rayDir) is not None:
                print('the mouse is over the sphere')

        Get the point on the floor (the plane where `y=0`) under the mouse::

            rayOrig, rayDir = win.getMouseRay()
            result = mathtools.intersectRayPlane(
                rayOrig, rayDir, (0, 0, 0), (0, 1, 0))
            if result is not None:
                pointOnFloor, distance = result

        """
        if pos is None:
            pos = self._mouse.getPos()

        x, y = self._windowUnitsToBufferPix(pos)

        # normalized device coordinates of the points under `pos` on the near
        # and far clipping planes, transformed back into the scene
        ndcX = 2. * (x + self.size[0] / 2. - self.viewport[0]) / \
            self.viewport[2] - 1.
        ndcY = 2. * (y + self.size[1] / 2. - self.viewport[1]) / \
            self.viewport[3] - 1.
        near, far = mathtools.reverseProject(
            numpy.array([[ndcX, ndcY, -1.], [ndcX, ndcY, 1.]]),
            self.viewMatrix,
            self.projectionMatrix)

        rayDir = mathtools.normalize(far - near)
        if mathtools.isAffine(self.projectionMatrix):  # orthographic
            rayOrig = near
        else:  # perspective, all rays start at the viewer
            rayOrig = mathtools.invertMatrix(self.viewMatrix)[:3, 3]

        return numpy.asarray(rayOrig, dtype=float), rayDir

    def _windowUnitsToBufferPix(self, pos):
        """Convert a position in the units of the window to framebuffer pixels,
        relative to the center of the window.

        These differ from 'pix' units on high DPI (e.g. Retina) displays.

        Parameters
        ----------
        pos : array_like
            Position `(x, y)` in the units of the window.

        Returns
        -------
        ndarray
            Position `(x, y)` in framebuffer pixels.

        """
        pix = convertToPix(
            numpy.zeros((2,)), numpy.asarray(pos, dtype=float),
            units=self.units, win=self)[:2]

        # 'pix' units are window coordinates on high DPI (e.g. Retina) displays
        return pix * self.pixScaleFactor

    def _pixRectToBufferRect(self, pos, size):
        """Convert a region given in 'pix' units to the framebuffer pixels it
        covers, as needed by :py:attr:`~Window._getPixels()`.

        These differ from 'pix' units on high DPI (e.g. Retina) displays.

        Parameters
        ----------
        pos : array_like
            Position `(x, y)` of the center of the region in 'pix' units.
        size : array_like
            Size `(w, h)` of the region in 'pix' units.

        Returns
        -------
        tuple
            The region as `(left, bottom, w, h)` in framebuffer pixels, with
            the origin at the bottom left of the window.

        """
        # 'pix' units are window coordinates on high DPI (e.g. Retina) displays
        left, bottom = \
            numpy.asarray(pos, dtype=float) * self.pixScaleFactor + \
            numpy.asarray(self.size) / 2.0
        w, h = numpy.asarray(size, dtype=float) * self.pixScaleFactor

        return int(left - w / 2), int(bottom - h / 2), int(w), int(h)

    def getMovieFrame(self, buffer='front'):
        """Capture the current Window as an image.

        Saves to stack for :py:attr:`~Window.saveMovieFrames()`. As of v1.81.00
        this also returns the frame as a PIL image

        This can be done at any time (usually after a :py:attr:`~Window.flip()`
        command).

        Frames are stored in memory until a :py:attr:`~Window.saveMovieFrames()`
        command is issued. You can issue :py:attr:`~Window.getMovieFrame()` as
        often as you like and then save them all in one go when finished.

        The back buffer will return the frame that hasn't yet been 'flipped'
        to be visible on screen but has the advantage that the mouse and any
        other overlapping windows won't get in the way.

        The default front buffer is to be called immediately after a
        :py:attr:`~Window.flip()` and gives a complete copy of the screen at the
        window's coordinates.

        Parameters
        ----------
        buffer : str, optional
            Buffer to capture.

        Returns
        -------
        Image
            Buffer pixel contents as a PIL/Pillow image object.

        """
        im = self._getFrame(buffer=buffer)
        self.movieFrames.append(im)
        return im

    def _clampRectToBuffer(self, left, bottom, w, h):
        """Crop a region to the part of it which is actually on the window.

        `glReadPixels` leaves pixels outside the buffer untouched rather than
        refusing to read them, so a region running off the edge of the window
        comes back padded with whatever the destination array held. Cropping
        first means the caller is given the pixels which exist and nothing
        else, which matters for callers averaging the region: padding averaged
        in as black would report a bright patch as dimmer than it is.

        Parameters
        ----------
        left, bottom : int
            Bottom left corner of the region in pixels, with the origin at the
            bottom left of the window.
        w, h : int
            Size of the region in pixels.

        Returns
        -------
        tuple
            The region as `(left, bottom, w, h)`, cropped to the window.

        Raises
        ------
        ValueError
            If nothing is left of the region, either because it was empty to
            begin with or because it lies off the window entirely. There are no
            pixels to give back in that case, and an empty array would only
            turn up later as a `nan` average.

        """
        # Cropped against the framebuffer rather than `size`, which is the
        # viewport: a window rendering into part of its buffer still has the
        # whole buffer there to be read.
        bufferWidth, bufferHeight = self.frameBufferSize

        # crop against each edge, keeping the corner where it is if the region
        # starts inside the window
        cropLeft = max(left, 0)
        cropBottom = max(bottom, 0)
        cropWidth = min(left + w, int(bufferWidth)) - cropLeft
        cropHeight = min(bottom + h, int(bufferHeight)) - cropBottom

        if cropWidth <= 0 or cropHeight <= 0:
            raise ValueError(
                "Cannot read pixels from the region (left={}, bottom={}, w={}, "
                "h={}) of a {}x{} window, since none of it is on the "
                "window.".format(
                    left, bottom, w, h, int(bufferWidth), int(bufferHeight)))

        if (cropLeft, cropBottom, cropWidth, cropHeight) != (left, bottom, w, h):
            # A caller reading the same region every frame would log this on
            # each one, so an identical warning is only logged once.
            warningKey = (left, bottom, w, h, int(bufferWidth),
                          int(bufferHeight))
            if warningKey != self._lastPixelRectWarning:
                self._lastPixelRectWarning = warningKey
                logging.warning(
                    "The region (left={}, bottom={}, w={}, h={}) runs off a "
                    "{}x{} window, so only the {}x{} of it which is on the "
                    "window has been read.".format(
                        left, bottom, w, h, int(bufferWidth),
                        int(bufferHeight), cropWidth, cropHeight))

        return cropLeft, cropBottom, cropWidth, cropHeight

    def _getPixels(self, rect=None, buffer='front', includeAlpha=True,
                   makeLum=False, flipVert=False):
        """Return an array of pixel values from the current window buffer or
        sub-region.

        Parameters
        ----------
        rect : tuple[int], optional
            The region of the window to capture in pixel coordinates (left,
            bottom, width, height), with the origin at the bottom left of the
            window. If `None`, the whole window is captured. A region running
            off the edge of the window is cropped to the part which is on it,
            so the array which comes back may be smaller than the region asked
            for.
        buffer : str, optional
            Buffer to capture.
        includeAlpha : bool, optional
            Include the alpha channel in the returned array. Default is `True`.
            Ignored when `makeLum` is `True`, since luminance has no alpha.
        makeLum : bool, optional
            Convert the RGB values to luminance values. Values are rounded to
            the nearest integer. Default is `False`.
        flipVert : bool, optional
            Turn the rows the right way up for an image, so that the first one
            is the top of the window rather than the bottom. Default is
            `False`, which hands the rows back in the order OpenGL reads them.
            See the note under *Returns*.

        Returns
        -------
        ndarray
            Pixel values as a 3D array of shape (height, width, channels). If
            `includeAlpha` is `False`, the array will have shape (height, width,
            3). If `makeLum` is `True`, the array will have shape (height,
            width).

            Rows run up from the bottom of the window, which is where OpenGL's
            origin is and the same end `rect` is measured from. As an image
            that is upside down, so pass `flipVert=True` to get the rows the
            way round an image wants them, which is what `_getFrame()` does.
            Either way the flip is a view, so it costs nothing to ask for.

        Raises
        ------
        ValueError
            If `buffer` is not `'front'` or `'back'`, or if `rect` selects no
            pixels, which happens when it is empty or lies off the window
            entirely.

        Examples
        --------
        Get the pixel values of the whole window::

            pix = win._getPixels()

        Get pixel values and convert to luminance and get average::

            pix = win._getPixels(makeLum=True)
            average = pix.mean()

        Get the window as an image, rows running down from the top::

            pix = win._getPixels(includeAlpha=False, flipVert=True)

        """
        if buffer not in ('front', 'back'):
            raise ValueError("Requested read from buffer '{}' but should be "
                             "'front' or 'back'".format(buffer))

        if rect:
            # box corners in pix
            left, bottom, w, h = (int(val) for val in rect)
        else:
            # The whole framebuffer rather than `size`, which is the viewport:
            # asking for the whole window should not give back only the part of
            # it a narrowed viewport draws into.
            left = bottom = 0
            w, h = (int(dim) for dim in self.frameBufferSize)

        left, bottom, w, h = self._clampRectToBuffer(left, bottom, w, h)

        # What is bound now, so that reading the window leaves the GL state as
        # it found it. Which buffer a framebuffer reads from is part of that
        # framebuffer's own state, so the framebuffer is put back first and the
        # read buffer after it.
        prevFBO = GL.GLint()
        GL.glGetIntegerv(GL.GL_FRAMEBUFFER_BINDING, ctypes.byref(prevFBO))
        prevReadBuffer = GL.GLint()
        GL.glGetIntegerv(GL.GL_READ_BUFFER, ctypes.byref(prevReadBuffer))

        try:
            # do the reading of the pixels
            if buffer == 'back' and self.useFBO:
                # a multisampled framebuffer can't be read from directly
                if self._frameBufferResolve is not None:
                    self._resolveFrameBuffer()
                    GL.glBindFramebuffer(
                        GL.GL_READ_FRAMEBUFFER, self._frameBufferResolve)
                GL.glReadBuffer(GL.GL_COLOR_ATTACHMENT0)
            elif buffer == 'back':
                GL.glReadBuffer(GL.GL_BACK)
            else:  # front
                if self.useFBO:
                    GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, 0)
                GL.glReadBuffer(GL.GL_FRONT)

            # Read straight into the array which is handed back. `glReadPixels`
            # fills every pixel of the region, so the buffer does not need to
            # be cleared first, and clearing one the size of a window is far
            # from free.
            toReturn = numpy.empty((h, w, 4), dtype=numpy.uint8)
            GL.glReadPixels(
                left, bottom, w, h,
                GL.GL_RGBA,
                GL.GL_UNSIGNED_BYTE,
                toReturn.ctypes.data_as(ctypes.POINTER(GL.GLubyte)))
        finally:
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, prevFBO.value)
            GL.glReadBuffer(prevReadBuffer.value)

        # Convert to luminance if requested, before any alpha channel is
        # sliced off: luminance ignores alpha anyway, and the conversion is
        # fastest given the whole buffer as it was read. Flipping afterwards
        # also leaves a quarter as many bytes to turn around.
        if makeLum:
            toReturn = _rgbToLuminance(toReturn)
        elif not includeAlpha:
            # if we want the color data without an alpha channel, we need to
            # convert the data to a numpy array and remove the alpha channel
            toReturn = toReturn[:, :, :3]  # remove alpha channel

        if flipVert:
            # OpenGL counts rows from the bottom of the window, so what
            # `glReadPixels` wrote is upside down as an image. `[::-1]` is a
            # view, so nothing is copied to turn it up the right way.
            toReturn = toReturn[::-1]

        return toReturn

    def _getFrame(self, rect=None, buffer='front'):
        """Return the current Window as an image.

        Parameters
        ----------
        rect : array_like, optional
            Sub-region of the window to capture as `(left, top, right, bottom)`
            in normalised units, each running from `-1` to `1`. If `None`, the
            whole window is captured. Note that this is not the same as the
            `rect` `_getPixels()` takes, which is in pixels.
        buffer : str, optional
            Buffer to capture, either `'front'` or `'back'`.

        Returns
        -------
        Image
            Buffer pixel contents as a PIL/Pillow image object, in RGB.

        """
        if rect:
            # The region in pixels, which is what `_getPixels()` reads. The
            # window's own height is measured from the bottom, so the rect's
            # bottom edge gives the corner to start from and its top edge the
            # far side.
            x, y = (int(dim) for dim in self.frameBufferSize)

            # box corners in pix
            left = int((rect[0] / 2. + 0.5) * x)
            bottom = int((rect[3] / 2. + 0.5) * y)
            w = int((rect[2] / 2. + 0.5) * x) - left
            h = int((rect[1] / 2. + 0.5) * y) - bottom
            pixRect = (left, bottom, w, h)
        else:
            pixRect = None

        # `flipVert` because OpenGL reads rows from the bottom of the window
        # up, which is upside down for an image
        colorData = self._getPixels(
            rect=pixRect, buffer=buffer, includeAlpha=False, flipVert=True)

        return Image.fromarray(colorData)

    @property
    def screenshot(self):
        return self._getFrame()

    def _openMovieWriter(self, fileName, frameSize, fps, codec=None,
                         encoderLib=None, encoderOpts=None):
        """Open a movie file writer to encode captured frames with.

        Which encoder library is available is a property of the installation
        rather than of the experiment, so when the caller has not asked for a
        particular one the preferred library is tried first and the others are
        used as fallbacks. A library which is asked for by name is not fallen
        back from, since silently encoding with something else would leave the
        caller's `encoderOpts` meaning something different.

        Parameters
        ----------
        fileName : str
            Name of the movie file to write, including path and extension.
        frameSize : tuple
            Size `(w, h)` in pixels of the frames the file will hold.
        fps : int or float
            Frame rate in frames per second the movie is written at.
        codec : str or None
            Codec to encode the video stream with, or `None` to leave the
            choice to the writer.
        encoderLib : str or None
            Encoder library to use, or `None` to use whichever is installed.
        encoderOpts : dict or None
            Options to pass to the encoder.

        Returns
        -------
        psychopy.tools.movietools.MovieWriter
            An open writer, ready to be handed frames.

        Raises
        ------
        ImportError
            If none of the candidate encoder libraries could be imported.

        """
        from psychopy.tools import movietools

        if encoderLib is not None:
            candidateLibs = [encoderLib]
        else:
            # preferred library first, then the rest as fallbacks in case it
            # is not installed
            candidateLibs = [movietools.PREFERRED_MOVIE_WRITER_LIB]
            candidateLibs += [
                lib for lib in (movietools.MOVIE_WRITER_LIB_FFPYPLAYER,
                                movietools.MOVIE_WRITER_LIB_PYAV,
                                movietools.MOVIE_WRITER_LIB_OPENCV)
                if lib not in candidateLibs]

        lastError = None
        for libName in candidateLibs:
            writerCls = movietools.getMovieWriterClass(libName)

            # OpenCV names codecs by FourCC code rather than by encoder name,
            # so it takes one through `encoderOpts` and warns about anything
            # passed as `codec`. Nothing to warn about when the codec is only
            # there as the default for the other writers.
            writerCodec = (
                None if writerCls is movietools.OpenCVMovieWriter else codec)

            movieWriter = writerCls(
                fileName,
                frameSize=frameSize,
                frameRate=fps,
                encoderOpts=encoderOpts,
                codec=writerCodec)

            try:
                movieWriter.open()
            except ImportError as err:
                # the library this writer encodes with is not installed, so
                # try the next one
                lastError = err
                logging.warning(
                    "Cannot write '{}' with the '{}' encoder library, it is "
                    "not installed.".format(fileName, libName))
                continue

            return movieWriter

        if len(candidateLibs) == 1:
            raise ImportError(
                "Cannot write '{}', the encoder library it was asked for, "
                "'{}', is not installed.".format(fileName, candidateLibs[0])
            ) from lastError

        raise ImportError(
            "Cannot write '{}', none of the encoder libraries PsychoPy writes "
            "movies with ({}) are installed.".format(
                fileName, ", ".join(repr(lib) for lib in candidateLibs))
        ) from lastError

    def _writeMovieFile(self, fileName, codec='libx264', fps=30,
                        encoderLib=None, encoderOpts=None):
        """Encode the captured frames into a movie file.

        Frames are handed to a `MovieWriter` from
        :mod:`psychopy.tools.movietools`, which is the same machinery
        :class:`~psychopy.hardware.camera.Camera` records with, so which
        encoder library does the work is a matter of asking for it.

        Captured frames are timestamped by their position in the stack rather
        than by when they were captured, since `getMovieFrame()` records only
        the frame itself. The movie therefore plays back at `fps` no matter how
        long the window actually took to draw the frames.

        Parameters
        ----------
        fileName : str
            Name of the movie file to write, including path and extension. The
            extension decides the container the movie is written to.
        codec : str or None
            Codec to encode the video stream with, named the way the encoder
            library names it, `'libx264'` or `'mpeg4'` for instance. If `None`,
            the writer's own default is used. Ignored by the OpenCV writer,
            which names codecs by FourCC code through
            ``encoderOpts['fourcc']`` instead.
        fps : int or float
            Frame rate in frames per second the movie is written at.
        encoderLib : str or None
            Encoder library to use, one of `'ffpyplayer'`, `'pyav'` or
            `'opencv'`. If `None`, `movietools.PREFERRED_MOVIE_WRITER_LIB` is
            used.
        encoderOpts : dict or None
            Options to pass to the encoder. Which options are understood
            depends on the encoder library; see the `MovieWriter` subclass for
            that library.

        """
        # The container's frame size is fixed when the file is opened, so the
        # first frame sets it and any frame which does not match it is skipped
        # below rather than handed to the encoder, which cannot take it.
        captureWidth, captureHeight = self.movieFrames[0].size

        # Movie frames are encoded as chroma-subsampled YUV, which cannot
        # express a frame with an odd number of rows or columns, and a window
        # is free to be any size at all. An odd edge is trimmed off rather than
        # left for the encoder to reject the whole recording over.
        frameWidth = captureWidth - (captureWidth % 2)
        frameHeight = captureHeight - (captureHeight % 2)

        cropped = (frameWidth, frameHeight) != (captureWidth, captureHeight)
        if cropped:
            logging.warning(
                "Window frames are {}x{}, which cannot be encoded as video, so "
                "'{}' is being written {}x{}.".format(
                    captureWidth, captureHeight, fileName, frameWidth,
                    frameHeight))

        movieWriter = self._openMovieWriter(
            fileName, frameSize=(frameWidth, frameHeight), fps=fps,
            codec=codec, encoderLib=encoderLib, encoderOpts=encoderOpts)

        try:
            for frameN, thisFrame in enumerate(self.movieFrames):
                if thisFrame.size != (captureWidth, captureHeight):
                    logging.warning(
                        "Frame {} of the movie being written to '{}' is {} "
                        "but the file holds {}x{} frames, so it has been left "
                        "out. Was the window resized while frames were being "
                        "captured?".format(
                            frameN, fileName, thisFrame.size, captureWidth,
                            captureHeight))
                    continue

                # `_getFrame()` hands frames over as RGB images, which is what
                # the writers want, so they only need unwrapping into arrays
                frameData = numpy.asarray(thisFrame, dtype=numpy.uint8)

                if cropped:
                    # copied rather than left as a view, since the encoders
                    # read the frame's buffer straight through
                    frameData = numpy.ascontiguousarray(
                        frameData[:frameHeight, :frameWidth])

                movieWriter.write((frameData, frameN / fps))
        finally:
            movieWriter.close()

    def _writeAnimatedGIF(self, fileName, fps=30):
        """Write the captured frames out as an animated GIF.

        Pillow does this itself, quantizing the frames down to GIF's 256 colour
        palette as it goes. That quantization is what makes the result look
        worse than the movie formats; see `saveMovieFrames()` for what to do
        about it.

        Parameters
        ----------
        fileName : str
            Name of the GIF file to write, including path.
        fps : int or float
            Frame rate in frames per second the GIF is played back at.

        """
        firstFrame = self.movieFrames[0]
        firstFrame.save(
            fileName,
            save_all=True,
            append_images=self.movieFrames[1:],
            duration=1000.0 / fps,  # Pillow wants milliseconds per frame
            loop=0,  # loop forever
            optimize=True)

    def saveMovieFrames(self, fileName, codec='libx264', fps=30,
                        clearFrames=True, encoderLib=None, encoderOpts=None):
        """Writes any captured frames to disk.

        Will write any format that is understood by PIL (tif, jpg, png, ...)

        Parameters
        ----------
        fileName : str
            Name of file, including path. The extension at the end of the file
            determines the type of file(s) created. If an image type (e.g.
            .png) is given, then multiple static frames are created. If it is
            .gif then an animated GIF image is created (although you will get
            higher quality GIF by saving PNG files and then combining them in
            dedicated image manipulation software, such as GIMP). Movie
            formats (.mp4, .mov, .mpg, .mpeg, .avi and .mkv) are encoded with a
            `MovieWriter` from :mod:`psychopy.tools.movietools`.
        codec : str or None, optional
            Codec to encode movie files with, named the way the encoder library
            names it. Can be one of ``libx264``, ``mpeg4`` for mp4/mov files.
            If `None`, the encoder library's own default is used. Ignored when
            `encoderLib` is ``'opencv'``, which names codecs by FourCC code
            through ``encoderOpts['fourcc']`` instead. Default is ``libx264``.
        fps : int, optional
            The frame rate to be used throughout the movie. Captured frames
            carry no timestamps of their own, so the movie plays back at this
            rate however long the window took to draw them. Default is `30`.
        clearFrames : bool, optional
            Set this to `False` if you want the frames to be kept for
            additional calls to ``saveMovieFrames``. Default is `True`.
        encoderLib : str or None, optional
            Encoder library to write movie files with, one of ``'ffpyplayer'``,
            ``'pyav'`` or ``'opencv'``. If `None`, the preferred library named
            by ``movietools.PREFERRED_MOVIE_WRITER_LIB`` is used. Default is
            `None`.
        encoderOpts : dict or None, optional
            Options to pass to the encoder, such as
            ``{'crf': '23', 'preset': 'veryfast'}``. Which options are
            understood depends on the encoder library; see the `MovieWriter`
            subclass for that library. Default is `None`.

        Examples
        --------
        Writes a series of static frames as frame001.tif, frame002.tif etc.::

            myWin.saveMovieFrames('frame.tif')

        Movies and animated GIFs are written from the same captured frames::

            myWin.saveMovieFrames('stimuli.mp4')  # codec='libx264' or 'mpeg4'
            myWin.saveMovieFrames('stimuli.mov')
            myWin.saveMovieFrames('stimuli.gif')

        Handing options to the encoder, here to ask x264 for a smaller file::

            myWin.saveMovieFrames('stimuli.mp4', encoderOpts={'crf': '28'})

        """
        fileRoot, fileExt = os.path.splitext(fileName)
        fileExt = fileExt.lower()  # easier than testing both later
        if len(self.movieFrames) == 0:
            logging.error('no frames to write - did you forget to update '
                          'your window or call win.getMovieFrame()?')
            return
        else:
            logging.info('Writing %i frames to %s' % (len(self.movieFrames),
                                                      fileName))

        if fileExt in MOVIE_FILE_EXTENSIONS:
            self._writeMovieFile(
                fileName, codec=codec, fps=fps, encoderLib=encoderLib,
                encoderOpts=encoderOpts)
        elif fileExt == '.gif':
            self._writeAnimatedGIF(fileName, fps=fps)
        elif len(self.movieFrames) == 1:
            # save an image using pillow
            self.movieFrames[0].save(fileName)
        else:
            frmc = numpy.ceil(numpy.log10(len(self.movieFrames) + 1))
            frame_name_format = "%s%%0%dd%s" % (fileRoot, frmc, fileExt)
            for frameN, thisFrame in enumerate(self.movieFrames):
                thisFileName = frame_name_format % (frameN + 1,)
                thisFrame.save(thisFileName)
        if clearFrames:
            self.movieFrames = []

    def _getRegionOfFrame(self, rect=(-1, 1, 1, -1), buffer='front',
                          power2=False, squarePower2=False):
        """Deprecated function, here for historical reasons. You may now use
        `:py:attr:`~Window._getFrame()` and specify a rect to get a sub-region,
        just as used here.

        power2 can be useful with older OpenGL versions to avoid interpolation
        in :py:attr:`PatchStim`. If power2 or squarePower2, it will expand rect
        dimensions up to next power of two. squarePower2 uses the max
        dimensions. You need to check what your hardware & OpenGL supports,
        and call :py:attr:`~Window._getRegionOfFrame()` as appropriate.
        """
        # Ideally: rewrite using GL frame buffer object; glReadPixels == slow
        region = self._getFrame(rect=rect, buffer=buffer)
        if power2 or squarePower2:  # use to avoid interpolation in PatchStim
            if squarePower2:
                maxsize = max(region.size)
                xPowerOf2 = int(2**numpy.ceil(numpy.log2(maxsize)))
                yPowerOf2 = xPowerOf2
            else:
                xPowerOf2 = int(2**numpy.ceil(numpy.log2(region.size[0])))
                yPowerOf2 = int(2**numpy.ceil(numpy.log2(region.size[1])))
            imP2 = Image.new('RGBA', (xPowerOf2, yPowerOf2))
            # paste centered
            imP2.paste(region, (int(xPowerOf2 / 2. - region.size[0] / 2.),
                                int(yPowerOf2 / 2. - region.size[1] / 2.)))
            region = imP2
        return region

    def close(self):
        """Close the window (and reset the Bits++ if necess).
        """
        # let listeners free what they have in the window while it's still open
        if not self._closed and self._eventListeners:
            self._dispatchWindowEvent(
                WindowEvent(WINDOW_CLOSE, core.getTime()))
        self._eventListeners.clear()

        self._closed = True

        # stop making calls on presentation of frames, now there won't be any
        if getattr(self, '_presentScheduler', None) is not None:
            self._presentScheduler.stop()

        # make any calls still waiting for the OpenGL thread while there is a
        # context to make them in (other threads can't queue more once closed)
        if self._glThreadCalls and threading.current_thread() is self._glThread:
            try:
                self.backend.setCurrent()
            except Exception:
                pass
            self._runGLThreadCalls()
        self._glThreadCalls.clear()

        # If iohub is running, inform it to stop using this win id
        # for mouse events
        try:
            if IOHUB_ACTIVE:
                from psychopy.iohub.client import ioHubConnection
                ioHubConnection.ACTIVE_CONNECTION.unregisterWindowHandles(self._hw_handle)
        except Exception:
            pass

        if self.backend is not None and hasattr(self.backend, 'close'):
            self.backend.close()  # moved here, dereferencing the window prevents
                                  # backend specific actions to take place

        try:
            openWindows.remove(self)
        except Exception:
            pass

        try:
            self.mouseVisible = True
        except Exception:
            # can cause unimportant "'NoneType' object is not callable"
            pass

        try:
            if self.bits is not None:
                self.bits.reset()
        except Exception:
            pass
        try:
            logging.flush()
        except Exception:
            pass

    def fps(self):
        """Report the frames per second since the last call to this function
        (or since the window was created if this is first call)"""
        fps = self.frames / self.frameClock.getTime()
        self.frameClock.reset()
        self.frames = 0
        return fps

    @property
    def depthTest(self):
        """`True` if depth testing is enabled."""
        return self._depthTest

    @depthTest.setter
    def depthTest(self, value):
        if value is True:
            GL.glEnable(GL.GL_DEPTH_TEST)
        elif value is False:
            GL.glDisable(GL.GL_DEPTH_TEST)
        else:
            raise TypeError("Value must be boolean.")

        self._depthTest = value

    @property
    def depthFunc(self):
        """Depth test comparison function for rendering."""
        return self._depthFunc

    @depthFunc.setter
    def depthFunc(self, value):
        GL.glDepthFunc(_DEPTH_FUNCS[value])

        self._depthFunc = value

    @property
    def depthMask(self):
        """`True` if depth masking is enabled. Writing to the depth buffer will
        be disabled.
        """
        return self._depthMask

    @depthMask.setter
    def depthMask(self, value):
        if value is True:
            GL.glDepthMask(GL.GL_TRUE)
        elif value is False:
            GL.glDepthMask(GL.GL_FALSE)
        else:
            raise TypeError("Value must be boolean.")

        self._depthMask = value

    @property
    def cullFaceMode(self):
        """Face culling mode, either `back`, `front` or `both`."""
        return self._cullFaceMode

    @cullFaceMode.setter
    def cullFaceMode(self, value):
        if value == 'back':
            GL.glCullFace(GL.GL_BACK)
        elif value == 'front':
            GL.glCullFace(GL.GL_FRONT)
        elif value == 'both':
            GL.glCullFace(GL.GL_FRONT_AND_BACK)
        else:
            raise ValueError('Invalid face cull mode.')

        self._cullFaceMode = value

    @property
    def cullFace(self):
        """`True` if face culling is enabled.`"""
        return self._cullFace

    @cullFace.setter
    def cullFace(self, value):
        if value is True:
            GL.glEnable(GL.GL_CULL_FACE)
        elif value is False:
            GL.glDisable(GL.GL_CULL_FACE)
        else:
            raise TypeError('Value must be type `bool`.')

        self._cullFace = value

    @property
    def frontFace(self):
        """Face winding order to define front, either `ccw` or `cw`."""
        return self._frontFace

    @frontFace.setter
    def frontFace(self, value):
        if value == 'ccw':
            GL.glFrontFace(GL.GL_CCW)
        elif value == 'cw':
            GL.glFrontFace(GL.GL_CW)
        else:
            raise ValueError('Invalid value, must be `ccw` or `cw`.')

        self._frontFace = value

    @property
    def draw3d(self):
        """`True` if 3D drawing is enabled on this window."""
        return self._draw3d

    @draw3d.setter
    def draw3d(self, value):
        if value is True:
            if self.depthMask is False:
                self.depthMask = True
            if self.depthTest is False:
                self.depthTest = True
            if self.cullFace is False:
                self.cullFace = True
        elif value is False:
            if self.depthMask is True:
                self.depthMask = False
            if self.depthTest is True:
                self.depthTest = False
            if self.cullFace is True:
                self.cullFace = False
        else:
            raise TypeError('Value must be type `bool`.')

        self._draw3d = value

    @attributeSetter
    def blendMode(self, blendMode):
        """Blend mode to use (`str`), either 'avg' or 'add'.

        With 'avg', stimuli are blended with what is behind them according to
        their opacity. With 'add', the color of each stimulus is added to what
        is behind it, which requires the window to have been created with
        ``useFBO=True``. See the `blendMode` argument of
        :class:`~psychopy.visual.Window` for details.

        """
        self.__dict__['blendMode'] = blendMode
        if blendMode == 'avg':
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            if hasattr(self, '_shaders'):
                self._progSignedFrag = self._shaders['signedColor']
                self._progSignedTex = self._shaders['signedTex']
                self._progSignedTexMask = self._shaders['signedTexMask']
                self._progSignedTexMask1D = self._shaders['signedTexMask1D']
                self._progImageStim = self._shaders['imageStim']
        elif blendMode == 'add':
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE)
            if hasattr(self, '_shaders'):
                self._progSignedFrag = self._shaders['signedColor_adding']
                self._progSignedTex = self._shaders['signedTex_adding']
                self._progSignedTexMask = self._shaders['signedTexMask_adding']
                tmp = self._shaders['signedTexMask1D_adding']
                self._progSignedTexMask1D = tmp
                self._progImageStim = self._shaders['imageStim_adding']
        else:
            raise ValueError("Window blendMode should be set to 'avg' or 'add'"
                             " but we received the value {}"
                             .format(repr(blendMode)))

    def setBlendMode(self, blendMode, log=None):
        """Usually you can use 'stim.attribute = value' syntax instead,
        but use this method if you need to suppress the log message.
        """
        setAttribute(self, 'blendMode', blendMode, log)

    @attributeSetter
    def outOfGamut(self, value):
        """How pixels outside the displayable range are shown (`str`), either
        'noise' or 'clip'.

        Only applies when the window was created with ``useFBO=True``. See the
        `outOfGamut` argument of :class:`~psychopy.visual.Window` for details.
        Takes effect from the next :py:attr:`~Window.flip()`.

        """
        if value not in ('noise', 'clip'):
            raise ValueError(
                "Window outOfGamut should be set to 'noise' or 'clip' but we "
                "received the value {}".format(repr(value)))
        self.__dict__['outOfGamut'] = value

    @property
    def colorSpace(self):
        """The name of the color space currently being used

        Value should be: a string or None

        For strings and hex values this is not needed.
        If None the default colorSpace for the stimulus is
        used (defined during initialisation).

        Please note that changing colorSpace does not change stimulus
        parameters. Thus you usually want to specify colorSpace before
        setting the color. Example::

            # A light green text
            stim = visual.TextStim(win, 'Color me!',
                                   color=(0, 1, 0), colorSpace='rgb')

            # An almost-black text
            stim.colorSpace = 'rgb255'

            # Make it light green again
            stim.color = (128, 255, 128)
        """
        if hasattr(self, '_colorSpace'):
            return self._colorSpace
        else:
            return 'rgb'
    @colorSpace.setter
    def colorSpace(self, value):
        if value in colorSpaces:
            self._colorSpace = value
        else:
            logging.error(f"'{value}' is not a valid color space")

    @property
    def color(self):
        """Set the color of the window.

        This command sets the color that the blank screen will have on the
        next clear operation. As a result it effectively takes TWO
        :py:attr:`~Window.flip()` operations to become visible (the first uses
        the color to create the new screen, the second presents that screen to
        the viewer). For this reason, if you want to changed background color of
        the window "on the fly", it might be a better idea to draw a
        :py:attr:`Rect` that fills the whole window with the desired
        :py:attr:`Rect.fillColor` attribute. That'll show up on first flip.

        See other stimuli (e.g. :py:attr:`GratingStim.color`)
        for more info on the color attribute which essentially works the same on
        all PsychoPy stimuli.

        See :ref:`colorspaces` for further information about the ways to
        specify colors and their various implications.
        """
        if hasattr(self, '_color'):
            return getattr(self._color, self.colorSpace)
    @color.setter
    def color(self, value):
        if isinstance(value, Color):
            # If supplied with a color object, set as that
            self._color = value
        else:
            # Otherwise, use it to make a color object
            self._color = Color(value, self.colorSpace)
        if not self._color:
            self._color = Color()
            logging.error(f"'{value}' is not a valid {self.colorSpace} color")

        # if it is None then this will be done during window setup
        if self.backend is not None:
            self.backend.setCurrent()  # make sure this window is active
            GL.glClearColor(*self._color.render('rgba1'))

    def setColor(self, color, colorSpace=None, operation='', log=None):
        """Usually you can use ``stim.attribute = value`` syntax instead,
        but use this method if you want to set color and colorSpace
        simultaneously.

        See :py:attr:`~Window.color` for documentation on colors.
        """
        self.colorSpace = colorSpace
        self.color = color

    def setRGB(self, newRGB):
        """Deprecated: As of v1.61.00 please use `setColor()` instead
        """
        self.setColor(newRGB, colorSpace="rgb")

    @property
    def rgb(self):
        if hasattr(self, "_color"):
            return self._color.render("rgb")
    @rgb.setter
    def rgb(self, value):
        self.color = Color(value, 'rgb')

    @attributeSetter
    def backgroundImage(self, value):
        """
        Background image for the window, can be either a visual.ImageStim object or anything which could be passed to
        visual.ImageStim.image to create one. Will be drawn each time `win.flip()` is called, meaning it is always
        below all other contents of the window.
        """
        if value in (None, "None", "none", ""):
            # If given None, store so we know not to use a background image
            self._backgroundImage = None
            self.__dict__['backgroundImage'] = self._backgroundImage
            return
        elif hasattr(value, "draw") and hasattr(value, "win"):
            # If given a visual object, set its parent window to self and use it
            value.win = self
            self._backgroundImage = value
        else:
            # Otherwise, try to make an image from value (start off as if backgroundFit was None)
            self._backgroundImage = image.ImageStim(self, image=value, size=None, pos=(0, 0))

        # Set background fit again now that we have an image
        if hasattr(self, "_backgroundFit"):
            self.backgroundFit = self._backgroundFit

        self.__dict__['backgroundImage'] = self._backgroundImage

    @attributeSetter
    def backgroundFit(self, value):
        """
        How should the background image of this window fit? Options are:

        None, "None", "none"
            No scaling is applied, image is present at its pixel size unaltered.
        "cover"
            Image is scaled such that it covers the whole screen without changing its aspect ratio. In other words,
            both dimensions are evenly scaled such that its SHORTEST dimension matches the window's LONGEST dimension.
        "contain"
            Image is scaled such that it is contained within the screen without changing its aspect ratio. In other
            words, both dimensions are evenly scaled such that its LONGEST dimension matches the window's SHORTEST
            dimension.
        "scaleDown", "scale-down", "scaledown"
            If image is bigger than the window along any dimension, it will behave as if backgroundFit were "contain".
            Otherwise, it will behave as if backgroundFit were None.
        """
        self._backgroundFit = value

        # Skip if no background image
        if (not hasattr(self, "_backgroundImage")) or (self._backgroundImage is None):
            self.__dict__['backgroundFit'] = self._backgroundFit
            return

        # If value is scaleDown or alias, set to None or "contain" based on relative size
        if value in ("scaleDown", "scale-down", "scaledown"):
            # the image's own size is drawn in 'pix' units, which are bigger
            # than framebuffer pixels on high-DPI (e.g. Retina) displays
            overflow = numpy.asarray(self._backgroundImage._origSize) > \
                numpy.asarray(self.size) / self.pixScaleFactor
            if overflow.any():
                value = "contain"
            else:
                value = None

        if value in (None, "None", "none"):
            # If value is None, don't change the backgroundImage at all
            pass
        elif value == "fill":
            # If value is fill, make backgroundImage fill screen
            self._backgroundImage.units = "norm"
            self._backgroundImage.size = (2, 2)
            self._backgroundImage.pos = (0, 0)
        if value in ("contain", "cover"):
            # If value is contain or cover, set one dimension to fill screen and the other to maintain ratio
            ratios = numpy.asarray(self._backgroundImage._origSize) / numpy.asarray(self.size)
            if value == "cover":
                i = ratios.argmin()
            else:
                i = ratios.argmax()
            size = [None, None]
            size[i] = 2
            self._backgroundImage.units = "norm"
            self._backgroundImage.size = size
            self._backgroundImage.pos = (0, 0)

        self.__dict__['backgroundFit'] = self._backgroundFit

    def _setupGamma(self, gammaVal):
        """A private method to work out how to handle gamma for this Window
        given that the user might have specified an explicit value, or maybe
        gave a Monitor.
        """
        # determine which gamma value to use (or native ramp)
        if gammaVal is not None:
            self._checkGamma()
            self.useNativeGamma = False
        elif not self.monitor.gammaIsDefault():
            if self.monitor.getGamma() is not None:
                self.__dict__['gamma'] = self.monitor.getGamma()
                self.useNativeGamma = False
        else:
            self.__dict__['gamma'] = None  # gamma wasn't set anywhere
            self.useNativeGamma = True

        # then try setting it
        if self.useNativeGamma:
            if self.autoLog:
                logging.info('Using gamma table of operating system')
        else:
            if self.autoLog:
                logging.info('Using gamma: self.gamma' + str(self.gamma))
            self.gamma = gammaVal  # using either pygame or bits++


    @attributeSetter
    def gamma(self, gamma):
        """Set the monitor gamma for linearization.

        Warnings
        --------
        Don't use this if using a Bits++ or Bits#, as it overrides monitor
        settings.

        """
        self._checkGamma(gamma)

        if self.bits is not None:
            msg = ("Do not use try to set the gamma of a window with "
                   "Bits++/Bits# enabled. It was ambiguous what should "
                   "happen. Use the setGamma() function of the bits box "
                   "instead")
            raise DeprecationWarning(msg)

        self.backend.gamma = self.__dict__['gamma']

    def setGamma(self, gamma, log=None):
        """Usually you can use 'stim.attribute = value' syntax instead,
        but use this method if you need to suppress the log message.

        """
        setAttribute(self, 'gamma', gamma, log)

    @attributeSetter
    def gammaRamp(self, newRamp):
        """Sets the hardware CLUT using a specified 3xN array of floats ranging
        between 0.0 and 1.0.

        Array must have a number of rows equal to 2 ^ max(bpc).

        """
        self.backend.gammaRamp = newRamp

    def _checkGamma(self, gamma=None):
        if gamma is None:
            gamma = self.gamma
        if isinstance(gamma, (float, int)):
            self.__dict__['gamma'] = [gamma] * 3
        elif hasattr(gamma, '__iter__'):
            self.__dict__['gamma'] = gamma
        else:
            raise ValueError('gamma must be a numeric scalar or iterable')

    def setScale(self, units, font='dummyFont', prevScale=(1.0, 1.0)):
        """DEPRECATED: this method used to be used to switch between units for
        stimulus drawing but this is now handled by the stimuli themselves and
        the window should always be left in units of 'pix'
        """
        retinaScale = self.pixScaleFactor
        # then unit-specific changes
        if units == "norm":
            thisScale = numpy.array([1.0, 1.0])
        elif units == "height":
            thisScale = numpy.array([2.0 * self.size[1] / self.size[0], 2.0])
        elif units in ["pix", "pixels"]:
            thisScale = 2.0 / numpy.array(self.size) * retinaScale
        elif units == "cm":
            # windowPerCM = windowPerPIX / CMperPIX
            #             = (window/winPIX) / (scrCm/scrPIX)
            if self.scrWidthCM in [0, None] or self.scrWidthPIX in [0, None]:
                logging.error('you did not give the width of the screen (pixels'
                              ' and cm). Check settings in MonitorCentre.')
                core.wait(1.0)
                core.quit()
            thisScale = ((numpy.array([2.0, 2.0]) / self.size * retinaScale)
                        / (self.scrWidthCM / self.scrWidthPIX))
        elif units in ["deg", "degs"]:
            # windowPerDeg = winPerCM * CMperDEG
            #              = winPerCM * tan(pi/180) * distance
            if ((self.scrWidthCM in [0, None]) or
                    (self.scrWidthPIX in [0, None])):
                logging.error('you did not give the width of the screen (pixels'
                              ' and cm). Check settings in MonitorCentre.')
                core.wait(1.0)
                core.quit()
            cmScale = ((numpy.array([2.0, 2.0]) / self.size) * retinaScale /
                       (self.scrWidthCM / self.scrWidthPIX))
            thisScale = cmScale * 0.017455 * self.scrDistCM
        elif units == "stroke_font":
            lw = 2 * font.letterWidth
            thisScale = numpy.array([lw, lw] / self.size * retinaScale / 38.0)
        # actually set the scale as appropriate
        # allows undoing of a previous scaling procedure
        if self.USE_LEGACY_GL:
            thisScale = thisScale / numpy.asarray(prevScale)
            GL.glScalef(thisScale[0], thisScale[1], 1.0)

        return thisScale

    def _getPixViewMatrix(self):
        """Get the view matrix for drawing in pixels with non-legacy OpenGL.

        This is the view matrix followed by the scaling `setScale('pix')`
        applies to the current matrix with legacy OpenGL, so vertices in pixels
        (e.g. `verticesPix`) are drawn at the same size and position.

        Returns
        -------
        ndarray
            4x4 `float32` matrix. The same array is updated and returned on
            each call.

        """
        sx, sy = self.setScale('pix')
        self._pixScaleMatrix[0, 0] = sx
        self._pixScaleMatrix[1, 1] = sy
        numpy.matmul(
            self._viewMatrix, self._pixScaleMatrix, out=self._pixViewMatrix)

        return self._pixViewMatrix

    def _getUniformLocation(self, program, name):
        """Get the location of a uniform in one of this window's shader
        programs, looking it up only the first time it's asked for.

        Looking a uniform up makes the driver finish every command given
        before it, which costs more than setting the uniform, so stimuli pass
        the location this gives to the `gltools.setUniform*` functions rather
        than the uniform's name. Locations stay the same for as long as the
        window keeps its programs, which is until it closes (they're compiled
        once, see `_setupShaders`).

        Parameters
        ----------
        program : int
            Handle of the program, which must belong to this window (made by
            it, or kept for it, such as `TextBox2`'s programs).
        name : bytes
            Name of the uniform.

        Returns
        -------
        int
            Location of the uniform, -1 if it isn't in the program.

        """
        locations = self.__dict__.get('_uniformLocations')
        if locations is None:
            locations = self._uniformLocations = {}
        key = (program, name)
        loc = locations.get(key)
        if loc is None:
            loc = locations[key] = GL.glGetUniformLocation(program, name)

        return loc

    def _checkMatchingSizes(self, requested, actual):
        """Checks whether the requested and actual screen sizes differ.
        If not then a warning is output and the window size is set to actual
        """
        if list(requested) != list(actual):
            logging.warning("User requested fullscreen with size %s, "
                            "but screen is actually %s. Using actual size" %
                            (requested, actual))
            self.clientSize = numpy.array(actual)

    def _setupGL(self):
        """Setup OpenGL state for this window.
        """
        # setup screen color
        self.color = self.color  # call attributeSetter
        GL.glClearDepth(1.0)

        # widest line the driver draws, in framebuffer pixels, since wider
        # lines are drawn this wide instead (e.g. Apple's drivers cap them at
        # 16), smoothed or not
        self._maxLineWidth = None
        for name in (GL.GL_ALIASED_LINE_WIDTH_RANGE,
                     GL.GL_SMOOTH_LINE_WIDTH_RANGE):
            widthRange = (GL.GLfloat * 2)()
            GL.glGetFloatv(name, widthRange)
            if widthRange[1] > 0:
                self._maxLineWidth = widthRange[1] if self._maxLineWidth is None \
                    else min(self._maxLineWidth, widthRange[1])

        # viewport or drawable area of the framebuffer
        self.viewport = self.scissor = \
            (0, 0, self.frameBufferSize[0], self.frameBufferSize[1])
        self.scissorTest = True
        self.stencilTest = False
        self.depthTest = False

        if self.USE_LEGACY_GL:
            GL.glMatrixMode(GL.GL_PROJECTION)  # Reset the projection matrix
            GL.glLoadIdentity()
            GL.glOrtho(-1, 1, -1, 1, -1, 1)

            GL.glMatrixMode(GL.GL_MODELVIEW)  # Reset the modelview matrix
            GL.glLoadIdentity()

            GL.glEnable(GL.GL_DEPTH_TEST)  # Enables Depth Testing
            GL.glDepthFunc(GL.GL_LESS)  # The Type Of Depth Test To Do

            GL.glShadeModel(GL.GL_SMOOTH)  # Color Shading (FLAT or SMOOTH)
            GL.glEnable(GL.GL_POINT_SMOOTH)  # Enable Point Smoothing

        GL.glEnable(GL.GL_BLEND)

        # check for GL_ARB_texture_float
        # (which is needed for shaders to be useful), part of OpenGL 3.0+
        # this needs to be done AFTER the context has been created
        if not (GL.gl_info.have_version(3) or
                GL.gl_info.have_extension('GL_ARB_texture_float')):
            self._haveShaders = False

        GL.glClear(GL.GL_COLOR_BUFFER_BIT)

        # identify gfx card vendor
        self.glVendor = GL.gl_info.get_vendor().lower()

        requestedFBO = self.useFBO
        if self._haveShaders:  # do this after setting up FrameBufferObject
            self._setupShaders()
        else:
            self.useFBO = False
        if self.useFBO:
            success = self._setupFrameBuffer()
            if not success:
                self.useFBO = False
        if requestedFBO and not self.useFBO:
            logging.warning("Framebuffer object (FBO) not supported on "
                            "this graphics card")
        if self._requestedFBO and not self.useFBO and self.multiSample:
            # the backend only makes a multisampled back buffer without an FBO
            logging.warning(
                "Multisampling was requested for a framebuffer object (FBO), "
                "which is not supported on this graphics card, stimuli will "
                "not be anti-aliased")
        if self.blendMode == 'add' and not self.useFBO:
            logging.warning("Framebuffer object (FBO) is required for "
                            "blendMode='add'. Reverting to blendMode='avg'")
            self.blendMode = 'avg'

    def _setupShaders(self):
        if self.USE_LEGACY_GL:
            self._progSignedTexFont = _shaders.compileProgram(
                _shaders.vertSimple, _shaders.fragSignedColorTexFont)
        else:
            self._progSignedTexFont = _shaders.compileProgram(
                _shaders.vertSimpleText, _shaders.fragSignedColorTexFont)
            
        self._progFBOtoFrame = _shaders.compileProgram(
            _shaders.vertSimple, _shaders.fragFBOtoFrame)
        self._shaders = {}
        self._shaders['signedColor'] = _shaders.compileProgram(
            _shaders.vertSimple, _shaders.fragSignedColor)
        self._shaders['signedColor_adding'] = _shaders.compileProgram(
            _shaders.vertSimple, _shaders.fragSignedColor_adding)
        self._shaders['signedTex'] = _shaders.compileProgram(
            _shaders.vertSimple, _shaders.fragSignedColorTex)
        self._shaders['signedTexMask'] = _shaders.compileProgram(
            _shaders.vertSimple, _shaders.fragSignedColorTexMask)
        self._shaders['signedTexMask1D'] = _shaders.compileProgram(
            _shaders.vertSimple, _shaders.fragSignedColorTexMask1D)
        self._shaders['signedTex_adding'] = _shaders.compileProgram(
            _shaders.vertSimple, _shaders.fragSignedColorTex_adding)
        self._shaders['signedTexMask_adding'] = _shaders.compileProgram(
            _shaders.vertSimple, _shaders.fragSignedColorTexMask_adding)
        self._shaders['signedTexMask1D_adding'] = _shaders.compileProgram(
            _shaders.vertSimple, _shaders.fragSignedColorTexMask1D_adding)
        self._shaders['imageStim'] = _shaders.compileProgram(
            _shaders.vertSimple, _shaders.fragImageStim)
        self._shaders['imageStim_adding'] = _shaders.compileProgram(
            _shaders.vertSimple, _shaders.fragImageStim_adding)
        self._shaders['stim3d_phong'] = {}

        # # Create shader flags, these are used as keys to pick the appropriate
        # # shader for the given material and lighting configuration.
        shaderFlags = []
        for i in range(0, 8 + 1):
            for j in product((True, False), repeat=1):
                shaderFlags.append((i, j[0]))

        # Compile shaders based on generated flags.
        for flag in shaderFlags:
            # Define GLSL preprocessor values to enable code paths for specific
            # material properties.
            srcDefs = {'MAX_LIGHTS': flag[0]}

            if flag[1]:  # has diffuse texture map
                srcDefs['DIFFUSE_TEXTURE'] = 1

            # embed #DEFINE statements in GLSL source code
            vertSrc = gltools.embedShaderSourceDefs(
                _shaders.vertPhongLighting, srcDefs)
            fragSrc = gltools.embedShaderSourceDefs(
                _shaders.fragPhongLighting, srcDefs)

            # build a shader program, set the flag
            self._shaders['stim3d_phong'][flag] = _shaders.compileProgram(
                vertSrc, fragSrc)

    def _setupFrameBuffer(self):
        """Setup the framebuffer object for this window.

        Returns
        -------
        bool
            `True` if the framebuffer was successfully setup, `False` otherwise.
            If `False`, the framebuffer was not complete. Make sure that your
            driver supports the necessary formats.

        With `multiSample`, stimuli are drawn into multisampled renderbuffers
        instead of `frameTexture`, which `_resolveFrameBuffer()` resolves into
        `frameTexture` before it's used. If the driver can't make multisampled
        renderbuffers in the formats needed, the framebuffer is made without
        multisampling.

        """
        # texture which ends up holding the frame, drawn to the back buffer by
        # `flip()`
        self.frameTexture = GL.GLuint()
        GL.glGenTextures(1, ctypes.byref(self.frameTexture))
        GL.glBindTexture(GL.GL_TEXTURE_2D, self.frameTexture)
        GL.glTexParameteri(
            GL.GL_TEXTURE_2D,
            GL.GL_TEXTURE_MAG_FILTER,
            GL.GL_LINEAR)
        GL.glTexParameteri(
            GL.GL_TEXTURE_2D,
            GL.GL_TEXTURE_MIN_FILTER,
            GL.GL_LINEAR)
        GL.glTexImage2D(
            GL.GL_TEXTURE_2D, 0, GL.GL_RGBA32F,
            int(self.size[0]), int(self.size[1]), 0,
            GL.GL_RGBA, GL.GL_FLOAT, None)

        self.frameBuffer = None
        self._frameBufferResolve = None
        if self.multiSample and self.numSamples > 1:
            maxSamples = GL.GLint()
            GL.glGetIntegerv(GL.GL_MAX_SAMPLES, ctypes.byref(maxSamples))
            samples = min(int(self.numSamples), maxSamples.value)
            drawn = resolved = None
            if samples > 1:
                drawn = self._createFrameBuffer(samples)
            if drawn is not None:
                resolved = self._createFrameBuffer(0, depthStencil=False)
            if resolved is not None:
                self.frameBuffer, self._stencilTexture = drawn[:2]
                self._frameBufferResolve = resolved[0]
            else:
                if drawn is not None:
                    self._deleteFrameBuffer(*drawn)
                logging.warning(
                    "Multisampling is not supported with `useFBO=True` on "
                    "this graphics card, stimuli will not be anti-aliased")

        if self.frameBuffer is None:
            created = self._createFrameBuffer(0)
            if created is None:
                logging.error("Error in framebuffer activation")
                return False
            self.frameBuffer, self._stencilTexture = created[:2]

        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, self.frameBuffer)
        GL.glDisable(GL.GL_TEXTURE_2D)

        # clear the buffers (otherwise the texture memory can contain
        # junk from other app)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT)
        GL.glClear(GL.GL_STENCIL_BUFFER_BIT)
        GL.glClear(GL.GL_DEPTH_BUFFER_BIT)
        self._stencilMask = None  # no aperture's mask is there now

        return True

    def _createFrameBuffer(self, samples, depthStencil=True):
        """Create a framebuffer object the size of the window.

        Parameters
        ----------
        samples : int
            Samples per pixel. If 0, `frameTexture` is the color attachment,
            otherwise a multisampled floating point renderbuffer is made for
            it.
        depthStencil : bool
            Give the framebuffer a depth and stencil renderbuffer, with the
            same number of samples.

        Returns
        -------
        tuple or None
            Handles of the framebuffer, its depth and stencil renderbuffer and
            its color renderbuffer (`None` for any not made), or `None` if the
            framebuffer is not complete, in which case nothing is left created.

        """
        w, h = int(self.size[0]), int(self.size[1])

        def makeRenderbuffer(internalFormat):
            renderbuffer = GL.GLuint()
            GL.glGenRenderbuffers(1, ctypes.byref(renderbuffer))
            GL.glBindRenderbuffer(GL.GL_RENDERBUFFER, renderbuffer)
            if samples:
                GL.glRenderbufferStorageMultisample(
                    GL.GL_RENDERBUFFER, samples, internalFormat, w, h)
            else:
                GL.glRenderbufferStorage(
                    GL.GL_RENDERBUFFER, internalFormat, w, h)
            GL.glBindRenderbuffer(GL.GL_RENDERBUFFER, 0)
            return renderbuffer

        frameBuffer = GL.GLuint()
        GL.glGenFramebuffers(1, ctypes.byref(frameBuffer))
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, frameBuffer)

        colorBuffer = None
        if samples:
            colorBuffer = makeRenderbuffer(GL.GL_RGBA32F)
            GL.glFramebufferRenderbuffer(
                GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0,
                GL.GL_RENDERBUFFER, colorBuffer)
        else:
            GL.glFramebufferTexture2D(
                GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0,
                GL.GL_TEXTURE_2D, self.frameTexture, 0)

        depthStencilBuffer = None
        if depthStencil:
            depthStencilBuffer = makeRenderbuffer(GL.GL_DEPTH24_STENCIL8)
            for attachment in (GL.GL_DEPTH_ATTACHMENT,
                               GL.GL_STENCIL_ATTACHMENT):
                GL.glFramebufferRenderbuffer(
                    GL.GL_FRAMEBUFFER, attachment,
                    GL.GL_RENDERBUFFER, depthStencilBuffer)

        status = GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, 0)
        if status != GL.GL_FRAMEBUFFER_COMPLETE:
            self._deleteFrameBuffer(
                frameBuffer, depthStencilBuffer, colorBuffer)
            return None

        return frameBuffer, depthStencilBuffer, colorBuffer

    @staticmethod
    def _deleteFrameBuffer(frameBuffer, *renderbuffers):
        """Delete a framebuffer object and renderbuffers made for it.

        Parameters
        ----------
        frameBuffer : GLuint
            Framebuffer to delete.
        *renderbuffers : GLuint or None
            Renderbuffers to delete, `None` is skipped.

        """
        GL.glDeleteFramebuffers(1, ctypes.byref(frameBuffer))
        for renderbuffer in renderbuffers:
            if renderbuffer is not None:
                GL.glDeleteRenderbuffers(1, ctypes.byref(renderbuffer))

    def _resolveFrameBuffer(self):
        """Resolve the multisampled framebuffer into `frameTexture`.

        Does nothing unless the window has a multisampled framebuffer (made
        with ``useFBO=True`` and `multiSample`), in which case it must be called
        before `frameTexture` is read. Leaves `frameBuffer` bound.

        """
        if self._frameBufferResolve is None:
            return

        w, h = int(self.size[0]), int(self.size[1])
        # the scissor rectangle would limit what is copied
        scissorOn = GL.glIsEnabled(GL.GL_SCISSOR_TEST)
        GL.glDisable(GL.GL_SCISSOR_TEST)
        GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, self.frameBuffer)
        GL.glBindFramebuffer(GL.GL_DRAW_FRAMEBUFFER, self._frameBufferResolve)
        GL.glBlitFramebuffer(
            0, 0, w, h, 0, 0, w, h, GL.GL_COLOR_BUFFER_BIT, GL.GL_NEAREST)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, self.frameBuffer)
        if scissorOn:
            GL.glEnable(GL.GL_SCISSOR_TEST)

    @property
    def mouseVisible(self):
        """Returns the visibility of the mouse cursor."""
        return self.backend.mouseVisible

    @mouseVisible.setter
    def mouseVisible(self, visibility):
        """Sets the visibility of the mouse cursor.

        If Window was initialized with ``allowGUI=False`` then the mouse is
        initially set to invisible, otherwise it will initially be visible.

        Usage::

            win.mouseVisible = False
            win.mouseVisible = True

        """
        self.backend.setMouseVisibility(visibility)

    def setMouseVisible(self, visibility, log=None):
        """Usually you can use 'stim.attribute = value' syntax instead,
        but use this method if you need to suppress the log message."""
        setAttribute(self, 'mouseVisible', visibility, log)

    def setMouseType(self, name='arrow'):
        """Change the appearance of the cursor for this window. Cursor types
        provide contextual hints about how to interact with on-screen objects.

        The graphics used 'standard cursors' provided by the operating system.
        They may vary in appearance and hot spot location across platforms. The
        following names are valid on most platforms:

        * ``arrow`` : Default pointer.
        * ``ibeam`` : Indicates text can be edited.
        * ``crosshair`` : Crosshair with hot-spot at center.
        * ``hand`` : A pointing hand.
        * ``hresize`` : Double arrows pointing horizontally.
        * ``vresize`` : Double arrows pointing vertically.

        Parameters
        ----------
        name : str
            Type of standard cursor to use (see above). Default is ``arrow``.

        Notes
        -----
        * On Windows the ``crosshair`` option is negated with the background
          color. It will not be visible when placed over 50% grey fields.

        """
        if hasattr(self.backend, "setMouseType"):
            self.backend.setMouseType(name)

    def showPilotingIndicator(self):
        """
        Show the visual indicator which shows we are in piloting mode.
        """
        # if we haven't made the indicator yet, do that now
        if self._pilotingIndicator is None:
            self._pilotingIndicator = TextBox2(
                self, text=_translate("PILOTING: Switch to run mode before testing."),
                letterHeight=0.1, alignment="bottom left",
                units="norm", size=(2, 2),
                borderColor="#EC9703", color="#EC9703", fillColor="transparent",
                borderWidth=20,
                autoDraw=False
            )
        # mark it as to be shown
        self._showPilotingIndicator = True

    def hidePilotingIndicator(self):
        """
        Hide the visual indicator which shows we are in piloting mode.
        """
        # mark indicator as to be hidden
        self._showPilotingIndicator = False

    def showMessage(self, msg):
        """Show a message in the window. This can be used to show information
        to the participant.

        This creates a TextBox2 object that is displayed in the window. The 
        text can be updated by calling this method again with a new message. 
        The updated text will appear the next time `draw()` is called.

        Parameters
        ----------
        msg : str or None   
            Message text to display. If None, then any existing message is 
            removed.

        """
        if msg is None:
            self.hideMessage()
        else:
            self._showSplash = True
        
        if self._splashTextbox is None:  # create the textbox
            self._splashTextbox = TextBox2(
                self, text=msg,
                units="norm", size=(2, 2), alignment="center",  # full screen and centred
                letterHeight=0.1,  # font size relative to window
                autoDraw=False
            )
        else:
            self._splashTextbox.text = str(msg)  # update the text
        # set text color to contrast with background
        self._splashTextbox.color = self._color.getReadable(contrast=1)

    def hideMessage(self):
        """Remove any message that is currently being displayed."""
        self._showSplash = False

    def getActualFrameRate(self, nIdentical=10, nMaxFrames=100,
                           nWarmUpFrames=10, threshold=1, infoMsg=None):
        """Measures the actual frames-per-second (FPS) for the screen.

        This is done by waiting (for a max of `nMaxFrames`) until
        `nIdentical` frames in a row have identical frame times (std dev below
        `threshold` ms).

        Parameters
        ----------
        nIdentical : int, optional
            The number of consecutive frames that will be evaluated.
            Higher --> greater precision. Lower --> faster.
        nMaxFrames : int, optional
            The maximum number of frames to wait for a matching set of
            nIdentical.
        nWarmUpFrames : int, optional
            The number of frames to display before starting the test
            (this is in place to allow the system to settle after opening
            the `Window` for the first time.
        threshold : int or float, optional
            The threshold for the std deviation (in ms) before the set
            are considered a match.
        infoMsg : str, optional
            An optional message to display in the window while measuring
            the frame rate. If `None`, a default message will be used.

        Returns
        -------
        float or None
            Frame rate (FPS) in seconds. If there is no such sequence of
            identical frames a warning is logged and `None` will be returned.

        """
        if nIdentical > nMaxFrames:
            raise ValueError(
                'Parameter `nIdentical` must be equal to or less than '
                '`nMaxFrames`')

        screen = self.screen
        name = self.name

        if infoMsg is None:
            infoMsg = "Attempting to measure frame rate of screen, please wait ..."

        self.showMessage(infoMsg)

        # log that we're measuring the frame rate now
        if self.autoLog:
            msg = "{}: Attempting to measure frame rate of screen ({:d}) ..."
            logging.exp(msg.format(name, screen))

        # Disable `recordFrameIntervals` prior to the warmup as we expect to see
        # some instability here.
        recordFrmIntsOrig = self.recordFrameIntervals
        self.recordFrameIntervals = False

        # warm-up, allow the system to settle a bit before measuring frames
        for _ in range(nWarmUpFrames):
            self.flip()

        self.recordFrameIntervals = True  # record intervals for actual test

        # run test frames 
        threshSecs = threshold / 1000.0  # must be in seconds
        rate = None
        for _ in range(nMaxFrames):
            self.flip()

            recentFrames = self.frameIntervals[-nIdentical:]
            nIntervals = len(recentFrames)
            if len(recentFrames) < 3:
                continue  # no need to check variance yet

            recentFramesStd = numpy.std(recentFrames)  # compute variability
            if nIntervals >= nIdentical and recentFramesStd < threshSecs:
                # average duration of recent frames
                period = numpy.mean(recentFrames)  # log this too?
                rate = 1.0 / period  # compute frame rate in Hz
                break  # exit the loop once a consistent frame rate is found

        self.recordFrameIntervals = recordFrmIntsOrig
        self.frameIntervals = []
        self.hideMessage()  # remove the message

        if rate is not None:
            # log the measured frame rate
            if self.autoLog:
                scrStr = "" if screen is None else " (%i)" % screen
                msg = "Screen{} actual frame rate measured at {:.2f}Hz"
                logging.exp(msg.format(scrStr, rate))

            return rate

        # if we get here we reached end of `maxFrames` with no consistent value
        msg = ("Couldn't measure a consistent frame rate!\n"
               "  - Is your graphics card set to sync to vertical blank?\n"
               "  - Are you running other processes on your computer?\n")
        logging.warning(msg)

        return None

    def getMsPerFrame(self, nFrames=60, showVisual=False, msg='', msDelay=0.):
        """Assesses the monitor refresh rate (average, median, SD) under
        current conditions, over at least 60 frames.

        Records time for each refresh (frame) for n frames (at least 60),
        while displaying an optional visual. The visual is just eye-candy to
        show that something is happening when assessing many frames. You can
        also give it text to display instead of a visual,
        e.g., ``msg='(testing refresh rate...)'``; setting msg implies
        ``showVisual == False``.

        To simulate refresh rate under cpu load, you can specify a time to
        wait within the loop prior to doing the :py:attr:`~Window.flip()`.
        If 0 < msDelay < 100, wait for that long in ms.

        Returns timing stats (in ms) of:

        - average time per frame, for all frames
        - standard deviation of all frames
        - median, as the average of 12 frame times around the median
          (~monitor refresh rate)

        :Author:
            - 2010 written by Jeremy Gray

        """

        # lower bound of 60 samples--need enough to estimate the SD
        nFrames = max(60, nFrames)
        num2avg = 12  # how many to average from around the median
        if len(msg):
            showVisual = False
            showText = True
            myMsg = TextStim(self, text=msg, italic=True,
                             color=(.7, .6, .5), colorSpace='rgb',
                             height=0.1, autoLog=False)
        else:
            showText = False
        if showVisual:
            x, y = self.size
            myStim = GratingStim(self, tex='sin', mask='gauss',
                                 size=[.6 * y / float(x), .6], sf=3.0,
                                 opacity=.2,
                                 autoLog=False)
        clockt = []  # clock times
        # end of drawing time, in clock time units,
        # for testing how long myStim.draw() takes
        drawt = []

        if msDelay > 0 and msDelay < 100:
            doWait = True
            delayTime = msDelay / 1000.  # sec
        else:
            doWait = False

        winUnitsSaved = self.units
        # norm is required for the visual (or text) display, as coded below
        self.units = 'norm'

        # accumulate secs per frame (and time-to-draw) for a bunch of frames:
        rush(True)
        for i in range(5):  # wake everybody up
            self.flip()
        for i in range(nFrames):  # ... and go for real this time
            clockt.append(core.getTime())
            if showVisual:
                myStim.setPhase(1.0 / nFrames, '+', log=False)
                myStim.setSF(3. / nFrames, '+', log=False)
                myStim.setOri(12. / nFrames, '+', log=False)
                myStim.setOpacity(.9 / nFrames, '+', log=False)
                myStim.draw()
            elif showText:
                myMsg.draw()
            if doWait:
                core.wait(delayTime)
            drawt.append(core.getTime())
            self.flip()
        rush(False)

        self.units = winUnitsSaved  # restore

        frameTimes = [(clockt[i] - clockt[i - 1])
                      for i in range(1, len(clockt))]
        drawTimes = [(drawt[i] - clockt[i]) for
                     i in range(len(clockt))]  # == drawing only
        freeTimes = [frameTimes[i] - drawTimes[i] for
                     i in range(len(frameTimes))]  # == unused time

        # cast to float so that the resulting type == type(0.123)
        # for median
        frameTimes.sort()
        # median-most slice
        msPFmed = 1000. * float(numpy.average(
            frameTimes[((nFrames - num2avg) // 2):((nFrames + num2avg) // 2)]))
        msPFavg = 1000. * float(numpy.average(frameTimes))
        msPFstd = 1000. * float(numpy.std(frameTimes))
        msdrawAvg = 1000. * float(numpy.average(drawTimes))
        msdrawSD = 1000. * float(numpy.std(drawTimes))
        msfree = 1000. * float(numpy.average(freeTimes))

        return msPFavg, msPFstd, msPFmed  # msdrawAvg, msdrawSD, msfree

    def _startOfFlip(self):
        """Custom hardware classes may want to prevent flipping from
        occurring and can override this method as needed.

        Return `True` to indicate hardware flip.
        """
        return True

    def _renderFBO(self):
        """Perform a warp operation.

        (in this case a copy operation without any warping)
        """
        if self.USE_LEGACY_GL:
            GL.glBegin(GL.GL_QUADS)
            GL.glTexCoord2f(0.0, 0.0)
            GL.glVertex2f(-1.0, -1.0)
            GL.glTexCoord2f(0.0, 1.0)
            GL.glVertex2f(-1.0, 1.0)
            GL.glTexCoord2f(1.0, 1.0)
            GL.glVertex2f(1.0, 1.0)
            GL.glTexCoord2f(1.0, 0.0)
            GL.glVertex2f(1.0, -1.0)
            GL.glEnd()
        else:
            gltools.setUniformSampler2D(self._progFBOtoFrame, b'uTexture', 0)
            # `_fboVerts` are already in clip coordinates
            gltools.setUniformMatrix(
                self._progFBOtoFrame, b'uProjectionMatrix', IDENTITY_MATRIX4)
            gltools.setUniformMatrix(
                self._progFBOtoFrame, b'uModelViewMatrix', IDENTITY_MATRIX4)
            gltools.drawClientArrays({
                'gl_Vertex': self._fboVerts, 
                'gl_MultiTexCoord0': self._fboTexCoords}, 
                'GL_QUADS')

    def _prepareFBOrender(self):
        gltools.useProgram(self._progFBOtoFrame)
        # set every flip rather than when `outOfGamut` changes, which can be
        # before the program exists. Ignored if `_progFBOtoFrame` has been
        # replaced by a program without the uniform.
        gltools.setUniformValue(
            self._progFBOtoFrame, b'uClipOutOfGamut',
            int(self.outOfGamut == 'clip'), unifType='int',
            ignoreNotDefined=True)

    def _finishFBOrender(self):
        gltools.useProgram(None)

    def _afterFBOrender(self):
        pass

    def _endOfFlip(self, clearBuffer):
        """Override end of flip with custom color channel masking if required.
        """
        if clearBuffer:
            GL.glClear(GL.GL_COLOR_BUFFER_BIT)


def getMsPerFrame(myWin, nFrames=60, showVisual=False, msg='', msDelay=0.):
    """
    Deprecated: please use the getMsPerFrame method in the
    `psychopy.visual.Window` class.

    Assesses the monitor refresh rate (average, median, SD) under current
    conditions, over at least 60 frames.

    Records time for each refresh (frame) for n frames (at least 60), while
    displaying an optional visual. The visual is just eye-candy to show that
    something is happening when assessing many frames. You can also give it
    text to display instead of a visual, e.g.,
    msg='(testing refresh rate...)'; setting msg implies showVisual == False.
    To simulate refresh rate under
    cpu load, you can specify a time to wait within the loop prior to
    doing the win.flip(). If 0 < msDelay < 100, wait for that long in ms.

    Returns timing stats (in ms) of:

    - average time per frame, for all frames
    - standard deviation of all frames
    - median, as the average of 12 frame times around the median
      (~monitor refresh rate)

    :Author:
        - 2010 written by Jeremy Gray
    """
    return myWin.getMsPerFrame(nFrames=60, showVisual=showVisual, msg=msg,
                               msDelay=0.)
