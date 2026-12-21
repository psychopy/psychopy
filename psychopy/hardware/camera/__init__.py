#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Classes and functions for reading and writing camera streams.

A camera may be used to document participant responses on video or used by the
experimenter to create movie stimuli or instructions.

"""

# Part of the PsychoPy library
# Copyright (C) 2002-2018 Jonathan Peirce (C) 2019-2025 Open Science Tools Ltd.
# Distributed under the terms of the GNU General Public License (GPL).

__all__ = [
    'VIDEO_DEVICE_ROOT_LINUX',
    'CAMERA_UNKNOWN_VALUE',
    'CAMERA_NULL_VALUE',
    'CAMERA_MODE_VIDEO',
    'CAMERA_MODE_CV',
    # 'CAMERA_MODE_PHOTO',
    'CAMERA_API_AVFOUNDATION',
    'CAMERA_API_DIRECTSHOW',
    'CAMERA_API_VIDEO4LINUX2',
    'CAMERA_API_ANY',
    'CAMERA_API_UNKNOWN',
    'CAMERA_API_NULL',
    'CAMERA_LIB_FFPYPLAYER',
    'CAMERA_LIB_PYAV',
    'CAMERA_LIB_OPENCV',
    'CAMERA_LIB_UNKNOWN',
    'CAMERA_LIB_NULL',
    'CameraError',
    'CameraNotReadyError',
    'CameraNotFoundError',
    'CameraFormatNotSupportedError',
    'CameraFrameRateNotSupportedError',
    'CameraFrameSizeNotSupportedError',
    'FormatNotFoundError',
    'PlayerNotAvailableError',
    'Camera',
    'CameraInfo',
    'CameraFrame',
    'BaseCameraDevice',
    'FFPyPlayerCameraDevice',
    'PyAVCameraDevice',
    'OpenCVCameraDevice',
    'MovieWriter',
    'FFPyPlayerMovieWriter',
    'PyAVMovieWriter',
    'OpenCVMovieWriter',
    'getMovieWriterClass',
    'getCameras',
    'getCameraDescriptions',
    'getOpenCameras',
    'closeAllOpenCameras'
]

import os
import os.path
import re
import sys
import platform
import inspect
import atexit
import time
import ctypes
import collections
import queue
import traceback
import numpy as np
import threading

from psychopy.constants import NOT_STARTED
from psychopy.preferences import prefs
from psychopy.hardware import DeviceManager, BaseDevice
from psychopy.sound.audioclip import AudioClip
from psychopy.sound.microphone import Microphone
from psychopy.hardware.microphone import MicrophoneDevice
from psychopy.hardware.microphone._base import BaseMicrophoneDevice
import psychopy.logging as logging
import psychopy.clock as clock

# ------------------------------------------------------------------------------
# Constants
#

# camera status 
CAMERA_STATUS_OK = 'ok'
CAMERA_STATUS_PAUSED = 'paused'
CAMERA_STATUS_EOF = 'eof'

CAMERA_UNKNOWN_VALUE = u'Unknown'  # fields where we couldn't get a value
CAMERA_NULL_VALUE = u'Null'  # fields where we couldn't get a value
CAMERA_NULL_FRAMERATE = -1.0  # frame rate when we couldn't get a value
CAMERA_NULL_FRAMESIZE = (-1, -1)  # frame size when we couldn't get a value

# camera operating modes
CAMERA_MODE_VIDEO = u'video'
CAMERA_MODE_CV = u'cv'
# CAMERA_MODE_PHOTO = u'photo'  # planned, single shot at specified time

# camera libraries for playback and recording
CAMERA_LIB_FFPYPLAYER = u'ffpyplayer'
CAMERA_LIB_PYAV = u'pyav'
CAMERA_LIB_OPENCV = u'opencv'
CAMERA_LIB_UNKNOWN = u'unknown'
CAMERA_LIB_NULL = u'null'

# special values
CAMERA_FRAMERATE_NOMINAL_NTSC = '30.000030'
CAMERA_FRAMERATE_NTSC = 30.000030
VIDEO_DEVICE_ROOT_LINUX = '/dev'

# camera API flags, these specify which API camera settings were queried with
CAMERA_API_AVFOUNDATION = u'AVFoundation'  # mac
CAMERA_API_DIRECTSHOW = u'DirectShow'      # windows
CAMERA_API_VIDEO4LINUX2 = u'Video4Linux2'  # linux
CAMERA_API_ANY = u'Any'                    # any API (OpenCV only)
CAMERA_API_UNKNOWN = u'Unknown'            # unknown API
CAMERA_API_NULL = u'Null'                  # empty field

# FourCC and pixel format mappings, mostly used with AVFoundation to determine
# the FFMPEG decoder which is most suitable for it. Please expand this if you
# know any more!
pixelFormatTbl = {
    'yuvs': 'yuyv422',  # 4:2:2
    '420v': 'nv12',     # 4:2:0
    '2vuy': 'uyvy422'   # QuickTime 4:2:2
}

# Mapping of Video4Linux2 FourCC codes (as `v4l2-ctl` reports them, lower-cased)
# onto the pixel format and codec names FFmpeg knows them by. Formats absent
# from this table are passed to FFmpeg unchanged. Please expand this if you know
# any more!
v4l2FormatTbl = {
    'yuyv': 'yuyv422',    # 4:2:2 packed
    'yvyu': 'yvyu422',
    'uyvy': 'uyvy422',
    'vyuy': 'uyvy422',
    'yu12': 'yuv420p',    # 4:2:0 planar
    'yv12': 'yuv420p',
    'nv12': 'nv12',
    'nv21': 'nv21',
    'yuv420': 'yuv420p',
    'mjpg': 'mjpeg',      # compressed
    'jpeg': 'mjpeg',
    'h264': 'h264',
    'hevc': 'hevc',
    'rgb3': 'rgb24',      # packed RGB
    'bgr3': 'bgr24',
    'rgb4': 'rgba',
    'bgr4': 'bgra',
    'rgbp': 'rgb565le',
    'grey': 'gray',       # monochrome
    'y16 ': 'gray16le',
    'y16': 'gray16le'
}

# Pixel formats whose first plane is the luma (Y) channel, packed one byte per
# pixel, which is the grayscale image object recognizers want. Frames in these
# formats can hand that plane over as-is instead of being run through a colour
# conversion, see `CameraFrame._asGrayscaleFFPyPlayer()`. Packed YUV formats
# (e.g. `yuyv422`) are deliberately absent, their first plane interleaves the
# chroma samples with the luma ones. Note that the luma plane of a limited range
# format is taken as it stands, so it spans 16-235 rather than the full 0-255 a
# colour conversion would have stretched it to. That costs a little contrast,
# which recognizers are indifferent to, and saves converting every frame.
lumaFirstPixelFormats = frozenset((
    'gray',
    'yuv410p', 'yuv411p', 'yuv420p', 'yuv422p', 'yuv440p', 'yuv444p',
    'yuvj411p', 'yuvj420p', 'yuvj422p', 'yuvj440p', 'yuvj444p',
    'nv12', 'nv21'
))

# Pixel formats which OpenCV can convert to grayscale in a single pass, mapped
# onto the name of the `cv2` conversion code which does it. Held as names rather
# than the codes themselves since `cv2` is imported lazily throughout this
# module. Formats absent from here and from `lumaFirstPixelFormats` are
# converted by FFmpeg instead. Please expand this if you know any more!
grayscaleConversionTbl = {
    'rgb24': 'COLOR_RGB2GRAY',
    'bgr24': 'COLOR_BGR2GRAY',
    'rgba': 'COLOR_RGBA2GRAY',
    'bgra': 'COLOR_BGRA2GRAY',
    'yuyv422': 'COLOR_YUV2GRAY_YUY2',
    'uyvy422': 'COLOR_YUV2GRAY_UYVY',
    'yvyu422': 'COLOR_YUV2GRAY_YVYU'
}

# Mapping of capture format names, as the rest of this module spells them,
# onto the FourCC codes OpenCV asks drivers for them by. Both the FFmpeg names
# used on Windows and MacOS and the Video4Linux2 ones used on Linux are listed,
# since either can reach `OpenCVCameraDevice`. Please expand this if you know
# any more!
openCVFourCCTbl = {
    'mjpeg': 'MJPG',      # compressed
    'mjpg': 'MJPG',
    'jpeg': 'MJPG',
    'h264': 'H264',
    'hevc': 'HEVC',
    'yuyv422': 'YUYV',    # 4:2:2 packed
    'yuyv': 'YUYV',
    'yvyu422': 'YVYU',
    'yvyu': 'YVYU',
    'uyvy422': 'UYVY',
    'uyvy': 'UYVY',
    'yuv420p': 'YU12',    # 4:2:0 planar
    'yu12': 'YU12',
    'yv12': 'YV12',
    'nv12': 'NV12',
    'nv21': 'NV21',
    'rgb24': 'RGB3',      # packed RGB
    'rgb3': 'RGB3',
    'bgr24': 'BGR3',
    'bgr3': 'BGR3',
    'gray': 'GREY',       # monochrome
    'grey': 'GREY'
}

# Camera/frame dimension standards
standardResolutions = {
    'vga': (640, 480),
    'svga': (800, 600),
    'xga': (1024, 768),
    'wxga': (1280, 768),
    'wxga+': (1440, 900),
    'sxga': (1280, 1024),
    'wsxga+': (1680, 1050),
    'uxga': (1600, 1200),
    'wuxga': (1920, 1200),
    'wqxga': (2560, 1600),
    'wquxga': (3840, 2400),
    '720p': (1280, 720),
    '1080p': (1920, 1080),
    '2160p': (3840, 2160),
    'uhd': (3840, 2160),
    'dci': (4096, 2160)
}

PREFERED_CAMERA_LIB = CAMERA_LIB_PYAV
CAMERA_LIBS = [  # list of supported camera libraries
    CAMERA_LIB_FFPYPLAYER, 
    CAMERA_LIB_PYAV,
    CAMERA_LIB_OPENCV]  

# Camera library to use when `cameraLib` is None. Leave as None to go by the
# `cameraLib` preference (`prefs.hardware['cameraLib']`); setting it overrides
# the preference for this session.
backend = None

# ------------------------------------------------------------------------------
# Helper functions
#

def _resolveCameraLib(cameraLib=None):
    """Work out which camera library to use when one may not have been named.

    Parameters
    ----------
    cameraLib : str or None
        Library asked for. If `None`, `camera.backend` is used if it has been
        set, otherwise the `cameraLib` preference.

    Returns
    -------
    str
        Name of the camera library to use. Falls back to `PREFERED_CAMERA_LIB`
        if the preference names a library there is no interface for.

    """
    if cameraLib is not None:
        return cameraLib

    if backend is not None:  # set in code, which takes precedence over prefs
        return backend

    cameraLib = prefs.hardware.get('cameraLib', None)
    if cameraLib in CAMERA_LIBS:
        return cameraLib

    if cameraLib:
        logging.warning(
            "Preference `cameraLib` is set to '{}', which is not a supported "
            "camera library (expected one of {}). Using '{}' instead.".format(
                cameraLib, ", ".join(repr(k) for k in CAMERA_LIBS),
                PREFERED_CAMERA_LIB))

    return PREFERED_CAMERA_LIB


def _isSameSetting(current, requested):
    """Compare a setting a camera is using against one which was requested.

    Frame sizes arrive as sequences and everything else as scalars, so
    sequences are compared element-wise and the rest is left to `==`.

    Parameters
    ----------
    current : Any
        Value the camera is presently using.
    requested : Any
        Value which was asked for.

    Returns
    -------
    bool
        `True` if the two amount to the same setting.

    """
    if isinstance(current, (list, tuple)) and \
            isinstance(requested, (list, tuple)):
        return list(current) == list(requested)

    return current == requested


def _isNullFormat(value):
    """Check whether a pixel or codec format value means 'not set'.

    Camera capabilities are reported by a mix of sources which disagree about
    how to say that a field does not apply, and `CameraInfo` coerces whatever
    it is given to a string. This treats all of the spellings in use, including
    the string `'None'` produced by stringifying `None`, as unset.

    Parameters
    ----------
    value : str or None
        Pixel or codec format value to check.

    Returns
    -------
    bool
        `True` if the value does not name a format.

    """
    if value is None:
        return True

    return str(value).strip() in (
        '', 'None', CAMERA_NULL_VALUE, CAMERA_UNKNOWN_VALUE)


# ------------------------------------------------------------------------------
# Exceptions
#
class CameraError(Exception):
    """Base class for errors around the camera."""


class CameraNotReadyError(CameraError):
    """Camera is not ready."""


class CameraNotFoundError(CameraError):
    """Raised when a camera cannot be found on the system."""


class CameraFormatNotSupportedError(CameraError):
    """Raised when a camera cannot use the settings requested by the user."""


class CameraFrameRateNotSupportedError(CameraFormatNotSupportedError):
    """Raised when a camera cannot use the frame rate settings requested by the 
    user."""


class CameraFrameSizeNotSupportedError(CameraFormatNotSupportedError):
    """Raised when a camera cannot use the frame size settings requested by the 
    user."""


class FormatNotFoundError(CameraError):
    """Cannot find a suitable pixel format for the camera."""


class PlayerNotAvailableError(Exception):
    """Raised when a player object is not available but is required."""


# ------------------------------------------------------------------------------
# Classes
#
class CameraInfo:
    """Information about a specific operating mode for a camera attached to the
    system.

    Parameters
    ----------
    index : int
        Index of the camera. This is the enumeration for the camera which is
        used to identify and select it by the `cameraLib`. This value may differ
        between operating systems and the `cameraLib` being used.
    name : str
        Camera name retrieved by the OS. This may be a human-readable name
        (i.e. DirectShow on Windows), an index on MacOS or a path (e.g.,
        `/dev/video0` on Linux). If the `cameraLib` does not support this 
        feature, then this value will be generated.
    frameSize : ArrayLike
        Resolution of the frame `(w, h)` in pixels.
    frameRate : ArrayLike
        Allowable framerate for this camera mode.
    pixelFormat : str
        Pixel format for the stream. If `u'Null'`, then `codecFormat` is being
        used to configure the camera.
    codecFormat : str
        Codec format for the stream.  If `u'Null'`, then `pixelFormat` is being
        used to configure the camera. Usually this value is used for high-def
        stream formats.
    cameraLib : str
        Library used to access the camera. This can be either, 'ffpyplayer',
        'opencv'.
    cameraAPI : str
        API used to access the camera. This relates to the external interface
        being used by `cameraLib` to access the camera. This value can be: 
        'AVFoundation', 'DirectShow' or 'Video4Linux2'.

    """
    __slots__ = [
        '_index',
        '_name',
        '_frameSize',
        '_frameRate',
        '_pixelFormat',
        '_codecFormat',
        '_cameraLib',
        '_cameraAPI'  # API in use, e.g. DirectShow on Windows
    ]

    def __init__(self,
                 index=-1,
                 name=CAMERA_NULL_VALUE,
                 frameSize=(-1, -1),
                 frameRate=-1.0,
                 pixelFormat=CAMERA_UNKNOWN_VALUE,
                 codecFormat=CAMERA_UNKNOWN_VALUE,
                 cameraLib=CAMERA_NULL_VALUE,
                 cameraAPI=CAMERA_API_NULL):

        self.index = index
        self.name = name
        self.frameSize = frameSize
        self.frameRate = frameRate
        self.pixelFormat = pixelFormat
        self.codecFormat = codecFormat
        self.cameraLib = cameraLib
        self.cameraAPI = cameraAPI

    def __repr__(self):
        return (f"CameraInfo(index={repr(self.index)}, "
                f"name={repr(self.name)}, "
                f"frameSize={repr(self.frameSize)}, "
                f"frameRate={self.frameRate}, "
                f"pixelFormat={repr(self.pixelFormat)}, "
                f"codecFormat={repr(self.codecFormat)}, "
                f"cameraLib={repr(self.cameraLib)}, "
                f"cameraAPI={repr(self.cameraAPI)})")

    def __str__(self):
        return self.description()

    @property
    def index(self):
        """Camera index (`int`). This is the enumerated index of this camera.
        """
        return self._index

    @index.setter
    def index(self, value):
        self._index = int(value)

    @property
    def name(self):
        """Camera name (`str`). This is the camera name retrieved by the OS.
        """
        return self._name

    @name.setter
    def name(self, value):
        self._name = str(value)

    @property
    def frameSize(self):
        """Resolution (w, h) in pixels (`ArrayLike` or `None`).
        """
        return self._frameSize

    @frameSize.setter
    def frameSize(self, value):
        if value is None:
            self._frameSize = None
            return
        
        assert len(value) == 2, "Value for `frameSize` must have length 2."
        assert all([isinstance(i, int) for i in value]), (
            "Values for `frameSize` must be integers.")

        self._frameSize = value

    @property
    def frameRate(self):
        """Frame rate (`float`) or range (`ArrayLike`). 
        
        Depends on the backend being used. If a range is provided, then the 
        first value is the maximum and the second value is the minimum frame 
        rate.
        """
        return self._frameRate

    @frameRate.setter
    def frameRate(self, value):
        self._frameRate = value

    @property
    def pixelFormat(self):
        """Video pixel format (`str`). An empty string indicates this field is
        not initialized.
        """
        return self._pixelFormat

    @pixelFormat.setter
    def pixelFormat(self, value):
        self._pixelFormat = str(value)

    @property
    def codecFormat(self):
        """Codec format, may be used instead of `pixelFormat` for some
        configurations. Default is `''`.
        """
        return self._codecFormat

    @codecFormat.setter
    def codecFormat(self, value):
        self._codecFormat = str(value)

    @property
    def cameraLib(self):
        """Camera library these settings are targeted towards (`str`).
        """
        return self._cameraLib

    @cameraLib.setter
    def cameraLib(self, value):
        self._cameraLib = str(value)

    @property
    def cameraAPI(self):
        """Camera API in use to obtain this information (`str`).
        """
        return self._cameraAPI

    @cameraAPI.setter
    def cameraAPI(self, value):
        self._cameraAPI = str(value)

    def frameSizeAsFormattedString(self):
        """Get image size as as formatted string.

        Returns
        -------
        str
            Size formatted as `'WxH'` (e.g. `'480x320'`).

        """
        return '{width}x{height}'.format(
            width=self.frameSize[0],
            height=self.frameSize[1])

    def description(self):
        """Get a description as a string.

        For all backends, this value is guaranteed to be valid after the camera
        has been opened. Some backends may be able to provide this information
        before the camera is opened.

        Returns
        -------
        str
            Description of the camera format as a human readable string.

        """
        codecFormat = self._codecFormat
        pixelFormat = self._pixelFormat
        codec = codecFormat if not pixelFormat else pixelFormat

        if self.frameSize is None:
            frameSize = (-1, -1)
        else:
            frameSize = self.frameSize

        return "[{name}] {width}x{height}@{frameRate}fps, {codec}".format(
            #index=self.index,
            name=self.name,
            width=str(frameSize[0]),
            height=str(frameSize[1]),
            frameRate=str(self.frameRate),
            codec=codec
        )

class _RGBFrameAdapter:
    """Lightweight adapter exposing an `ffpyplayer`-like interface around raw
    RGB24 frame bytes obtained from other capture backends (currently `PyAV`).

    Higher level code in this module (`CameraFrame`, `Camera`) was originally
    written around `ffpyplayer`'s `Image` objects, which expose
    `to_memoryview()` (returning a list whose first element has a `.memview`
    attribute), `get_pixel_format()` and `get_size()`. Wrapping frames decoded
    by other backends in this adapter lets that code stay backend-agnostic
    instead of branching on `captureLib` throughout.

    The same adapter is used by `psychopy.visual.movies` for movie playback, so
    frames from either source can be passed to the same downstream routines.

    Parameters
    ----------
    rgbData : numpy.ndarray or bytes
        Raw RGB24 pixel data, row-major, 3 bytes per pixel. An array is kept
        as-is (made contiguous first if needed) rather than converted to
        `bytes`, which would cost a whole-frame copy per captured frame for no
        benefit; everything downstream reads this through the buffer protocol.
    size : tuple or None
        Frame size as `(width, height)` in pixels. If `None` (the default), the
        size is taken from the shape of `rgbData`, which requires it to be a
        Numpy array.

    """
    __slots__ = ['_data', '_size']

    def __init__(self, rgbData, size=None):
        if isinstance(rgbData, np.ndarray):
            rgbData = np.ascontiguousarray(rgbData)
            if size is None:
                size = (rgbData.shape[1], rgbData.shape[0])

        if size is None:
            raise ValueError(
                "Cannot determine frame size, pass `size` explicitly when "
                "`rgbData` is not a Numpy array.")

        self._data = rgbData
        self._size = (int(size[0]), int(size[1]))

    def to_memoryview(self):
        return [self]

    @property
    def memview(self):
        return self._data

    def get_pixel_format(self):
        return 'rgb24'

    def get_size(self):
        return self._size

    @property
    def width(self):
        return self._size[0]

    @property
    def height(self):
        return self._size[1]

    def to_ndarray(self, format='rgb24'):
        """Get the frame as a Numpy array.

        Provided so that this adapter can stand in for an `av.VideoFrame` as
        well as an `ffpyplayer` image. Only `format='rgb24'` is supported since
        the data held here has already been converted.

        Parameters
        ----------
        format : str
            Pixel format to return the data in. Must be `'rgb24'`.

        Returns
        -------
        numpy.ndarray
            Frame data with shape `(height, width, 3)`.

        """
        if format != 'rgb24':
            raise ValueError(
                "`_RGBFrameAdapter` can only provide 'rgb24' data, got "
                "'{}'.".format(format))

        frameWidth, frameHeight = self._size
        arr = np.frombuffer(self._data, dtype=np.uint8)

        return arr.reshape((frameHeight, frameWidth, 3))


class CameraFrame:
    """Class representing a single frame from a camera stream.

    This class encapsulates a single frame captured from a camera stream,
    along with its associated timestamp information.

    Parameters
    ----------
    image : numpy.ndarray
        The image data of the frame as a Numpy array.
    pts : float
        Presentation timestamp in seconds when this frame was captured since the
        start of the recording.
    absTime : float
        The absolute time in seconds when this frame was captured using the 
        camera's timebase.
    captureLib : str
        The camera library used to capture this frame (e.g., 'ffpyplayer',
        'pyav', 'opencv'). This helps routines passed this object determine the 
        color format and other properties of the frame which may be platform and 
        library dependent.

    """
    _colorData = None
    _pts = -1.0
    _absTime = -1.0
    _captureLib = None

    def __init__(self, colorData, pts=-1.0, absTime=-1.0, captureLib=None):
        self.colorData = colorData
        self.pts = pts
        self.absTime = absTime
        self.captureLib = captureLib

        # detection results
        self._detectedObjects = {}

    @property
    def colorData(self):
        """Get the image data of the frame (`numpy.ndarray`).

        Returns
        -------
        numpy.ndarray
            The image data of the frame as a Numpy array.

        """
        return self._colorData
    
    @colorData.setter
    def colorData(self, value):
        self._colorData = value
    
    @property
    def colorFormat(self):
        """Get the color (pixel) format of the image data (`str`).

        Returns
        -------
        str
            The color format of the image data (e.g., 'RGB', 'BGR').

        """
        if self._captureLib == CAMERA_LIB_FFPYPLAYER:
            return 'RGB'
        elif self._captureLib == CAMERA_LIB_PYAV:
            # PyAV hands over frames in whatever format the camera is streaming
            # in until they are converted, so report the frame's own format
            if isinstance(self._colorData, _RGBFrameAdapter):
                return 'RGB'
            pixFmt = getattr(
                getattr(self._colorData, 'format', None), 'name', None)
            if pixFmt is None:
                return 'Unknown'

            return 'RGB' if pixFmt == 'rgb24' else pixFmt
        elif self._captureLib == CAMERA_LIB_OPENCV:
            # `OpenCVCameraDevice` converts frames on its capture thread, so
            # only frames taken from OpenCV directly are still BGR
            return 'BGR' if isinstance(self._colorData, np.ndarray) else 'RGB'
        else:
            return 'Unknown'
    
    @property
    def frameSize(self):
        """Get the size of the image data (`tuple`).

        Returns
        -------
        tuple
            The size of the image data as a tuple (width, height).

        """
        if self._captureLib == CAMERA_LIB_FFPYPLAYER:
            frameW, frameH = self.colorData.get_size()
            return (frameW, frameH)
        elif self._captureLib == CAMERA_LIB_PYAV:
            # works for both `av.VideoFrame` and `_RGBFrameAdapter`
            return (self.colorData.width, self.colorData.height)
        elif self._captureLib == CAMERA_LIB_OPENCV:
            if isinstance(self.colorData, np.ndarray):
                # OpenCV frames are transposed
                return (self.colorData.shape[1], self.colorData.shape[0])

            return (self.colorData.width, self.colorData.height)
    
    @property
    def pts(self):
        """Get the presentation timestamp of the frame (`float`).

        Returns
        -------
        float
            The presentation timestamp in seconds when this frame was captured 
            since the start of the recording.

        """
        return self._pts
    
    @pts.setter
    def pts(self, value):
        self._pts = float(value)
    
    @property
    def absTime(self):
        """Get the absolute time of the frame (`float`).

        Returns
        -------
        float
            The absolute time in seconds when this frame was captured, on the
            same clock as `Camera.streamTime`.

        """
        return self._absTime

    @absTime.setter
    def absTime(self, value):
        self._absTime = float(value)
    
    @property
    def captureLib(self):
        """Get the camera library used to capture this frame (`str`).

        Returns
        -------
        str
            The camera library used to capture this frame (e.g., 'ffpyplayer',
            'opencv').

        """
        return self._captureLib
    
    @captureLib.setter
    def captureLib(self, value):
        self._captureLib = value
    
    def _asGrayscale(self):
        """Get the frame as a grayscale image, for object detection.

        Returns
        -------
        numpy.ndarray
            Frame data as an 8-bit, single channel array of shape
            `(height, width)`. This may be read-only and may share memory with
            the frame itself, so treat it as belonging to the frame rather than
            writing to it.

        Raises
        ------
        ValueError
            If the frame was captured with a library this cannot get image data
            from.

        """
        import cv2

        # Frames already converted to RGB are wrapped in an adapter whichever
        # library captured them, so that case is handled ahead of the backends.
        if isinstance(self.colorData, _RGBFrameAdapter):
            return cv2.cvtColor(
                self.colorData.to_ndarray(format='rgb24'), cv2.COLOR_RGB2GRAY)

        if self._captureLib == CAMERA_LIB_FFPYPLAYER:
            return self._asGrayscaleFFPyPlayer()
        elif self._captureLib == CAMERA_LIB_PYAV:
            # PyAV can hand over grayscale directly, avoiding a full colour
            # conversion we would only throw away again
            return self.colorData.to_ndarray(format='gray')
        elif self._captureLib == CAMERA_LIB_OPENCV:
            if self.colorData.ndim == 2:  # camera is streaming monochrome
                return self.colorData

            return cv2.cvtColor(self.colorData, cv2.COLOR_BGR2GRAY)

        raise ValueError(
            "Cannot get grayscale image data from a frame captured with "
            "'{}'.".format(self._captureLib))

    def _asGrayscaleFFPyPlayer(self):
        """Get the frame as a grayscale image, for `ffpyplayer` frames.

        Frames are only converted to RGB up front when the camera is in
        `CAMERA_MODE_CV` usage mode, so this has to cope with whatever pixel
        format the camera happens to be streaming in.

        Returns
        -------
        numpy.ndarray
            Frame data as an 8-bit, single channel array of shape
            `(height, width)`.

        """
        import cv2

        frameWidth, frameHeight = self.colorData.get_size()
        pixelFormat = self.colorData.get_pixel_format()

        # `to_memoryview()` hands plane data over packed, without any row
        # padding, so planes can be reshaped by frame size alone
        planeData = self.colorData.to_memoryview()[0].memview

        if pixelFormat in lumaFirstPixelFormats:
            # The first plane is the luma channel, which is the grayscale image
            # already, so it can be used without converting anything.
            return np.frombuffer(planeData, dtype=np.uint8).reshape(
                (frameHeight, frameWidth))

        conversionCode = grayscaleConversionTbl.get(pixelFormat, None)
        if conversionCode is not None:
            planeArray = np.frombuffer(planeData, dtype=np.uint8)
            nChannels = planeArray.size // (frameWidth * frameHeight)

            return cv2.cvtColor(
                planeArray.reshape((frameHeight, frameWidth, nChannels)),
                getattr(cv2, conversionCode))

        # Uncommon format which OpenCV cannot take apart itself, so fall back on
        # FFmpeg to do the conversion. This builds a scaling context per frame,
        # which is slow, but formats reaching here are rare.
        from ffpyplayer.pic import SWScale

        sws = SWScale(frameWidth, frameHeight, pixelFormat, ofmt='gray')
        grayImage = sws.scale(self.colorData)
        grayData = np.frombuffer(
            grayImage.to_memoryview()[0].memview, dtype=np.uint8)

        # copied since the array would otherwise point into `grayImage`, which
        # nothing keeps alive past the end of this call
        return grayData.reshape((frameHeight, frameWidth)).copy()

    def _asRGB(self):
        """Get the frame as an RGB image.

        Returns
        -------
        numpy.ndarray
            Frame data as an 8-bit, three channel array of shape
            `(height, width, 3)` with channels in RGB order. This may be
            read-only and may share memory with the frame itself, so treat it
            as belonging to the frame rather than writing to it.

        Raises
        ------
        ValueError
            If the frame was captured with a library this cannot get image data
            from.

        """
        import cv2

        # Frames already converted to RGB are wrapped in an adapter whichever
        # library captured them, so that case is handled ahead of the backends.
        if isinstance(self.colorData, _RGBFrameAdapter):
            return self.colorData.to_ndarray(format='rgb24')

        if self._captureLib == CAMERA_LIB_FFPYPLAYER:
            return self._asRGBFFPyPlayer()
        elif self._captureLib == CAMERA_LIB_PYAV:
            # PyAV can convert to RGB itself, whatever the camera is streaming
            return self.colorData.to_ndarray(format='rgb24')
        elif self._captureLib == CAMERA_LIB_OPENCV:
            if self.colorData.ndim == 2:  # camera is streaming monochrome
                return cv2.cvtColor(self.colorData, cv2.COLOR_GRAY2RGB)

            return cv2.cvtColor(self.colorData, cv2.COLOR_BGR2RGB)

        raise ValueError(
            "Cannot get RGB image data from a frame captured with "
            "'{}'.".format(self._captureLib))

    def _asRGBFFPyPlayer(self):
        """Get the frame as an RGB image, for `ffpyplayer` frames.

        Frames are only converted to RGB up front when the camera is in
        `CAMERA_MODE_CV` usage mode, so this has to cope with whatever pixel
        format the camera happens to be streaming in.

        Returns
        -------
        numpy.ndarray
            Frame data as an 8-bit, three channel array of shape
            `(height, width, 3)` with channels in RGB order.

        """
        frameWidth, frameHeight = self.colorData.get_size()
        pixelFormat = self.colorData.get_pixel_format()

        if pixelFormat == 'rgb24':
            # `to_memoryview()` hands plane data over packed, without any row
            # padding, so the plane can be reshaped by frame size alone
            planeData = self.colorData.to_memoryview()[0].memview

            return np.frombuffer(planeData, dtype=np.uint8).reshape(
                (frameHeight, frameWidth, 3))

        # Let FFmpeg do the conversion, which covers every format the camera
        # might be streaming in. This builds a scaling context per frame, which
        # is slow, but frames are only converted this way one at a time.
        from ffpyplayer.pic import SWScale

        sws = SWScale(frameWidth, frameHeight, pixelFormat, ofmt='rgb24')
        rgbImage = sws.scale(self.colorData)
        rgbData = np.frombuffer(
            rgbImage.to_memoryview()[0].memview, dtype=np.uint8)

        # copied since the array would otherwise point into `rgbImage`, which
        # nothing keeps alive past the end of this call
        return rgbData.reshape((frameHeight, frameWidth, 3)).copy()

    def save(self, filename):
        """Save the frame to an image file.

        The frame is converted to RGB, whatever format the camera captured it
        in, and written to `filename`. The image format is taken from the
        file extension, so saving as a PNG is a matter of asking for a name
        ending in `.png`. A name without an extension is saved as a TIFF,
        which keeps the frame exactly as the camera delivered it rather than
        putting compression artifacts in it.

        Parameters
        ----------
        filename : str
            Path of the file to write the frame to. If the name has no
            extension, `'.tif'` is appended to it.

        Returns
        -------
        str
            Path the frame was written to, which is `filename` with an
            extension added if it did not have one.

        Raises
        ------
        ValueError
            If the frame was captured with a library this cannot get image data
            from, or if the file extension does not name an image format which
            can be written.

        Example
        -------
        Save the most recent frame from a camera as a PNG::

            cam.update()
            cam.lastFrame.save('participant_photo.png')

        """
        from PIL import Image

        filename = str(filename)
        if not os.path.splitext(filename)[1]:
            filename += '.tif'

        # converted before the file is opened so that a frame which cannot be
        # read reports that, rather than leaving an empty file behind
        rgbImage = Image.fromarray(self._asRGB(), mode='RGB')

        try:
            rgbImage.save(filename)
        except (ValueError, KeyError) as err:
            # PIL says which extensions it knows, which is more use here than
            # the frame being lost to an error about the file name
            raise ValueError(
                "Cannot save camera frame to '{}', the file extension does "
                "not name an image format which can be written ({}).".format(
                    filename, err))

        logging.debug(
            "Saved camera frame with pts={} to '{}'.".format(
                self.pts, filename))

        return filename

    def detectObjects(self, recognizer, refresh=False, **kwargs):
        """Detect objects in the frame using the specified recognizer.

        Multiple recognizers can be passed as a list for batch processing which 
        is more efficient than calling this method multiple times on the same 
        frame with different recognizers.

        Results are cached on the frame, so asking it for the same recognizer
        and options again hands back the detections already made rather than
        running the recognizer a second time. Recognizers the frame has not been
        run through yet are run whatever it has been asked for before, so the
        returned dictionary always covers every recognizer passed to the call.

        Parameters
        ----------
        recognizer : Any
            The object recognizer to use for detecting objects in the frame.
            Usually an instance of a class derived from
            `psychopy.tools.imagetools.BaseObjectRecognizer`. A list or tuple of
            them may be passed to run several over the frame at once.
        refresh : bool, optional
            If `True`, forces re-detection of objects even if results are
            already cached. Default is `False`.
        **kwargs : dict
            Additional keyword arguments to pass to the recognizer's
            `detectObjects()` method. These count towards which cached results
            match, so the same recognizer asked for with different options is
            run again rather than handed the previous results.
        
        Returns
        -------
        dict
            A dictionary containing detection results for each recognizer passed
            in. The keys are the recognizer names and the values are
            dictionaries with the following keys:
                - 'pts': Presentation timestamp of the frame.
                - 'count': Number of objects detected.
                - 'objects': List of detected objects with their details.

            The structure of each detected object depends on the recognizer, see
            the documentation of the specific recognizer for details.

        Raises
        ------
        ValueError
            If two recognizers passed in the same call go by the same name, as
            one's results would otherwise silently displace the other's, or if
            the frame was captured with a library this cannot get image data
            from.

        Example
        -------
        Detect faces in a camera frame using Haar cascade classifiers:

            import psychopy.tools.imagetools as imagetools

            # load the pre-trained face recognizer
            faceRecognizer = imagetools.HaarCascadeObjectRecognizer(
                'haarcascade_frontalface_default.xml')

            # in main loop after opening a camera interface with handle 'cam'
            cam.update()  # update the camera to get the latest frame
            recentFrame = cam.lastFrame  

            detected = recentFrame.detectObjects(faceRecognizer)
        
        Passing a list of recognizers for batch processing:

            # A list of recognizers, index indicates detection order. We are
            # assigning names to each recognizer which will be used as keys in 
            # the results dictionary.
            recognizers = [
                imagetools.HaarCascadeObjectRecognizer(
                    'haarcascade_frontalface_default.xml', name='face'),
                imagetools.HaarCascadeObjectRecognizer(
                    'haarcascade_eye.xml', name='eye')
            ]

            detected = recentFrame.detectObjects(recognizers)

            # get the results for each recognizer
            faces = detected['face']
            eyes = detected['eye']

            # get position of the first detected face (if any)
            if faces['count'] > 0:
                firstFace = faces['objects'][0]
                x, y, w, h = firstFace['rect']

        """
        if not isinstance(recognizer, (list, tuple)):
            recognizer = [recognizer]

        # Name each recognizer for the results dictionary. Two recognizers going
        # by the same name would have one's results silently displace the
        # other's, so that is refused rather than handing back a result short of
        # the detections which were asked for.
        recogNames = []
        for recogIdx, recog in enumerate(recognizer):
            recogName = getattr(recog, 'name', None)
            if recogName is None:
                recogName = '{}#{}'.format(type(recog).__name__, recogIdx)

            if recogName in recogNames:
                raise ValueError(
                    "Two recognizers passed to `detectObjects()` go by the name "
                    "'{}'. Give each recognizer a distinct `name` so that their "
                    "results can be told apart.".format(recogName))

            recogNames.append(recogName)

        # Cached detections are keyed by the recognizer which made them and the
        # options it was given, so that asking a frame for a recognizer it has
        # not been run through yet runs it, instead of handing back the results
        # of whatever it was asked for last.
        optionsKey = repr(sorted(kwargs.items()))
        toDetect = [
            (recogName, recog) for recogName, recog in zip(
                recogNames, recognizer)
            if refresh or (recog, optionsKey) not in self._detectedObjects]

        if toDetect:  # nothing to convert if every recognizer has been run
            grayFrame = self._asGrayscale()
            for recogName, recog in toDetect:
                detectedObjs = recog.detectObjects(grayFrame, **kwargs)

                self._detectedObjects[(recog, optionsKey)] = {
                    'pts': self.pts,
                    'count': len(detectedObjs),
                    'objects': detectedObjs
                }

        return {
            recogName: self._detectedObjects[(recog, optionsKey)]
            for recogName, recog in zip(recogNames, recognizer)}


class BaseCameraDevice(BaseDevice):
    """Class providing an interface with a camera attached to the system.
    
    This interface handles the opening, closing, and reading of camera streams.

    This class is both the base class for the camera backends and the class
    which picks between them. Making a `BaseCameraDevice` directly gives back
    a device from the backend for `cameraLib`. If that isn't given, the
    preferred library is used: `camera.backend` if it has been set, otherwise
    the `cameraLib` preference::

        cam = BaseCameraDevice("Webcam")                     # preferred library
        cam = BaseCameraDevice("Webcam", cameraLib="opencv")  # OpenCV

    The backends don't register with DeviceManager themselves, so it lists
    each camera once, as a `BaseCameraDevice`, whichever backend is used.
    Because the backends subclass this class, `isinstance(cam,
    BaseCameraDevice)` holds for every camera device.

    A camera can only be streamed from once, so there is at most one device
    object per camera however many clients are reading from it. Creating a
    device for a camera which is already open gives back the device already
    streaming from it rather than a new object, see `__new__()`. Clients
    register themselves with `bind()` to be given frames as they arrive, and
    the stream stays up until the last of them has called `unbind()` and
    `close()`.

    Parameters
    ----------
    device : Any
        Camera device to open a stream with. The type of this value is dependent
        on the platform and the camera library being used. This can be an integer
        index, a string representing the camera device name.
    pollingInterval : float or None
        Interval in seconds to poll the camera stream for new frames. If `None`,
        the default polling interval is used which is equal to the frame rate. 
        The default value is `None`.
    cameraLib : str or None
        Only used when making a `BaseCameraDevice` directly. Camera library
        the device should use, one of `'ffpyplayer'`, `'pyav'` or `'opencv'`.
        If `None`, the preferred library is used: `camera.backend` if it has
        been set, otherwise the `cameraLib` preference.

    """
    _captureLib = ''
    _device = None  # name/path/index identifying the device to the backend
    _cameraClients = ()  # clients bound to this stream, see `bind()`
    _cameraClientsLock = None  # guards `_cameraClients`, see `__init__()`
    _ptsAnchor = None  # (pts, local time) of the first frame, see `_absTimeForPTS()`
    _pollingTimerThread = None  # thread driving `_poll()`, see `_setupAutoPolling()`
    _pollingInterval = None  # seconds between polls

    # Camera devices which are presently streaming, keyed by capture library
    # and device name. A camera can only be opened once, so asking for one
    # which is already open hands back the device streaming from it rather
    # than opening the hardware again, see `__new__()`. This mapping lives on
    # the base class so that every backend shares it, with the capture library
    # in the key keeping devices from different backends apart.
    _deviceInstances = {}
    _deviceInstancesLock = threading.RLock()
    # Set by `__new__()` on a device it is handing back to a second caller and
    # cleared by `_isReusedInstance()` when `__init__()` checks for it.
    _isSharedInstance = False
    _resolvedProfile = None  # camera this device is for, resolved by `__new__()`

    def __new__(cls, device=None, *args, **kwargs):
        """Get a device object for a camera, creating one only if needed.

        A camera can be opened only once, so several clients which name the
        same camera have to share a single device object rather than each
        opening the hardware. That sharing is arranged here: if the camera
        `device` names is already open, the device streaming from it is
        returned in place of a new object. Every subclass `__init__()` returns
        straight away in that case, see `_isReusedInstance()`, leaving the
        running stream and the clients already bound to it untouched.

        Called on `BaseCameraDevice` itself, this makes the device with the
        backend picked by `resolveBackend()` instead. Python then calls that
        backend's `__init__()`, once, as the object is an instance of it.

        Parameters
        ----------
        device : int, str, dict or None
            Camera the device is being asked for, as the constructor takes it.

        Returns
        -------
        BaseCameraDevice
            Device object for the camera, either newly created or the one
            already streaming from that camera.

        """
        if cls is BaseCameraDevice:
            backendCls = cls.resolveBackend(kwargs.get('cameraLib', None))
            return backendCls.__new__(backendCls, device, *args, **kwargs)

        profile = None
        try:
            profile = cls._resolveDeviceProfile(device)
        except (CameraError, NotImplementedError):
            # leave it to `__init__()` to report what is wrong with `device`
            pass

        if profile is None:
            return super().__new__(cls)

        with cls._deviceInstancesLock:
            openDevice = cls._deviceInstances.get(
                cls._instanceKeyFor(profile), None)
            if openDevice is not None and openDevice.isOpen:
                logging.debug(
                    "Camera '{}' is already open, returning the device "
                    "already streaming from it.".format(
                        profile['deviceName']))
                openDevice._isSharedInstance = True
                return openDevice

            newDevice = super().__new__(cls)
            newDevice._resolvedProfile = profile

            return newDevice

    def __init__(self, *args, **kwargs):
        super().__init__()

        self._cameraClients = []
        self._cameraClientsLock = threading.RLock()
        self._ptsAnchor = None

    # --------------------------------------------------------------------------
    # Device identity and sharing
    #
    # A camera can only be streamed from once, so the device object which owns
    # that stream is shared by all its clients. These work out which camera a
    # device refers to and keep track of which cameras are presently open.
    #

    @classmethod
    def _resolveDeviceProfile(cls, device):
        """Resolve a device specifier onto the profile of the camera it names.

        Parameters
        ----------
        device : int, str or dict
            Index into `getAvailableDevices()`, name of the camera as the OS
            reports it, or a device profile as `getAvailableDevices()` returns
            them.

        Returns
        -------
        dict
            Profile of the camera `device` names.

        Raises
        ------
        CameraNotFoundError
            If no camera attached to the system matches `device`.

        """
        if isinstance(device, dict):
            return device

        if isinstance(device, int):
            availableDevices = cls.getAvailableDevices()
            if not 0 <= device < len(availableDevices):
                raise CameraNotFoundError(
                    "Cannot find camera with index {}, {} camera(s) are "
                    "available.".format(device, len(availableDevices)))
            device = availableDevices[device]['deviceName']

        if isinstance(device, str):
            for profile in cls.getAvailableDevices():
                if profile['deviceName'] == device:
                    return profile

        raise CameraNotFoundError(
            "Cannot find camera with index or name '{}'.".format(device))

    def _getDeviceProfile(self, device):
        """Get the profile of the camera this device was created for.

        This is what subclass `__init__()` methods take their `info` from.
        `__new__()` has usually resolved it already, in which case the cached
        result is returned rather than the camera list being walked again.

        Parameters
        ----------
        device : int, str or dict
            Camera specifier the constructor was called with.

        Returns
        -------
        dict
            Profile of the camera `device` names.

        """
        if self._resolvedProfile is None:
            self._resolvedProfile = self._resolveDeviceProfile(device)

        return self._resolvedProfile

    @classmethod
    def _instanceKeyFor(cls, profile):
        """Get the key a camera is registered under in `_deviceInstances`.

        Parameters
        ----------
        profile : dict
            Profile of the camera, as `_resolveDeviceProfile()` returns.

        Returns
        -------
        tuple
            Key identifying the camera within the registry of open devices.

        """
        return cls._captureLib, profile['deviceName']

    def _isReusedInstance(self, **requested):
        """Whether this object is a device which is already open.

        Subclass `__init__()` methods call this first and return immediately
        if it is `True`, since re-running initialisation on a device which is
        already streaming would pull the stream out from under the clients
        bound to it.

        Parameters
        ----------
        **requested
            Settings the constructor was called with, checked against those
            the open device is actually using so that any which cannot be
            honoured are reported. A value of `None` means "whatever the
            camera is doing" and is skipped.

        Returns
        -------
        bool
            `True` if this object is an already open device being shared.

        """
        if not self._isSharedInstance:
            return False

        # One-shot flag, cleared here so that a later re-initialisation of
        # this same object is not mistaken for a shared one.
        self._isSharedInstance = False

        for name, value in requested.items():
            if value is None:  # caller did not ask for anything in particular
                continue
            current = getattr(self, name, None)
            if _isSameSetting(current, value):
                continue
            logging.warning(
                "Camera '{}' is already open with {}={}, so the {} requested "
                "for this client cannot be applied while the stream is "
                "shared.".format(self._device, name, current, value))

        return True

    def _registerOpenDevice(self):
        """Record this device as the one streaming from its camera.

        Called by `open()` once the stream is up, so that a later request for
        the same camera is given this device instead of opening the hardware a
        second time. A device which fails to open is never registered.

        """
        with self._deviceInstancesLock:
            self._deviceInstances[self._instanceKeyFor(self.info)] = self

    def _unregisterOpenDevice(self):
        """Drop this device from the registry of open camera devices.

        Called by `close()` once the camera has been released, so that the
        next request for that camera opens it afresh.

        """
        key = self._instanceKeyFor(self.info)
        with self._deviceInstancesLock:
            if self._deviceInstances.get(key, None) is self:
                del self._deviceInstances[key]

    @classmethod
    def getOpenDevices(cls):
        """Get the camera devices which are presently open.

        Called on a backend class this gives only that backend's devices,
        called on `BaseCameraDevice` it gives them all.

        Returns
        -------
        list
            Open camera devices, each of which may have any number of clients
            bound to it.

        """
        with cls._deviceInstancesLock:
            return [device for device in cls._deviceInstances.values()
                    if isinstance(device, cls) and device.isOpen]

    def _forceClose(self):
        """Close the camera even if clients are still bound to it.

        `close()` leaves the stream running while any client is still bound,
        which is what allows several clients to share one camera. Shutdown
        cannot wait for those clients to unbind, so this drops them first.

        """
        if self._cameraClientsLock is not None:
            with self._cameraClientsLock:
                self._cameraClients = []
        else:
            self._cameraClients = []

        self.close()

    @classmethod
    def resolveBackend(cls, cameraLib=None):
        """Get the backend class for a camera library.

        `DeviceManager` also uses this, to know that a device made as a
        `BaseCameraDevice` is an instance of one of its backends.

        Parameters
        ----------
        cameraLib : str or None
            Camera library to use, one of `'ffpyplayer'`, `'pyav'` or
            `'opencv'`. If `None`, the preferred library is used:
            `camera.backend` if it has been set, otherwise the `cameraLib`
            preference.

        Returns
        -------
        type
            Subclass of `BaseCameraDevice` which opens camera streams using
            `cameraLib`.

        """
        return getCameraDeviceClass(cameraLib)

    @classmethod
    def getCameras(cls, cameraLib=None):
        """Get a list of available camera devices on the system.

        Backends must override this. Called on `BaseCameraDevice`, it gives
        the cameras found by the backend for `cameraLib`.

        Parameters
        ----------
        cameraLib : str or None
            Only used on `BaseCameraDevice`: camera library to find cameras
            with. If `None`, the preferred library is used: `camera.backend`
            if it has been set, otherwise the `cameraLib` preference.

        Returns
        -------
        dict
            Formats each camera supports, keyed by camera.

        """
        if cls is not BaseCameraDevice:
            raise NotImplementedError(
                "{} must implement getCameras()".format(cls.__name__))

        return cls.resolveBackend(cameraLib).getCameras()

    @classmethod
    def getAvailableDevices(cls, best=False):
        """Get a list of available camera devices on the system.

        Backends must override this. Called on `BaseCameraDevice`, it gives
        the cameras found by the backend for the preferred library
        (`camera.backend` if it has been set, otherwise the `cameraLib`
        preference), with
        `deviceClass` set to `BaseCameraDevice` so that a device made from one
        of them uses whichever backend is selected when it is made.

        Parameters
        ----------
        best : bool, optional
            If True, return only the best available camera device. The definition
            of "best" is dependent on the platform and the camera library being
            used. The default value is False, which returns all available camera
            devices.

        Returns
        -------
        list[dict]
            List of dictionaries containing the parameters needed to initialise
            each device.

        """
        if cls is not BaseCameraDevice:
            raise NotImplementedError(
                "{} must implement getAvailableDevices()".format(cls.__name__))

        profiles = cls.resolveBackend().getAvailableDevices(best=best)
        for profile in profiles:
            profile['deviceClass'] = "psychopy.hardware.camera.BaseCameraDevice"

        return profiles

    @property
    def captureLib(self):
        """Camera library in use (`str`). This is the camera library being used
        to access the camera. This can be either, 'ffpyplayer', 'opencv'.
        """
        return self._captureLib
    
    @property
    def captureAPI(self):
        """Camera API in use (`str`). This is the camera API being used to access
        the camera. This can be either, 'AVFoundation', 'DirectShow' or 
        'Video4Linux2'.
        """
        raise NotImplementedError(
            "This method must be implemented by subclasses.")
    
    @property
    def pollingInterval(self):
        """Polling interval in seconds (`float` or `None`). This is the interval
        in seconds to poll the camera stream for new frames. If `None`, the
        default polling interval is used which is equal to the frame rate.
        """
        raise NotImplementedError(
            "This method must be implemented by subclasses.")
    
    @property
    def streamTime(self):
        """Current stream time in seconds (`float`).
        
        This is the current stream time in seconds. It is calculated as the
        difference between the current time and the absolute recording start
        time. If the camera stream is not open, this will return `-1.0`.
        
        """
        return -1.0
    
    @property
    def index(self):
        """Camera index (`int`). This is the enumerated index of this camera.
        """
        raise NotImplementedError(
            "This method must be implemented by subclasses.")
    
    @property
    def name(self):
        """Camera name (`str`). This is the camera name retrieved by the OS.
        """
        raise NotImplementedError(
            "This method must be implemented by subclasses.")
    
    @property
    def frameSize(self):
        """Current frame size in pixels (`tuple` of `int`).
        
        This is the current frame size in pixels. It is calculated as the
        difference between the current time and the absolute recording start
        time. If the camera stream is not open, this will return `(-1, -1)`.
        
        """
        return (-1, -1)

    @property
    def frameRate(self):
        """Current frame rate in frames per second (`float`).
        
        This is the current frame rate in frames per second. It is calculated as the
        difference between the current time and the absolute recording start
        time. If the camera stream is not open, this will return `-1.0`.
        
        """
        return -1.0
    
    @property
    def frameCount(self):
        """Current frame count (`int`).
        
        This is the current frame count. It is calculated as the
        difference between the current time and the absolute recording start
        time. If the camera stream is not open, this will return `-1`.
        
        """
        return -1
    
    @property
    def codecFormat(self):
        """Current codec format (`str`).
        
        This is the current codec format. It is calculated as the
        difference between the current time and the absolute recording start
        time. If the camera stream is not open, this will return `u'Null'`.
        
        """
        return ''

    @property
    def pixelFormat(self):
        """Current pixel format (`str`).
        
        This is the current pixel format. It is calculated as the
        difference between the current time and the absolute recording start
        time. If the camera stream is not open, this will return `u'Null'`.
        
        """
        return ''
    
    @property
    def isOpen(self):
        """Whether the camera stream is open (`bool`).
        
        This is a boolean value indicating whether the camera stream is open.
        If the camera stream is not open, this will return `False`.
        
        """
        return False
    
    @property
    def isReady(self):
        """Whether the camera stream is ready to read frames (`bool`).
        
        This is a boolean value indicating whether the camera stream is ready
        to read frames. If the camera stream is not open, this will return `False`.
        
        """
        return False
    
    def open(self, *args, **kwargs):
        """Open the camera stream.

        This method opens the camera stream and prepares it for reading frames.
        If the camera stream is already open, this method will do nothing.

        """
        raise NotImplementedError(
            "This method must be implemented by subclasses.")
    
    def close(self):
        """Close the camera stream.

        This method closes the camera stream and releases any resources
        associated with it. If the camera stream is not open, this method will
        do nothing.

        """
        raise NotImplementedError(
            "This method must be implemented by subclasses.")
    
    def createStream(self, *args, **kwargs):
        """Create a camera stream.

        This method creates a camera stream and prepares it for reading frames.
        If the camera stream is already open, this method will do nothing.

        """
        raise NotImplementedError(
            "This method must be implemented by subclasses.")
    
    # def update(self, *args, **kwargs):
    #     """Update the camera stream.

    #     This method updates the camera stream and retrieves any new frames
    #     available. If the camera stream is not open, this method will do nothing.

    #     """
    #     raise NotImplementedError(
    #         "This method must be implemented by subclasses.")

    # --------------------------------------------------------------------------
    # Client registration and polling
    #
    # These are shared by all capture backends. Backends are responsible only
    # for producing frames in `_getFrames()`; dispatching them to clients and
    # scheduling the polling which drives that is handled here.
    #

    @property
    def clientCount(self):
        """Get the number of clients registered to receive frames from this 
        camera stream.

        Returns
        -------
        int
            Number of registered clients.

        """
        return len(self._cameraClients)

    def bind(self, client):
        """Register a client to receive new frames from the camera stream.

        Parameters
        ----------
        client : object
            Client object that has an `onNewFrames(frames)` method to receive 
            new frames.

        """
        with self._cameraClientsLock:
            if client not in self._cameraClients:
                self._cameraClients.append(client)

    def unbind(self, client):
        """Unregister a client from receiving new frames from the camera stream.

        Parameters
        ----------
        client : object
            Client object that was previously registered to receive new frames.

        """
        with self._cameraClientsLock:
            if client in self._cameraClients:
                self._cameraClients.remove(client)

    def _onNewFrames(self, frames):
        """Callback function called when new frames are available from the 
        camera stream.
        
        Parameters
        ----------
        frames : list of tuples
            List of tuples containing the frames and their timestamps. Each tuple
            contains (frame, frame index, timestamp).

        """
        # Dispatch off a copy of the client list: clients bind and unbind
        # from the main thread while this runs on the polling thread. A client
        # which raises must not stop the frames reaching the others, nor take
        # the polling thread (and with it the stream every other client is
        # reading) down with it.
        with self._cameraClientsLock:
            clients = list(self._cameraClients)

        for client in clients:
            try:
                client._onNewFrames(frames)
            except Exception:
                logging.error(
                    "Error dispatching frames from camera '{}' to client "
                    "{}:\n{}".format(
                        self._device, client, traceback.format_exc()))

    def _absTimeForPTS(self, pts, tReceived):
        """Map a stream presentation timestamp onto the local clock.

        Cameras timestamp frames on a clock of their own choosing: some count
        from zero at the start of the stream, others report a system clock which
        may or may not be the one `time.monotonic()` reads. Callers wanting to
        line frames up against events elsewhere in the experiment need a time
        they can compare, so the first frame seen anchors the stream's clock to
        the local one and every frame after that is placed relative to it.

        Anchoring rather than simply timestamping frames on arrival keeps the
        spacing between frames as the camera reported it, which matters because
        frames are usually handed over in bursts when the stream is polled.

        Parameters
        ----------
        pts : float or None
            Presentation timestamp of the frame in seconds, as the camera
            reported it. If `None` or negative, the arrival time is used
            instead.
        tReceived : float
            Local time in seconds, from `time.monotonic()`, at which the frame
            was received.

        Returns
        -------
        float
            Time the frame was captured, on the local monotonic clock.

        """
        if pts is None or pts < 0:
            return tReceived

        if self._ptsAnchor is None:  # first frame of the stream sets the anchor
            self._ptsAnchor = (pts, tReceived)

        ptsAtAnchor, tAtAnchor = self._ptsAnchor
        absTime = tAtAnchor + (pts - ptsAtAnchor)

        if absTime > tReceived:
            # A frame cannot have been captured after it was handed to us, so an
            # anchor which puts it there was itself set on a frame that had been
            # sitting in a buffer. Re-anchor on this frame, which was delivered
            # sooner; over the first few frames this settles on the lowest
            # latency the stream has shown.
            self._ptsAnchor = (pts, tReceived)
            absTime = tReceived

        return absTime

    def _getFrames(self):
        """Get the most recent frames from the camera stream.

        This is called by the `_poll()` method to read frames from the camera
        stream. It reads all available frames until there are no more and
        dispatches them to bound clients via the `_onNewFrames()` method.

        Returns
        -------
        list
            List of tuples containing the frames and their timestamps. Each
            tuple contains `(frame, frame index, pts, absTime)`, where `pts` is
            the timestamp the camera reported and `absTime` is that mapped onto
            the local monotonic clock by `_absTimeForPTS()`.

        """
        raise NotImplementedError(
            "This method must be implemented by subclasses.")

    def _poll(self):
        """Poll the camera stream for new frames.

        This method must be called at regular intervals to read frames from the 
        camera stream. It reads all available frames until there are no more and
        dispatches them to bound clients via the `_onNewFrames()` method. If
        this method is not called before the camera stream buffer fills up, 
        frames will be dropped.

        If the camera stream is paused, this method will not read any frames and
        will return immediately.

        If automatic polling is setup via `_setupAutoPolling()`, this method
        will be called automatically. Otherwise, the user must call this method
        manually using a code component.

        """
        self._getFrames()  # get the most recent frames

    def _setupAutoPolling(self):
        """Set up automatic polling of the camera stream to read frames at 
        regular intervals.
        
        This method sets up a thread that calls the `_poll` method at regular 
        intervals defined by `self._pollingInterval`. The `_poll` method reads 
        frames from the camera stream and processes them.

        """
        if self._pollingTimerThread is not None:
            self._pollingTimerThread.cancel()

        logging.debug(
            "Setting up automatic polling of the camera stream every {} seconds.".format(
                self._pollingInterval))

        # set up a thread to call the poll method at regular intervals
        class PollingTimerThread(threading.Thread):
            """Thread class used to call the poll method at regular 
            intervals.
            """
            def __init__(self, interval, function):
                super().__init__()
                self.interval = interval
                self.function = function
                self._stop_event = threading.Event()

            def run(self):
                # `wait()` returns True once the event is set, so a thread
                # cancelled while sleeping stops there rather than polling one
                # last time against a stream which is being torn down
                while not self._stop_event.wait(self.interval):
                    self.function()

            def cancel(self):
                self._stop_event.set()

        # set up a thread to call the poll method at regular intervals
        self._pollingTimerThread = PollingTimerThread(
            self._pollingInterval, 
            self._poll)
        self._pollingTimerThread.daemon = True
        self._pollingTimerThread.start()

    def _stopAutoPolling(self):
        """Stop automatic polling of the camera stream, if it is running.

        This waits for the polling thread to finish, so that it cannot be part
        way through reading the stream when the caller goes on to close it.

        """
        if self._pollingTimerThread is None:
            return

        self._pollingTimerThread.cancel()

        # the thread sleeps for one polling interval at a time, so this returns
        # promptly; guard against joining ourselves if a client ever calls this
        # from within a poll
        if self._pollingTimerThread is not threading.current_thread():
            self._pollingTimerThread.join(
                timeout=max(5.0, (self._pollingInterval or 0.0) * 5.0))
            if self._pollingTimerThread.is_alive():
                logging.error(
                    "Timed out waiting for the polling thread for camera '{}' "
                    "to stop.".format(self._device))

        self._pollingTimerThread = None
        logging.debug(
            "Stopped automatic polling of the camera stream for device "
            "'{}'.".format(self._device))

    def description(self):
        """Get a description of the camera stream.

        This method returns a string description of the camera stream, including
        information about the camera device, frame size, frame rate, and pixel
        format.

        Returns
        -------
        str
            Description of the camera stream.

        """
        return self.descriptionAsFormattedString()

    def frameSizeAsFormattedString(self):
        """Get image size as as formatted string.

        Returns
        -------
        str
            Size formatted as `'WxH'` (e.g. `'480x320'`).

        """
        frameSize = self.frameSize if self.frameSize is not None else (-1, -1)

        return '{width}x{height}'.format(
            width=frameSize[0],
            height=frameSize[1])
    
    def descriptionAsFormattedString(self):
        """Get a formatted string description of the camera stream.

        Returns
        -------
        str
            Formatted string description of the camera stream.

        """
        frameSize = self.frameSize if self.frameSize is not None else (-1, -1)
        
        return "[{name}] {width}x{height}@{frameRate}fps, {codec}".format(
            name=self.name,
            width=str(frameSize[0]),
            height=str(frameSize[1]),
            frameRate=str(self.frameRate),
            codec=self.codecFormat if self.codecFormat != '' else self.pixelFormat
        )

    def getMetadata(self):
        """Get metadata about the camera stream.

        Returns
        -------
        dict
            Mapping describing the stream, with the keys `'name'`,
            `'src_vid_size'`, `'frame_rate'`, `'pixel_format'`,
            `'codec_format'`, `'capture_lib'` and `'capture_api'`. Values are
            only meaningful once the stream has been opened.

        """
        frameSize = self.frameSize if self.frameSize is not None else (-1, -1)

        return {
            'name': self.name,
            'src_vid_size': tuple(frameSize),
            'frame_rate': self.frameRate,
            'pixel_format': self.pixelFormat,
            'codec_format': self.codecFormat,
            'capture_lib': self.captureLib,
            'capture_api': self.captureAPI}

    @classmethod
    def getDeviceCapabilities(cls, device, by=None):
        """
        Get the capabilities of a specific camera device.

        Parameters
        ----------
        device : str or int
            The name or index of the camera device.
        by : str, optional
            If specified, filter the capabilities by a specific attribute (e.g.,
            'frameSize', 'frameRate', 'pixelFormat', 'codecFormat'). If `None`,
            return all capabilities.

        Returns
        -------
        list
            List of dictionaries containing the capabilities of the specified
            camera device. Each dictionary contains the following keys:
                - 'frameSize': Tuple (width, height) of the frame size.
                - 'frameRate': Frame rate in frames per second.
                - 'pixelFormat': Pixel format of the frame.
                - 'codecFormat': Codec format used for the frame.
            If `by` is specified, the list will only include capabilities that 
            match the specified attribute.

        """
        # find the specified device
        deviceModes = []
        for dev in cls.getCameras().values():
            for mode in dev:
                if mode.name != device:
                    continue

                if by is None:
                    deviceModes.append({
                        'frameSize': mode.frameSize,
                        'frameRate': mode.frameRate,
                        'pixelFormat': mode.pixelFormat,
                        'codecFormat': mode.codecFormat
                    })
                else:
                    if hasattr(mode, by):
                        modeStr = str(getattr(mode, by))
                        if modeStr not in deviceModes:
                            deviceModes.append(modeStr)
                    else:
                        raise ValueError(
                            "Invalid filter attribute '{}'. Must be one of: "
                            "'frameSize', 'frameRate', 'pixelFormat', "
                            "'codecFormat'.".format(by))

        return deviceModes

    # Cameras report frame rates a hair off the nominal rate, such as
    # 30.00003000003 for 30 fps on macOS, so rates closer than this are taken
    # to be the same. It's the tolerance FFmpeg allows when opening a camera
    # with AVFoundation, and small enough to keep 29.97 and 30 fps apart.
    frameRateTolerance = 0.01

    @classmethod
    def frameRatesMatch(cls, frameRate, otherFrameRate):
        """Check whether two frame rates refer to the same camera mode.

        Parameters
        ----------
        frameRate, otherFrameRate : float
            Frame rates in frames per second.

        Returns
        -------
        bool
            `True` if the rates differ by no more than `frameRateTolerance`.

        """
        return abs(float(frameRate) - float(otherFrameRate)) <= \
            cls.frameRateTolerance

    @classmethod
    def findCaptureMode(cls, capabilities, frameSize, frameRate):
        """Find the mode a camera reports for a frame size and rate.

        Frame rates are matched to within `frameRateTolerance`, as cameras
        report rates slightly off the nominal one. If more than one mode
        matches, the one with the closest rate is used, and of those the one
        the camera lists first.

        Parameters
        ----------
        capabilities : list[dict]
            Modes the camera reports, as `getDeviceCapabilities()` gives them.
        frameSize : ArrayLike
            Frame size `(w, h)` in pixels.
        frameRate : float
            Frame rate in frames per second.

        Returns
        -------
        dict or None
            The matching mode, or `None` if the camera reports none.

        """
        found = None
        foundDiff = None
        for mode in capabilities:
            if list(mode['frameSize']) != list(frameSize):
                continue
            if not cls.frameRatesMatch(mode['frameRate'], frameRate):
                continue
            diff = abs(float(mode['frameRate']) - float(frameRate))
            if found is None or diff < foundDiff:
                found, foundDiff = mode, diff

        return found

    @classmethod
    def getSupportedFrameRates(cls, index, resolution=None):
        """
        List supported frame rate options for a given device at a given resolution.

        Parameters
        ----------
        index : str
            Index (name) of the camera
        resolution : tuple[int]
            Resolution at which to get frame rates. Leave as None to list all frame rate options.

        Returns
        -------
        list[int]
            List of supported frame rates; the first item will always be None (as this is an option 
            which tells the device to use the default)
        """
        frameRates = set()
        # Iterate through the modes this camera reports. `getAvailableDevices`
        # gives one profile per camera rather than per format, so the per-format
        # detail has to come from the capability list.
        for mode in cls.getDeviceCapabilities(index):
            # skip non-matching resolutions
            if resolution is not None and tuple(mode['frameSize']) != tuple(resolution):
                continue
            # append if we got this far
            frameRates.add(mode['frameRate'])
        # sort
        frameRates = sorted(frameRates)

        return [None] + frameRates

    @classmethod
    def getSupportedResolutions(cls, index, frameRate=None):
        """
        List supported resolution options for a given device at a given frame rate.

        Parameters
        ----------
        index : str
            Index (name) of the camera
        frameRate : tuple[int]
            Frame rate at which to get resolutions. Leave as None to list all frame rate options.

        Returns
        -------
        list[int]
            List of supported resolutions; the first item will always be None (as this is an option 
            which tells the device to use the default)
        """
        resolutions = set()
        # Iterate through the modes this camera reports. `getAvailableDevices`
        # gives one profile per camera rather than per format, so the per-format
        # detail has to come from the capability list.
        for mode in cls.getDeviceCapabilities(index):
            # skip non-matching frame rates
            if frameRate is not None and \
                    not cls.frameRatesMatch(mode['frameRate'], frameRate):
                continue
            # append if we got this far
            resolutions.add(tuple(mode['frameSize']))
        # sort
        resolutions = sorted(resolutions, key=lambda x: x[0] * x[1])

        return [None] + resolutions


# ~~~ Library specific camera device classes ~~~

class FFPyPlayerCameraDevice(BaseCameraDevice, isBackend=True):
    """Class providing an interface with a camera attached to the system 
    using FFmpeg (ffpyplayer).
    
    This interface handles the opening, closing, and reading of camera streams.
    Client objects can register themselves to receive new frames from the camera
    stream. The camera stream is polled at regular intervals to read new frames
    and notify registered clients.

    Parameters
    ----------
    device : Any
        Camera device to open a stream with. The type of this value is dependent
        on the platform and the camera library being used. This can be an integer
        index, a string representing the camera device name.
    frameSize : ArrayLike or None
        Resolution of the frame `(w, h)` in pixels. If `None`, the default frame 
        size is used which is `(640, 480)`. The default value is `None`.
    frameRate : float or None
        Frame rate in frames per second. If `None`, the default frame rate is
        used which is `30.0`. The default value is `None`.
    decoderOpts : dict or None
        Dictionary of options to pass to the FFmpeg decoder. If `None`, default
        options are used. The default value is `None`.
    bufferSecs : float
        Number of seconds of video to buffer in memory. This is used to set the
        real-time buffer size for the camera stream. The default value is `5.0`
        for 5 seconds of video.
    pollingInterval : float or None
        Interval in seconds to poll the camera stream for new frames. If `None`,
        the default polling interval is used which is equal to the frame rate. 
        The default value is `None`.

    """
    backend = 'ffpyplayer'
    _captureLib = CAMERA_LIB_FFPYPLAYER
    _deviceClassPath = "psychopy.hardware.camera.CameraDevice"

    def __init__(self, 
                 device, 
                 frameSize=None, 
                 frameRate=None,
                 pixelFormat=None,
                 codecFormat=None,
                 decoderOpts=None, 
                 bufferSecs=5.0, 
                 pollingInterval=None, 
                 **kwargs):
        # `__new__()` hands back the device already streaming from this camera
        # when there is one. It is set up already, and re-running any of this
        # would pull the stream out from under the clients bound to it.
        if self._isReusedInstance(frameSize=frameSize, frameRate=frameRate):
            return

        super().__init__()

        # whatever we were given, resolved to a camera attached to the system
        self.info = self._getDeviceProfile(device)
        self._frameSize = frameSize if frameSize is not None else [640, 480]
        self._frameRate = frameRate if frameRate is not None else 30.0
        self._device = self.info['deviceName']
        self._decoderOpts = decoderOpts if decoderOpts is not None else {}
        self._pollingInterval = pollingInterval if pollingInterval is not None else self.frameInterval
        self._pollingTimerThread = None
        self._pollingLock = threading.Lock()
        self._bufferSecs = bufferSecs
        self._frameCount = 0

        # gat all the capabilities of the camera device, including supported 
        # frame sizes, frame rates, pixel formats, and codec formats
        allCaps = FFPyPlayerCameraDevice.getDeviceCapabilities(self._device)

        # get the formats of the mode the camera reports for the requested frame
        # size and rate, or of its first mode if it reports no such mode
        cap = self.findCaptureMode(allCaps, self._frameSize, self._frameRate)
        if cap is None:
            cap = allCaps[0]
        self._pixelFormat = cap['pixelFormat']
        self._codecFormat = cap['codecFormat']

        if platform.system() == 'Darwin':
            self._captureAPI = CAMERA_API_AVFOUNDATION
            self._pixelFormat = pixelFormat if pixelFormat is not None else 'yuvs'
            self._codecFormat = codecFormat if codecFormat is not None else 'h264'
        elif platform.system() == 'Windows':
            self._captureAPI = CAMERA_API_DIRECTSHOW
            # Use the format asked for, otherwise the one the mode is in. A
            # DirectShow mode is in either a pixel format (raw video) or a codec
            # (e.g. 'mjpeg'), so they're kept together as a pair. Only the pixel
            # format can be asked for when opening the camera, see `open()`.
            if pixelFormat is not None or codecFormat is not None:
                self._pixelFormat = pixelFormat
                self._codecFormat = codecFormat
            elif _isNullFormat(self._pixelFormat) and \
                    _isNullFormat(self._codecFormat):
                # the camera didn't say, so ask for the usual raw format
                self._pixelFormat = 'yuyv422'
        elif platform.system() == 'Linux':
            self._captureAPI = CAMERA_API_VIDEO4LINUX2
            self._pixelFormat = pixelFormat if pixelFormat is not None else 'yuyv422'
        else:
            raise OSError(
                "Unsupported platform '{}', cannot select capture API.".format(
                    platform.system()))

        self._capture = None  # will hold the ffpyplayer MediaPlayer object

        self.open()  # open the camera stream

    @property
    def captureAPI(self):
        """Camera API in use (`str`), one of `'AVFoundation'`, `'DirectShow'`
        or `'Video4Linux2'`.
        """
        return self._captureAPI

    @property
    def pollingInterval(self):
        """Interval in seconds between polls of the camera stream (`float`).
        """
        return self._pollingInterval

    @property
    def name(self):
        """Camera name (`str`). This is the camera name retrieved by the OS.
        """
        return self._device

    @property
    def frameSize(self):
        """Get the frame size of the camera stream.

        Returns
        -------
        tuple
            Frame size as (width, height). Returns `None` if the camera stream
            is not open or if metadata needs to be obtained from the stream.

        """
        if self._capture is None:
            return None

        return self._frameSize
    
    @property
    def frameRate(self):
        """Get the frame rate of the camera stream.

        Returns
        -------
        float
            Frame rate in frames per second. Returns `None` if the camera stream
            is not open or if metadata needs to be obtained from the stream.

        """
        if self.info is None:
            return None

        return self._frameRate

    @property
    def frameInterval(self):
        """Get the frame interval of the camera stream.

        Returns
        -------
        float
            Frame interval in seconds. Returns `-1.0` if the camera stream is 
            not open or if metadata needs to be obtained from the stream.

        """
        if self.info is None:
            return -1.0

        return 1.0 / self._frameRate if self._frameRate > 0 else -1.0

    @property
    def pixelFormat(self):
        """Pixel format the camera is streaming in (`str`).

        While the stream is open, this is the format FFmpeg reports the stream
        is in, e.g. `'yuyv422'`. Otherwise it's the format which will be asked
        for when the stream opens, or `''` if none will be.

        """
        # the format FFmpeg is reading the stream in, once it's open
        if self.isOpen:
            metadata = getattr(self, '_metadata', None) or {}
            streamFormat = metadata.get('src_pix_fmt', None)
            if isinstance(streamFormat, bytes):
                streamFormat = streamFormat.decode('utf-8', errors='replace')
            if not _isNullFormat(streamFormat):
                return str(streamFormat)

        # otherwise the format we'll ask for
        if _isNullFormat(self._pixelFormat):
            return ''

        return str(self._pixelFormat)

    @property
    def codecFormat(self):
        """Codec the camera is streaming with (`str`), e.g. `'rawvideo'`.

        FFPyPlayer doesn't report the codec of the stream, so this comes from
        how the stream is opened, where that settles it. FFmpeg reads
        AVFoundation cameras as raw video, and DirectShow cameras as raw video
        when they're asked for a pixel format. Otherwise, for a compressed mode
        over DirectShow or any camera over Video4Linux2, the camera or its
        driver picks the format, and this is `''`.

        """
        captureAPI = getattr(self, '_captureAPI', None)
        if captureAPI == CAMERA_API_AVFOUNDATION:
            return 'rawvideo'
        if captureAPI == CAMERA_API_DIRECTSHOW and \
                not _isNullFormat(self._pixelFormat):
            return 'rawvideo'

        return ''

    def _getFrames(self):
        """Get the most recent frames from the camera stream.

        This is called by the `poll()` method to read frames from the camera
        stream. It reads all available frames until there are no more and 
        dispatches them to bound clients via the `_onNewFrames()` method.
        
        Returns
        -------
        list
            List of tuples containing the frames and their timestamps. Each tuple
            contains (frame, frame index, timestamp).

        """
        if self._capture is None:
            raise PlayerNotAvailableError(
                "Camera stream is not open. Call `open()` first.")
        
        # read all buffered frames from the camera stream until we get nothing
        recentFrames = []
        with self._pollingLock:
            tReceived = time.monotonic()
            while 1:
                frame, status = self._capture.get_frame()

                if status == CAMERA_STATUS_EOF or status == CAMERA_STATUS_PAUSED: 
                    break

                if frame is None:  # ditto 
                    break

                img, curPts = frame
                # if curPts < 0.0:
                #     del img  # free the memory used by the frame
                #     # if the frame is before the recording start time, skip it
                #     continue

                recentFrames.append((
                    img, 
                    self._frameCount,  # frame index
                    curPts,
                    self._absTimeForPTS(curPts, tReceived)))

                self._frameCount += 1  # increment the frame count

        self._onNewFrames(recentFrames)  # dispatch to clients any new frames
            
        return recentFrames
    
    @property
    def paused(self):
        """Check if the camera stream is paused.

        Returns
        -------
        bool
            `True` if the camera stream is paused, `False` otherwise.

        """
        if self._capture is None:
            raise PlayerNotAvailableError(
                "Camera stream is not open. Call `open()` first.")

        return self._capture.get_pause()
    
    @paused.setter
    def paused(self, value):
        """Pause or resume the camera stream.

        Parameters
        ----------
        value : bool
            If `True`, pause the camera stream. If `False`, resume the camera 
            stream.

        """
        self.setPause(value)

    def setPause(self, pause):
        """Pause or resume the camera stream.

        This method allows pausing or resuming the camera stream. When paused, 
        the camera stream will not provide new frames until resumed. This can 
        lower latency and reduce CPU usage when the camera is not needed.

        Parameters
        ----------
        pause : bool
            If `True`, pause the camera stream. If `False`, resume the camera 
            stream.

        """
        if self._capture is None:
            raise PlayerNotAvailableError(
                "Camera stream is not open. Call `open()` first.")

        self._capture.set_pause(pause)

    @property
    def isOpen(self):
        """Check if the camera stream is open.

        Returns
        -------
        bool
            `True` if the camera stream is open, `False` otherwise.

        """
        return self._capture is not None

    def _obtainInitialStreamMetadata(self, timeout=5.0):
        """Obtain initial metadata from the camera stream.

        This is called within the `open()` method after the camera stream is 
        opened. It waits for the metadata to become available, returning the 
        metadata once it is ready. If the metadata is not available within the
        specified timeout, a `CameraNotReadyError` is raised. This error usually
        occurs when the camera is already in use by another application or if 
        the camera is not ready for any other reason.

        This function sets the `self._metadata` attribute with the obtained 
        metadata for later use which is accessible via the `metadata` property.

        Parameters
        ----------
        timeout : float
            Maximum time in seconds to wait for metadata to become available. 
            If the metadata is not available within this time, a 
            `CameraNotReadyError` is raised.

        """
        if self._capture is None:
            raise CameraNotReadyError(
                "Camera stream is not open. Call `open()` first.")

        # get metadata from the capture stream
        tStart = time.time()  # start time for the stream
        metadataTimeout = timeout  # timeout for metadata retrieval
        while time.time() - tStart < metadataTimeout:  # wait for metadata
            streamMetadata = self._capture.get_metadata()
            if streamMetadata['src_vid_size'] != (0, 0):
                break
            time.sleep(0.001)  # wait for metadata to be available
        else:
            msg = (
                "Failed to obtain stream metadata (possibly caused by a device " 
                "already in use by other application)."
            )
            logging.error(msg)
            raise CameraNotReadyError(msg)

        self._metadata = streamMetadata  # store the metadata for later use

    def open(self):
        """Open the camera stream using FFmpeg (ffpyplayer).
        
        This method should be called to open the camera stream using FFmpeg.
        It should initialize the camera and prepare it for reading frames.

        """
        if self.isOpen:
            logging.debug(
                "Camera stream for device '{}' is already open.".format(
                    self._device))
            return
        
        # get settings from the profile
        self._bufferSecs = self._bufferSecs  # default buffer size in seconds

        # Refuse to open a camera a second time rather than fight the device
        # already streaming from it for the hardware. Asking for a camera which
        # is already open gives back that device (see `__new__()`), so this only
        # catches objects built before the stream was opened.
        openDevice = self._deviceInstances.get(
            self._instanceKeyFor(self.info), None)
        if openDevice is not None and openDevice is not self and \
                openDevice.isOpen:
            raise CameraNotReadyError(
                "Camera '{}' has already been opened by another "
                "`FFPyPlayerCameraDevice`. Bind extra clients to that device "
                "with `bind()` instead of opening the camera again.".format(
                    self._device))

        # configure the camera stream reader
        ff_opts = {}  # ffmpeg options
        lib_opts = {}  # ffpyplayer options
        _camera = CAMERA_NULL_VALUE
        _frameRate = CAMERA_NULL_VALUE

        # setup commands for FFMPEG
        if self._captureAPI == CAMERA_API_DIRECTSHOW:  # windows
            ff_opts['f'] = 'dshow'
            _camera = 'video={}'.format(self.info['name'])
            _frameRate = self._frameRate
            # Only the pixel format can be asked of DirectShow through
            # FFPyPlayer: its `vcodec` option forces the decoder rather than
            # choosing the camera's format, so would fail to decode a stream
            # DirectShow gave in any other format. A raw mode is asked for by
            # its pixel format, and for a compressed one (e.g. MJPEG) DirectShow
            # picks the format at the size and rate, with FFmpeg picking the
            # decoder to go with it.
            if not _isNullFormat(self._pixelFormat):
                ff_opts['pixel_format'] = self._pixelFormat
        elif self._captureAPI == CAMERA_API_AVFOUNDATION:  # darwin
            ff_opts['f'] = 'avfoundation'
            ff_opts['i'] = _camera = self._device

            # handle pixel formats using FourCC
            global pixelFormatTbl
            ffmpegPixFmt = pixelFormatTbl.get(self._pixelFormat, None)

            if ffmpegPixFmt is None:
                raise FormatNotFoundError(
                    "Cannot find suitable FFMPEG pixel format for '{}'. Try a "
                    "different format or camera.".format(
                        self._pixelFormat))

            self._pixelFormat = ffmpegPixFmt
            _frameRate = self._frameRate

            # need these since hardware acceleration is not possible on Mac yet
            lib_opts['fflags'] = 'nobuffer'
            lib_opts['flags'] = 'low_delay'
            lib_opts['pixel_format'] = self._pixelFormat
            lib_opts['use_wallclock_as_timestamps'] = '1'
            # ff_opts['framedrop'] = True
            # ff_opts['fast'] = True
        elif self._captureAPI == CAMERA_API_VIDEO4LINUX2:
            ff_opts['f'] = 'v4l2'
            # ff_opts['thread_queue_size'] = 1024
            # ff_opts['preset'] = 'ultrafast'
            _camera = self._device
            _frameRate = self._frameRate
        else:
            raise RuntimeError("Unsupported camera API specified.")

        # set library options
        camWidth, camHeight = self._frameSize
        logging.info(
            "Using camera mode {}x{} at {} fps".format(
                camWidth, camHeight, _frameRate))
        
        # configure the real-time buffer size, we compute using RGB8 since this 
        # is uncompressed and represents the largest size we can expect
        self._frameSizeBytes = int(camWidth * camHeight * 3)
        framesToBufferCount = int(self._bufferSecs * float(_frameRate))
        rtBufferSize = int(self._frameSizeBytes * framesToBufferCount)
        logging.debug(
            "Setting real-time buffer size to {} bytes "
            "for {} seconds of video ({} frames @ {} fps)".format(
                rtBufferSize, 
                self._bufferSecs,
                framesToBufferCount,
                _frameRate)
        )

        # common settings across libraries
        ff_opts['low_delay'] = True  # low delay for real-time playback
        # ff_opts['framedrop'] = True
        # ff_opts['use_wallclock_as_timestamps'] = True
        ff_opts['fast'] = True
        # ff_opts['sync'] = 'ext'
        ff_opts['rtbufsize'] = str(rtBufferSize)  # set the buffer size
        ff_opts['an'] = True
        # ff_opts['infbuf'] = True  # enable infinite buffering

        # for ffpyplayer, we need to set the video size and framerate
        lib_opts['video_size'] = '{width}x{height}'.format(
            width=camWidth, height=camHeight)
        lib_opts['framerate'] = str(_frameRate)
        ff_opts['loglevel'] = 'error'
        ff_opts['nostdin'] = True

        # open the media player
        from ffpyplayer.player import MediaPlayer
        self._capture = MediaPlayer(
            _camera, 
            ff_opts=ff_opts, 
            lib_opts=lib_opts)

        # compute the frame interval, needed for generating timestamps
        self._frameInterval = 1.0 / self._frameRate 

        # obtain stream metadata, frames are valid after this succeeds
        self._obtainInitialStreamMetadata()

        # this device now owns the camera, so hand it to anyone else who asks
        # for the same one instead of opening the camera again
        self._registerOpenDevice()

        if self._pollingTimerThread is None:
            self._setupAutoPolling()  # set up automatic polling of the camera stream

    def close(self):
        """Close the camera stream.
        
        This method should be called to close the camera stream and release any
        resources associated with it.

        Camera clients should unregister themselves before calling this method from 
        their own `close()` method.

        """
        if self._cameraClients:
            logging.debug(
                "Closed called for camera stream for device '{}' that has {} registered "
                "clients remaining. Keeping stream active.".format(
                    self._device, self.clientCount))
            return
            
        if self._capture is not None:
            # self._capture.set_pause(True)  # pause the stream
            self._capture.close_player()
            self._capture = None
        else:
            logging.debug(
                "Camera stream for device '{}' is already closed.".format(
                    self._device))

        self._stopAutoPolling()
        self._unregisterOpenDevice()

        self._ptsAnchor = None
        self._frameCount = 0  # reset the frame count

    def isSameDevice(self, other):
        """
        Check if this camera device is the same as another camera device.

        Parameters
        ----------
        other : FFPyPlayerCameraDevice
            Another camera device to compare with.

        Returns
        -------
        bool
            True if both devices are the same, False otherwise.
        """
        if isinstance(other, FFPyPlayerCameraDevice):
            return self.info['device'] == other.info['device']
        elif isinstance(other, dict) and 'device' in other:
            return self.info['device'] == other['device']

    @staticmethod
    def getAvailableDevices(best=False):
        """
        Get all available devices of this type.

        Parameters
        ----------
        best : bool
            If True, return only the best available frame rate/resolution for 
            each device, rather than returning all. Best available spec is 
            chosen as the highest resolution with a frame rate above 30fps (or 
            just highest resolution, if none are over 30fps).

        Returns
        -------
        list[dict]
            List of dictionaries containing the parameters needed to initialise 
            each device.

        """
        profiles = []
        foundCameras = []  # keep track of cameras we've already seen to avoid duplicates
        # iterate through cameras
        for cams in FFPyPlayerCameraDevice.getCameras().values():
            # Skip devices with no available formats
            if not cams:
                continue

            if cams[0].name in foundCameras:
                continue  # skip duplicate camera names
            foundCameras.append(cams[0].name)
            profiles.append({
                'deviceName': cams[0].name,
                'deviceClass': "psychopy.hardware.camera.CameraDevice",
                # the camera to open, named as `__init__` takes it; profiles are
                # splatted straight into the constructor by
                # `DeviceManager.addDevice()`, so this has to be here
                'device': cams[0].name,
                # 'device': cam.index,
                # 'captureLib': cam.cameraLib, 
                # 'frameSize': cam.frameSize, 
                # 'frameRate': cam.frameRate, 
                # 'pixelFormat': cam.pixelFormat, 
                # 'codecFormat': cam.codecFormat, 
                # 'captureAPI': cam.cameraAPI
            })

            # # if requested, filter for best spec for each device
            # if best:
            #     allCams = cams.copy()
            #     lastBest = {
            #         'pixels': 0,
            #         'frameRate': 0
            #     }
            #     bestResolution = None
            #     minFrameRate = max(28, min([cam.frameRate for cam in allCams]))
            #     for cam in allCams:
            #         # summarise spec of this cam
            #         current = {
            #             'pixels': cam.frameSize[0] * cam.frameSize[1],
            #             'frameRate': cam.frameRate
            #         }
            #         # store best frame rate as a fallback
            #         if bestResolution is None or current['pixels'] > lastBest['pixels']:
            #             bestResolution = cam
            #         # if it's better than the last, set it as the only cam
            #         if current['pixels'] > lastBest['pixels'] and current['frameRate'] >= minFrameRate:
            #             cams = [cam]
            #     # if no cameras meet frame rate requirement, use one with best resolution
            #     cams = [bestResolution]
            # iterate through all (possibly filtered) cameras
            # for cam in cams:
            #     # construct a dict profile from the CameraInfo object
            #     profiles.append({
            #         'deviceName': cam.name,
            #         'deviceClass': "psychopy.hardware.camera.CameraDevice",
            #         # 'device': cam.index,
            #         # 'captureLib': cam.cameraLib, 
            #         # 'frameSize': cam.frameSize, 
            #         # 'frameRate': cam.frameRate, 
            #         # 'pixelFormat': cam.pixelFormat, 
            #         # 'codecFormat': cam.codecFormat, 
            #         # 'captureAPI': cam.cameraAPI
            #     })

        return profiles

    @staticmethod
    def getCameras(cameraLib=None):
        """Get a list of devices this interface can open.

        Parameters  
        ----------
        cameraLib : str or None
            If specified, only return cameras that can be opened with the given
            library. If `None`, return all cameras that can be opened by this
            interface. **Deprecated**: this parameter is ignored since this 
            interface only supports 'ffpyplayer'.

        Returns
        -------
        dict 
            List of objects which represent cameras that can be opened by this
            interface. Pass any of these values to `device` to open a stream.

        """
        global _cameraGetterFuncTbl
        systemName = platform.system()

        # lookup the function for the given platform
        getCamerasFunc = _cameraGetterFuncTbl.get(systemName, None)
        if getCamerasFunc is None:  # if unsupported
            raise OSError(
                "Cannot get cameras, unsupported platform '{}'.".format(
                    systemName))

        return getCamerasFunc()


class PyAVCameraDevice(BaseCameraDevice, isBackend=True):
    """Class providing an interface with a camera attached to the system using
    FFmpeg by way of PyAV (the `av` package).

    This is an alternative to :class:`~psychopy.hardware.camera.FFPyPlayerCameraDevice`
    which uses the same underlying FFmpeg libraries, but binds to them directly
    rather than going through `ffpyplayer`'s media player. It is the backend to
    prefer on Python versions for which `ffpyplayer` has no wheels available.

    Like the `ffpyplayer` backend, frames are pulled from the camera by a
    background thread so that capture can run at the camera's own rate
    independently of the main thread. Client objects register themselves with
    `bind()` to be handed new frames whenever the stream is polled.

    Frames are converted to RGB before leaving the capture thread and are handed
    out as `_RGBFrameAdapter` objects, which present the same interface as
    `ffpyplayer`'s images. This keeps downstream code identical for both
    backends, and is also required for safety: PyAV frames are views onto memory
    owned by the decoder, and touching one after the stream has been closed
    crashes the interpreter.

    Parameters
    ----------
    device : Any
        Camera device to open a stream with. This can be an integer index into
        the list returned by `getAvailableDevices()`, the name of the device
        (e.g. `'/dev/video0'` on Linux), or a device profile `dict`.
    frameSize : ArrayLike or None
        Resolution of the frame `(w, h)` in pixels. If `None`, the default frame
        size is used which is `(640, 480)`. The default value is `None`.
    frameRate : float or None
        Frame rate in frames per second. If `None`, the default frame rate is
        used which is `30.0`. The default value is `None`.
    pixelFormat : str or None
        Pixel format to request from the camera (e.g. `'yuyv422'`). If `None`,
        a format is chosen from the capabilities the camera reports for the
        requested frame size and rate.
    codecFormat : str or None
        Codec format to request from the camera (e.g. `'mjpeg'`), used instead
        of `pixelFormat` for compressed stream formats. If `None`, a format is
        chosen from the camera's reported capabilities.
    decoderOpts : dict or None
        Additional options to pass through to FFmpeg when opening the stream.
        These are merged over the options computed from the other parameters,
        so they can be used to override any of them. If `None`, no additional
        options are passed. The default value is `None`.
    bufferSecs : float
        Number of seconds of video to buffer in memory between polls. Frames
        captured while the buffer is full are dropped, oldest first. The default
        value is `5.0` for 5 seconds of video.
    pollingInterval : float or None
        Interval in seconds to poll the camera stream for new frames. If `None`,
        the default polling interval is used which is equal to the frame
        interval. The default value is `None`.
    readTimeout : float or None
        Maximum time in seconds to wait for data from the camera before
        checking whether the stream has been asked to close. This bounds how
        long `close()` can block for; it does not need to be short. If `None`,
        a value is derived from the frame rate. The default value is `None`.

    Examples
    --------
    Open a camera stream with PyAV and read frames from it::

        cam = PyAVCameraDevice('/dev/video0', frameSize=(640, 480),
                               frameRate=30)
        while True:
            for colorData, frameIndex, pts in cam._getFrames():
                ...  # do something with the frame
        cam.close()

    """
    backend = 'pyav'
    _captureLib = CAMERA_LIB_PYAV
    _deviceClassPath = "psychopy.hardware.camera.PyAVCameraDevice"

    # libavdevice input format to use for each capture API
    _containerFormats = {
        CAMERA_API_DIRECTSHOW: 'dshow',
        CAMERA_API_AVFOUNDATION: 'avfoundation',
        CAMERA_API_VIDEO4LINUX2: 'video4linux2'
    }

    # Seconds to wait before reading again when the camera has no frame ready.
    # Some inputs, such as AVFoundation on macOS, report that straight away
    # with `EAGAIN` rather than blocking until a frame arrives, so without a
    # pause the reader would spin between frames.
    _noFrameRetryDelay = 0.002

    def __init__(self,
                 device,
                 frameSize=None,
                 frameRate=None,
                 pixelFormat=None,
                 codecFormat=None,
                 decoderOpts=None,
                 bufferSecs=5.0,
                 pollingInterval=None,
                 readTimeout=None,
                 **kwargs):
        # `__new__()` hands back the device already streaming from this camera
        # when there is one. It is set up already, and re-running any of this
        # would pull the stream out from under the clients bound to it.
        if self._isReusedInstance(frameSize=frameSize, frameRate=frameRate):
            return

        super().__init__()

        # whatever we were given, resolved to a camera attached to the system
        self.info = self._getDeviceProfile(device)
        self._device = self.info['deviceName']
        self._frameSize = list(frameSize) if frameSize is not None else [640, 480]
        self._frameRate = float(frameRate) if frameRate is not None else 30.0
        self._frameInterval = 1.0 / self._frameRate if self._frameRate > 0 else -1.0
        self._decoderOpts = dict(decoderOpts) if decoderOpts is not None else {}
        self._bufferSecs = float(bufferSecs)
        self._pollingInterval = \
            pollingInterval if pollingInterval is not None else self.frameInterval
        self._pollingTimerThread = None
        self._pollingLock = threading.Lock()
        self._frameCount = 0
        self._framesDropped = 0
        self._frameSizeBytes = -1

        # How long to block waiting on the camera before looping back to check
        # whether the stream has been closed. Generous by default since a
        # camera which has gone quiet for this long has stalled anyway.
        if readTimeout is None:
            readTimeout = max(1.0, 10.0 * max(self._frameInterval, 0.0))
        self._readTimeout = float(readTimeout)
        self._openTimeout = 10.0

        # pick a capture format from what the camera says it supports, falling
        # back to the first mode it offers if the requested one is not listed
        self._pixelFormat = pixelFormat
        self._codecFormat = codecFormat
        # whether the format was asked for by the caller rather than picked from
        # the camera's reported capabilities, which decides whether a format we
        # cannot translate is an error or just something to let FFmpeg settle
        self._formatIsExplicit = not (pixelFormat is None and codecFormat is None)
        if not self._formatIsExplicit:
            self._selectCaptureFormat()

        systemName = platform.system()
        if systemName == 'Darwin':
            self._captureAPI = CAMERA_API_AVFOUNDATION
        elif systemName == 'Windows':
            self._captureAPI = CAMERA_API_DIRECTSHOW
        elif systemName == 'Linux':
            self._captureAPI = CAMERA_API_VIDEO4LINUX2
        else:
            raise OSError(
                "Unsupported platform '{}', cannot select capture API.".format(
                    systemName))

        # PyAV state, all created in `open()`
        self._container = None  # av.container.InputContainer
        self._videoStream = None  # av video stream being captured
        self._frameIterator = None  # generator yielding decoded frames
        self._timeBase = None  # stream time base, for turning PTS into seconds
        # cached colour converter, reused across frames since building the
        # `swscale` context per frame costs an order of magnitude more than the
        # conversion itself
        self._reformatter = None

        # capture thread state
        self._readerThread = None
        self._stopReaderEvent = threading.Event()
        self._pausedEvent = threading.Event()
        self._streamStartTime = -1.0

        # Frames waiting to be picked up by `_getFrames()`. Bounded so that a
        # client which stops polling cannot grow this without limit; the oldest
        # frames are dropped once it is full.
        self._frameQueue = collections.deque(maxlen=1)
        self._frameLock = threading.Lock()

        self.open()  # open the camera stream

    def _selectCaptureFormat(self):
        """Choose a pixel/codec format from the camera's reported capabilities.

        Sets `_pixelFormat` and `_codecFormat` to the formats belonging to the
        mode which matches the requested frame size and rate, or to those of the
        first mode the camera reports if there is no match (see
        `findCaptureMode()`). Both are left as `None` if the camera reports no
        capabilities at all, in which case FFmpeg is left to pick a format
        itself.

        """
        try:
            allCaps = self.getDeviceCapabilities(self._device)
        except Exception as err:
            logging.warning(
                "Could not query capabilities for camera '{}' ({}), letting "
                "FFmpeg select a capture format.".format(self._device, err))
            return

        # Drop placeholder descriptors which carry no format details, such as
        # those returned when cameras are enumerated by name only (e.g. by PyAV
        # on Windows when `ffpyplayer` is not installed).
        allCaps = [cap for cap in allCaps if cap.get('frameSize')]

        if not allCaps:
            logging.debug(
                "Camera '{}' reports no capture formats, letting FFmpeg select "
                "one.".format(self._device))
            return

        cap = self.findCaptureMode(allCaps, self._frameSize, self._frameRate)
        if cap is None:
            cap = allCaps[0]
            logging.warning(
                "Camera '{}' does not report a {}x{}@{}fps mode, using "
                "'{}' instead.".format(
                    self._device,
                    self._frameSize[0], self._frameSize[1], self._frameRate,
                    cap.get('codecFormat') or cap.get('pixelFormat')))

        self._pixelFormat = cap['pixelFormat']
        self._codecFormat = cap['codecFormat']

    # --------------------------------------------------------------------------
    # Stream properties
    #

    @property
    def index(self):
        """Camera index (`int`). This is the enumerated index of this camera.
        """
        return self.info.get('index', -1)

    @property
    def name(self):
        """Camera name (`str`). This is the camera name retrieved by the OS.
        """
        return self._device

    @property
    def captureAPI(self):
        """Camera API in use (`str`), one of `'AVFoundation'`, `'DirectShow'`
        or `'Video4Linux2'`.
        """
        return self._captureAPI

    @property
    def pollingInterval(self):
        """Interval in seconds between polls of the camera stream (`float`).
        """
        return self._pollingInterval

    @property
    def frameSize(self):
        """Get the frame size of the camera stream.

        Returns
        -------
        tuple
            Frame size as (width, height). Returns `None` if the camera stream
            is not open.

        """
        if self._container is None:
            return None

        return tuple(self._frameSize)

    @property
    def frameRate(self):
        """Get the frame rate of the camera stream.

        Returns
        -------
        float
            Frame rate in frames per second. Returns `None` if the camera stream
            is not open.

        """
        if self.info is None:
            return None

        return self._frameRate

    @property
    def frameInterval(self):
        """Get the frame interval of the camera stream.

        Returns
        -------
        float
            Frame interval in seconds. Returns `-1.0` if the frame rate is not
            known.

        """
        if self.info is None:
            return -1.0

        return 1.0 / self._frameRate if self._frameRate > 0 else -1.0

    @property
    def frameCount(self):
        """Number of frames captured since the stream was opened (`int`).
        """
        return self._frameCount

    @property
    def framesDropped(self):
        """Number of frames dropped because the buffer was full (`int`).

        Frames are dropped when `_poll()` is not called often enough to keep up
        with the camera. A non-zero value here means the stream is being polled
        less often than it is producing frames.

        """
        return self._framesDropped

    @property
    def pixelFormat(self):
        """Pixel format the camera is streaming in (`str`).
        """
        return self._pixelFormat if self._pixelFormat is not None else ''

    @property
    def codecFormat(self):
        """Codec the camera is streaming with (`str`).
        """
        return self._codecFormat if self._codecFormat is not None else ''

    @property
    def streamTime(self):
        """Time in seconds since the camera stream was opened (`float`).

        Returns `-1.0` if the stream is not open. This uses the same time base
        as the presentation timestamps handed out with frames.

        """
        if self._streamStartTime < 0:
            return -1.0

        return time.monotonic() - self._streamStartTime

    @property
    def isOpen(self):
        """Check if the camera stream is open.

        Returns
        -------
        bool
            `True` if the camera stream is open, `False` otherwise.

        """
        return self._container is not None

    @property
    def isReady(self):
        """`True` if the camera stream is open and producing frames (`bool`).
        """
        return self.isOpen and self._frameCount > 0

    @property
    def paused(self):
        """Check if the camera stream is paused.

        Returns
        -------
        bool
            `True` if the camera stream is paused, `False` otherwise.

        """
        if self._container is None:
            raise PlayerNotAvailableError(
                "Camera stream is not open. Call `open()` first.")

        return self._pausedEvent.is_set()

    @paused.setter
    def paused(self, value):
        self.setPause(value)

    def setPause(self, pause):
        """Pause or resume the camera stream.

        While paused the stream keeps being read from the camera, but the
        frames are discarded rather than buffered for clients. The camera's own
        buffers therefore cannot overflow while the stream is paused.

        Parameters
        ----------
        pause : bool
            If `True`, pause the camera stream. If `False`, resume the camera
            stream.

        """
        if self._container is None:
            raise PlayerNotAvailableError(
                "Camera stream is not open. Call `open()` first.")

        if pause:
            self._pausedEvent.set()
            with self._frameLock:
                self._frameQueue.clear()
        else:
            self._pausedEvent.clear()

    # --------------------------------------------------------------------------
    # Opening, reading and closing the stream
    #

    def _getOpenOptions(self):
        """Build the FFmpeg input URL and options for the requested settings.

        Returns
        -------
        tuple
            The container format name to open the device with (`str`), the URL
            identifying the device (`str`), and the options to pass to FFmpeg
            (`dict`).

        """
        camWidth, camHeight = self._frameSize
        containerFormat = self._containerFormats[self._captureAPI]

        # FFmpeg wants the frame rate as a number it can parse as a rational,
        # so drop the trailing '.0' integral rates would otherwise carry
        frameRate = self._frameRate
        if float(frameRate).is_integer():
            frameRate = int(frameRate)

        openOpts = {
            'video_size': '{width}x{height}'.format(
                width=camWidth, height=camHeight),
            'framerate': str(frameRate)}

        pixelFormat = self._pixelFormat
        codecFormat = self._codecFormat

        if self._captureAPI == CAMERA_API_DIRECTSHOW:
            deviceURL = 'video={}'.format(self.info.get('name', self._device))

            # Configure the real-time buffer, computed using RGB8 since that is
            # uncompressed and so the largest size we can expect a frame to be.
            self._frameSizeBytes = int(camWidth * camHeight * 3)
            framesToBufferCount = int(self._bufferSecs * self._frameRate)
            rtBufferSize = int(self._frameSizeBytes * framesToBufferCount)
            openOpts['rtbufsize'] = str(rtBufferSize)
            logging.debug(
                "Setting real-time buffer size to {} bytes for {} seconds of "
                "video ({} frames @ {} fps)".format(
                    rtBufferSize, self._bufferSecs, framesToBufferCount,
                    self._frameRate))

            if not _isNullFormat(codecFormat):
                openOpts['vcodec'] = codecFormat
            elif not _isNullFormat(pixelFormat):
                openOpts['pixel_format'] = pixelFormat
        elif self._captureAPI == CAMERA_API_AVFOUNDATION:
            deviceURL = str(self._device)

            # AVFoundation reports formats as FourCC codes, which need mapping
            # onto the names FFmpeg knows them by
            if not _isNullFormat(pixelFormat):
                global pixelFormatTbl
                ffmpegPixFmt = pixelFormatTbl.get(pixelFormat, None)
                if ffmpegPixFmt is not None:
                    openOpts['pixel_format'] = ffmpegPixFmt
                elif self._formatIsExplicit:
                    raise FormatNotFoundError(
                        "Cannot find suitable FFMPEG pixel format for '{}'. "
                        "Try a different format or camera.".format(pixelFormat))
                else:
                    # the format came from the camera's own capability list, so
                    # leave FFmpeg to negotiate one rather than refusing to open
                    logging.warning(
                        "No FFmpeg pixel format is known for the AVFoundation "
                        "format '{}', letting FFmpeg select one.".format(
                            pixelFormat))
        elif self._captureAPI == CAMERA_API_VIDEO4LINUX2:
            deviceURL = self._device

            # v4l2 selects the capture format with `input_format`, which takes
            # either a pixel format or a codec name (e.g. 'mjpeg'). The names
            # `v4l2-ctl` reports are FourCC codes, which have to be translated
            # to the ones FFmpeg uses.
            captureFormat = codecFormat if not _isNullFormat(codecFormat) \
                else pixelFormat
            if not _isNullFormat(captureFormat):
                global v4l2FormatTbl
                captureFormat = str(captureFormat).strip().lower()
                captureFormat = v4l2FormatTbl.get(captureFormat, captureFormat)
                openOpts['input_format'] = captureFormat
        else:
            raise RuntimeError("Unsupported camera API specified.")

        # let the caller override anything we computed above
        openOpts.update(self._decoderOpts)

        return containerFormat, deviceURL, openOpts

    def open(self):
        """Open the camera stream using PyAV.

        This opens the camera device, works out the format it is actually
        streaming in, and starts the background thread which reads frames from
        it.

        """
        if self.isOpen:
            logging.debug(
                "Camera stream for device '{}' is already open.".format(
                    self._device))
            return

        try:
            import av
        except ImportError:
            raise ImportError(
                "The `av` (PyAV) library is required to open camera streams "
                "with `cameraLib='pyav'`. Install it with `pip install av`.")

        # Refuse to open a camera a second time rather than fight the device
        # already streaming from it for the hardware. Asking for a camera which
        # is already open gives back that device (see `__new__()`), so this only
        # catches objects built before the stream was opened.
        openDevice = self._deviceInstances.get(
            self._instanceKeyFor(self.info), None)
        if openDevice is not None and openDevice is not self and \
                openDevice.isOpen:
            raise CameraNotReadyError(
                "Camera '{}' has already been opened by another "
                "`PyAVCameraDevice`. Bind extra clients to that device with "
                "`bind()` instead of opening the camera again.".format(
                    self._device))

        containerFormat, deviceURL, openOpts = self._getOpenOptions()

        logging.info(
            "Opening camera '{}' with PyAV using the '{}' input at {}x{} "
            "@{}fps".format(
                deviceURL, containerFormat, self._frameSize[0],
                self._frameSize[1], self._frameRate))
        logging.debug("PyAV camera options: {}".format(openOpts))

        try:
            self._container = av.open(
                deviceURL,
                format=containerFormat,
                options=openOpts,
                timeout=(self._openTimeout, self._readTimeout))
        except av.FFmpegError as err:
            self._container = None
            msg = (
                "Failed to open camera '{}' with PyAV: {} (possibly caused by "
                "a device already in use by another application, or by a "
                "format the camera does not support).".format(
                    self._device, err))
            logging.error(msg)
            raise CameraNotReadyError(msg)

        videoStream = next(
            (s for s in self._container.streams if s.type == 'video'), None)

        if videoStream is None:
            self._container.close()
            self._container = None
            raise CameraNotReadyError(
                "Camera '{}' does not provide a video stream.".format(
                    self._device))

        # use multi-threaded decoding where available, which matters for
        # cameras streaming compressed formats such as MJPEG
        try:
            videoStream.thread_type = 'AUTO'
        except Exception:
            pass  # not fatal if the codec doesn't support threaded decoding

        self._videoStream = videoStream
        self._timeBase = videoStream.time_base

        # Take the settings the camera actually gave us rather than the ones we
        # asked for, since FFmpeg silently substitutes the nearest it can do.
        codecContext = videoStream.codec_context
        if codecContext.width and codecContext.height:
            self._frameSize = [codecContext.width, codecContext.height]
        if codecContext.format is not None:
            self._pixelFormat = codecContext.format.name
        if codecContext.codec is not None:
            self._codecFormat = codecContext.codec.name

        actualRate = videoStream.average_rate or videoStream.guessed_rate
        if actualRate:
            self._frameRate = float(actualRate)
        self._frameInterval = \
            1.0 / self._frameRate if self._frameRate > 0 else -1.0

        camWidth, camHeight = self._frameSize
        self._frameSizeBytes = int(camWidth * camHeight * 3)
        logging.info(
            "Camera '{}' opened, streaming {}x{} @{}fps as '{}'".format(
                self._device, camWidth, camHeight, self._frameRate,
                self._pixelFormat))

        # size the frame buffer to hold `bufferSecs` worth of frames
        bufferedFrameCount = max(1, int(self._bufferSecs * self._frameRate))
        self._frameQueue = collections.deque(maxlen=bufferedFrameCount)
        self._framesDropped = 0
        self._frameCount = 0

        from av.video.reformatter import VideoReformatter
        self._reformatter = VideoReformatter()

        self._frameIterator = self._container.decode(video=0)
        self._streamStartTime = time.monotonic()
        self._ptsAnchor = None  # re-anchor the stream clock on the next frame

        self._startReaderThread()

        # this device now owns the camera, so hand it to anyone else who asks
        # for the same one instead of opening the camera again
        self._registerOpenDevice()

        if self._pollingTimerThread is None:
            self._setupAutoPolling()

    def _startReaderThread(self):
        """Start the background thread which reads frames from the camera.
        """
        self._stopReaderEvent.clear()
        self._readerThread = threading.Thread(
            target=self._readFramesAsync,
            name='PsychoPy-PyAVCamera-{}'.format(self._device),
            daemon=True)
        self._readerThread.start()

    def _stopReaderThread(self):
        """Stop the background reader thread and wait for it to finish.

        The thread may be blocked waiting on the camera, so this can take up to
        `readTimeout` seconds to return.

        """
        if self._readerThread is None:
            return

        self._stopReaderEvent.set()
        self._readerThread.join(timeout=self._readTimeout + 5.0)

        if self._readerThread.is_alive():
            logging.error(
                "Timed out waiting for the capture thread for camera '{}' to "
                "stop.".format(self._device))

        self._readerThread = None

    def _readFramesAsync(self):
        """Read frames from the camera until asked to stop.

        This runs in the background thread started by `_startReaderThread()`.
        Frames are converted to RGB here, off the main thread, and buffered for
        `_getFrames()` to pick up.

        """
        import av

        # How many errors in a row to put up with before giving up on the
        # stream. A camera can hand over the odd corrupt packet, such as a
        # truncated MJPEG frame when the USB bus is busy, which isn't a reason
        # to stop reading; one which never recovers is.
        maxConsecutiveErrors = 30
        nConsecutiveErrors = 0

        while not self._stopReaderEvent.is_set():
            # The iterator is a generator, so any error raised out of it
            # finishes it. Start a new one from the next packet after each
            # error rather than reading on from one which has ended.
            try:
                frame = next(self._frameIterator)
            except StopIteration:
                logging.debug(
                    "Camera '{}' reached the end of its stream.".format(
                        self._device))
                break
            except (av.error.ExitError, av.error.TimeoutError):
                # the read timed out, loop back around to check whether we have
                # been asked to stop
                self._frameIterator = self._container.decode(video=0)
                continue
            except av.error.BlockingIOError:
                # No frame is ready yet (`EAGAIN`). That says nothing about the
                # health of the stream, so it isn't counted as an error; wait
                # for the camera to catch up, waking early if asked to stop.
                self._stopReaderEvent.wait(self._noFrameRetryDelay)
                self._frameIterator = self._container.decode(video=0)
                continue
            except av.FFmpegError as err:
                nConsecutiveErrors += 1
                if nConsecutiveErrors >= maxConsecutiveErrors:
                    logging.error(
                        "Error reading from camera '{}': {}".format(
                            self._device, err))
                    break
                logging.warning(
                    "Skipping bad packet from camera '{}': {}".format(
                        self._device, err))
                self._frameIterator = self._container.decode(video=0)
                continue

            nConsecutiveErrors = 0

            if self._pausedEvent.is_set():
                del frame  # discard, but keep reading so the camera drains
                continue

            tReceived = time.monotonic()
            if frame.pts is not None and self._timeBase is not None:
                curPts = float(frame.pts * self._timeBase)
            else:  # camera gave us no timestamp, generate one
                curPts = self._frameCount * self._frameInterval
            absTime = self._absTimeForPTS(curPts, tReceived)

            # Convert here rather than on the main thread, and copy the pixels
            # out of the decoder's buffers while doing so. Frames handed to
            # clients must not reference decoder memory, since that is freed
            # when the stream closes.
            colorData = _RGBFrameAdapter(
                self._reformatter.reformat(frame, format='rgb24').to_ndarray())
            del frame

            with self._frameLock:
                if len(self._frameQueue) == self._frameQueue.maxlen:
                    self._framesDropped += 1
                self._frameQueue.append(
                    (colorData, self._frameCount, curPts, absTime))

            self._frameCount += 1

    def _getFrames(self):
        """Get the frames captured since the last call to this method.

        This is called by the `_poll()` method to collect frames from the
        capture thread. It takes everything buffered since the last call and
        dispatches it to bound clients via the `_onNewFrames()` method.

        Returns
        -------
        list
            List of tuples containing the frames and their timestamps. Each
            tuple contains (frame, frame index, timestamp).

        """
        if self._container is None:
            raise PlayerNotAvailableError(
                "Camera stream is not open. Call `open()` first.")

        with self._pollingLock:
            with self._frameLock:
                recentFrames = list(self._frameQueue)
                self._frameQueue.clear()

        self._onNewFrames(recentFrames)  # dispatch to clients any new frames

        return recentFrames

    def close(self):
        """Close the camera stream.

        This stops the capture thread and releases the camera. Camera clients
        should unregister themselves with `unbind()` before calling this from
        their own `close()` method; the stream is left running while any client
        is still bound to it.

        """
        if self._cameraClients:
            logging.debug(
                "Closed called for camera stream for device '{}' that has {} "
                "registered clients remaining. Keeping stream active.".format(
                    self._device, self.clientCount))
            return

        if self._container is None:
            logging.debug(
                "Camera stream for device '{}' is already closed.".format(
                    self._device))
            return

        self._stopReaderThread()
        self._stopAutoPolling()

        # Order matters here. The decoder owns the memory the stream, iterator
        # and reformatter refer to, so all of them have to be released before
        # the container is closed or the interpreter crashes when they are
        # finalised later.
        self._frameIterator = None
        self._videoStream = None
        self._reformatter = None
        self._timeBase = None

        try:
            self._container.close()
        except Exception as err:
            logging.error(
                "Error closing camera '{}': {}".format(self._device, err))
        finally:
            self._container = None

        with self._frameLock:
            self._frameQueue.clear()

        self._unregisterOpenDevice()

        self._streamStartTime = -1.0
        self._ptsAnchor = None
        self._frameCount = 0  # reset the frame count

    def isSameDevice(self, other):
        """
        Check if this camera device is the same as another camera device.

        Parameters
        ----------
        other : PyAVCameraDevice or dict
            Another camera device, or a device profile, to compare with.

        Returns
        -------
        bool
            True if both refer to the same physical device, False otherwise.
        """
        if isinstance(other, PyAVCameraDevice):
            return self._device == other._device
        elif isinstance(other, dict):
            return self._device == other.get('deviceName', None)

        return False

    def __del__(self):
        """Release the camera if the interface is garbage collected.
        """
        try:
            self._forceClose()  # nothing left to keep the stream open for
        except Exception:
            pass

    # --------------------------------------------------------------------------
    # Device enumeration
    #

    @staticmethod
    def getCameras(cameraLib=None):
        """Get a list of devices this interface can open.

        Parameters
        ----------
        cameraLib : str or None
            Ignored, present for signature compatibility with the other camera
            interfaces. This interface only supports `'pyav'`.

        Returns
        -------
        dict
            Mapping where camera names (`str`) are keys and values are an array
            of `CameraInfo` objects describing the modes that camera supports.

        """
        return getCameras(cameraLib=CAMERA_LIB_PYAV)

    @staticmethod
    def getAvailableDevices(best=False):
        """
        Get all available devices of this type.

        Parameters
        ----------
        best : bool
            Unused, retained for compatibility with the other camera
            interfaces.

        Returns
        -------
        list[dict]
            List of dictionaries containing the parameters needed to initialise
            each device.

        """
        profiles = []
        foundCameras = []  # cameras already seen, to avoid duplicates

        for cams in PyAVCameraDevice.getCameras().values():
            if not cams:  # skip devices with no available formats
                continue

            if cams[0].name in foundCameras:
                continue  # skip duplicate camera names
            foundCameras.append(cams[0].name)

            profiles.append({
                'deviceName': cams[0].name,
                'deviceClass': PyAVCameraDevice._deviceClassPath,
                # the camera to open, named as `__init__` takes it; profiles are
                # splatted straight into the constructor by
                # `DeviceManager.addDevice()`, so this has to be here
                'device': cams[0].name})

        return profiles


class OpenCVCameraDevice(BaseCameraDevice, isBackend=True):
    """Class providing an interface with a camera attached to the system using
    OpenCV (the `cv2` package).

    This is an alternative to the FFmpeg based interfaces
    (:class:`~psychopy.hardware.camera.FFPyPlayerCameraDevice` and
    :class:`~psychopy.hardware.camera.PyAVCameraDevice`) which talks to the
    platform's own capture API through OpenCV instead. It is the backend to
    reach for when neither `ffpyplayer` nor `av` can be installed, or when the
    experiment is already using OpenCV for computer vision work and would
    rather not pull in a second capture library.

    Like the other backends, frames are pulled from the camera by a background
    thread so that capture runs at the camera's own rate independently of the
    main thread. This matters more here than it looks: an experiment's main
    thread spends most of every display frame blocked inside `flip()` waiting
    for the vertical retrace, and a camera recording faster than the display
    refreshes would otherwise have nowhere to put the frames it produced in the
    meantime. OpenCV keeps only a handful of buffers, so those frames would be
    lost. Client objects register themselves with `bind()` to be handed new
    frames whenever the stream is polled.

    Frames are converted from OpenCV's native BGR to RGB before leaving the
    capture thread and are handed out as `_RGBFrameAdapter` objects, which
    present the same interface as `ffpyplayer`'s images. This keeps downstream
    code identical for all backends.

    Parameters
    ----------
    device : Any
        Camera device to open a stream with. This can be an integer index into
        the list returned by `getAvailableDevices()`, the name of the device
        (e.g. `'/dev/video0'` on Linux), or a device profile `dict`.
    frameSize : ArrayLike or None
        Resolution of the frame `(w, h)` in pixels. If `None`, the default frame
        size is used which is `(640, 480)`. The default value is `None`.
    frameRate : float or None
        Frame rate in frames per second. If `None`, the default frame rate is
        used which is `30.0`. The default value is `None`.
    pixelFormat : str or None
        Pixel format to request from the camera (e.g. `'yuyv422'`). If `None`,
        a format is chosen from the capabilities the camera reports for the
        requested frame size and rate.
    codecFormat : str or None
        Codec format to request from the camera (e.g. `'mjpeg'`), used instead
        of `pixelFormat` for compressed stream formats. Asking for a compressed
        format is usually what gets a camera to deliver its higher frame rates
        and resolutions over USB. If `None`, a format is chosen from the
        camera's reported capabilities.
    captureProps : dict or None
        Additional `cv2.CAP_PROP_*` properties to set on the capture, as a
        mapping of property name (e.g. `'CAP_PROP_AUTOFOCUS'`) or value onto the
        value to set it to. These are applied after the frame size, rate and
        format requested above, so they can be used to override any of them. If
        `None`, no additional properties are set. The default value is `None`.
    bufferSecs : float
        Number of seconds of video to buffer in memory between polls. Frames
        captured while the buffer is full are dropped, oldest first. The default
        value is `5.0` for 5 seconds of video.
    pollingInterval : float or None
        Interval in seconds to poll the camera stream for new frames. If `None`,
        the default polling interval is used which is equal to the frame
        interval. The default value is `None`.
    readTimeout : float or None
        Maximum time in seconds to wait for the capture thread to return when
        the stream is closed. OpenCV gives no way to interrupt a read which is
        waiting on the camera, so this bounds how long `close()` blocks before
        giving up on the thread. If `None`, a value is derived from the frame
        rate. The default value is `None`.

    Examples
    --------
    Open a camera stream with OpenCV and read frames from it::

        cam = OpenCVCameraDevice('/dev/video0', frameSize=(640, 480),
                                 frameRate=30)
        while True:
            for colorData, frameIndex, pts, absTime in cam._getFrames():
                ...  # do something with the frame
        cam.close()

    """
    backend = 'opencv'
    _captureLib = CAMERA_LIB_OPENCV
    _deviceClassPath = "psychopy.hardware.camera.OpenCVCameraDevice"

    # Name of the OpenCV capture backend to use for each capture API. These are
    # looked up on the `cv2` module when the stream is opened rather than
    # stored as values, so that this table costs nothing to define on systems
    # where OpenCV is not installed.
    _captureBackends = {
        CAMERA_API_DIRECTSHOW: 'CAP_DSHOW',
        CAMERA_API_AVFOUNDATION: 'CAP_AVFOUNDATION',
        CAMERA_API_VIDEO4LINUX2: 'CAP_V4L2'
    }

    # How many failed reads in a row mean the camera has gone away rather than
    # simply being slow to produce the next frame.
    _maxReadFailures = 60

    def __init__(self,
                 device,
                 frameSize=None,
                 frameRate=None,
                 pixelFormat=None,
                 codecFormat=None,
                 captureProps=None,
                 bufferSecs=5.0,
                 pollingInterval=None,
                 readTimeout=None,
                 **kwargs):
        # `__new__()` hands back the device already streaming from this camera
        # when there is one. It is set up already, and re-running any of this
        # would pull the stream out from under the clients bound to it.
        if self._isReusedInstance(frameSize=frameSize, frameRate=frameRate):
            return

        super().__init__()

        # whatever we were given, resolved to a camera attached to the system
        self.info = self._getDeviceProfile(device)
        self._device = self.info['deviceName']
        self._frameSize = list(frameSize) if frameSize is not None else [640, 480]
        self._frameRate = float(frameRate) if frameRate is not None else 30.0
        self._frameInterval = 1.0 / self._frameRate if self._frameRate > 0 else -1.0
        self._captureProps = dict(captureProps) if captureProps is not None else {}
        self._bufferSecs = float(bufferSecs)
        # remembered so that a polling interval derived from the frame rate can
        # be recomputed if the camera turns out to run at a different one
        self._pollingIntervalRequested = pollingInterval
        self._pollingInterval = \
            pollingInterval if pollingInterval is not None else self.frameInterval
        self._pollingTimerThread = None
        self._pollingLock = threading.Lock()
        self._frameCount = 0
        self._framesDropped = 0
        self._frameSizeBytes = -1

        # How long `close()` waits for the capture thread to come back from the
        # camera. OpenCV offers no way to interrupt a read in progress, so this
        # is the only bound on it.
        if readTimeout is None:
            readTimeout = max(1.0, 10.0 * max(self._frameInterval, 0.0))
        self._readTimeout = float(readTimeout)
        # how long to wait before trying again after a failed read, short
        # enough that a camera which is simply slow to start is not missed
        self._readRetryInterval = 0.05

        # pick a capture format from what the camera says it supports, falling
        # back to the first mode it offers if the requested one is not listed
        self._pixelFormat = pixelFormat
        self._codecFormat = codecFormat
        # whether the format was asked for by the caller rather than picked from
        # the camera's reported capabilities
        self._formatIsExplicit = not (pixelFormat is None and codecFormat is None)
        if not self._formatIsExplicit:
            self._selectCaptureFormat()

        systemName = platform.system()
        if systemName == 'Darwin':
            self._captureAPI = CAMERA_API_AVFOUNDATION
        elif systemName == 'Windows':
            self._captureAPI = CAMERA_API_DIRECTSHOW
        elif systemName == 'Linux':
            self._captureAPI = CAMERA_API_VIDEO4LINUX2
        else:
            raise OSError(
                "Unsupported platform '{}', cannot select capture API.".format(
                    systemName))

        # index OpenCV knows this camera by, worked out when the stream opens
        self._captureIndex = -1

        # OpenCV state, created in `open()`
        self._capture = None  # cv2.VideoCapture
        self._fourCC = ''  # capture format the camera settled on

        # Whether the camera reports usable presentation timestamps. Most do
        # not, in which case frames are timestamped by when they arrived, see
        # `_ptsForGrabbedFrame()`.
        self._usePosMsec = True
        self._lastPosMsec = -1.0

        # capture thread state
        self._readerThread = None
        self._stopReaderEvent = threading.Event()
        self._pausedEvent = threading.Event()
        self._streamStartTime = -1.0

        # Frames waiting to be picked up by `_getFrames()`. Bounded so that a
        # client which stops polling cannot grow this without limit; the oldest
        # frames are dropped once it is full.
        self._frameQueue = collections.deque(maxlen=1)
        self._frameLock = threading.Lock()

        self.open()  # open the camera stream

    def _selectCaptureFormat(self):
        """Choose a pixel/codec format from the camera's reported capabilities.

        Sets `_pixelFormat` and `_codecFormat` to the formats belonging to the
        mode which matches the requested frame size and rate, or to those of the
        first mode the camera reports if there is no match (see
        `findCaptureMode()`). Both are left as `None` if the camera reports no
        capabilities at all, in which case OpenCV is left to pick a format
        itself.

        """
        try:
            allCaps = self.getDeviceCapabilities(self._device)
        except Exception as err:
            logging.warning(
                "Could not query capabilities for camera '{}' ({}), letting "
                "OpenCV select a capture format.".format(self._device, err))
            return

        # Entries without a frame size come from a camera we could not query
        # properly, and say nothing about what it can be asked for.
        allCaps = [cap for cap in allCaps if cap.get('frameSize') is not None]

        if not allCaps:
            logging.warning(
                "Camera '{}' reports no capture formats, letting OpenCV select "
                "one.".format(self._device))
            return

        cap = self.findCaptureMode(allCaps, self._frameSize, self._frameRate)
        if cap is None:
            cap = allCaps[0]
            logging.warning(
                "Camera '{}' does not report a {}x{}@{}fps mode, using "
                "'{}' instead.".format(
                    self._device,
                    self._frameSize[0], self._frameSize[1], self._frameRate,
                    cap.get('codecFormat') or cap.get('pixelFormat')))

        self._pixelFormat = cap['pixelFormat']
        self._codecFormat = cap['codecFormat']

    @classmethod
    def _captureIndexFor(cls, deviceName):
        """Get the index OpenCV identifies a camera by.

        OpenCV addresses cameras by an index into its own enumeration rather
        than by name. On Linux that index is the number in the device file's
        name, which is how cameras are named here. Elsewhere the position in the
        enumerated device list is the best guess available, since both
        DirectShow and AVFoundation hand OpenCV their devices in the same order
        they are enumerated in.

        Parameters
        ----------
        deviceName : str
            Name of the camera, as `getAvailableDevices()` reports it.

        Returns
        -------
        int
            Index to open the camera with.

        """
        if (platform.system() == 'Linux' and
                deviceName.startswith(VIDEO_DEVICE_ROOT_LINUX)):
            digits = ''.join(
                c for c in os.path.basename(deviceName) if c.isdigit())
            if digits:
                return int(digits)

        for devIndex, profile in enumerate(cls.getAvailableDevices()):
            if profile['deviceName'] == deviceName:
                return devIndex

        raise CameraNotFoundError(
            "Cannot work out which camera OpenCV knows '{}' as.".format(
                deviceName))

    def _requestedFourCC(self):
        """Get the FourCC code to ask the camera to stream in.

        OpenCV asks a driver for a capture format by its FourCC code rather
        than by name, so the format names the rest of this module deals in have
        to be translated. Which format is used matters for more than colour
        fidelity: cameras commonly offer their higher resolutions and frame
        rates only over a compressed format such as MJPEG, and will silently
        drop to a few frames per second if asked for raw frames instead.

        Returns
        -------
        str or None
            FourCC code to request, or `None` if the format is unknown or was
            not specified, in which case the driver's own choice is kept.

        """
        global openCVFourCCTbl

        # a compressed format, where there is one, is what the camera is
        # actually streaming; the pixel format only describes what comes out of
        # the decoder
        for formatName in (self._codecFormat, self._pixelFormat):
            if _isNullFormat(formatName):
                continue

            formatName = str(formatName).strip().lower()
            fourCC = openCVFourCCTbl.get(formatName, None)
            if fourCC is not None:
                return fourCC

            if len(formatName) == 4:  # already a FourCC code, e.g. from V4L2
                return formatName.upper()

            logging.warning(
                "No FourCC code known for capture format '{}', letting the "
                "camera driver choose one.".format(formatName))

        return None

    @staticmethod
    def _decodeFourCC(value):
        """Turn the number OpenCV reports a FourCC code as into its characters.

        Parameters
        ----------
        value : float or int
            Value of the `CAP_PROP_FOURCC` property.

        Returns
        -------
        str
            The FourCC code as four characters, or an empty string if the
            camera did not report one.

        """
        value = int(value)
        if value <= 0:
            return ''

        return ''.join(chr((value >> (8 * i)) & 0xFF) for i in range(4)).strip()

    # --------------------------------------------------------------------------
    # Stream properties
    #

    @property
    def index(self):
        """Camera index (`int`). This is the enumerated index of this camera.
        """
        return self.info.get('index', -1)

    @property
    def name(self):
        """Camera name (`str`). This is the camera name retrieved by the OS.
        """
        return self._device

    @property
    def captureAPI(self):
        """Camera API in use (`str`), one of `'AVFoundation'`, `'DirectShow'`
        or `'Video4Linux2'`.
        """
        return self._captureAPI

    @property
    def pollingInterval(self):
        """Interval in seconds between polls of the camera stream (`float`).
        """
        return self._pollingInterval

    @property
    def frameSize(self):
        """Get the frame size of the camera stream.

        Returns
        -------
        tuple
            Frame size as (width, height). Returns `None` if the camera stream
            is not open.

        """
        if self._capture is None:
            return None

        return tuple(self._frameSize)

    @property
    def frameRate(self):
        """Get the frame rate of the camera stream.

        Returns
        -------
        float
            Frame rate in frames per second. Returns `None` if the camera stream
            is not open.

        """
        if self.info is None:
            return None

        return self._frameRate

    @property
    def frameInterval(self):
        """Get the frame interval of the camera stream.

        Returns
        -------
        float
            Frame interval in seconds. Returns `-1.0` if the frame rate is not
            known.

        """
        if self.info is None:
            return -1.0

        return 1.0 / self._frameRate if self._frameRate > 0 else -1.0

    @property
    def frameCount(self):
        """Number of frames captured since the stream was opened (`int`).
        """
        return self._frameCount

    @property
    def framesDropped(self):
        """Number of frames dropped because the buffer was full (`int`).

        Frames are dropped when `_poll()` is not called often enough to keep up
        with the camera. A non-zero value here means the stream is being polled
        less often than it is producing frames.

        """
        return self._framesDropped

    @property
    def pixelFormat(self):
        """Pixel format the camera is streaming in (`str`).
        """
        return self._pixelFormat if self._pixelFormat is not None else ''

    @property
    def codecFormat(self):
        """Codec the camera is streaming with (`str`).
        """
        return self._codecFormat if self._codecFormat is not None else ''

    @property
    def streamTime(self):
        """Time in seconds since the camera stream was opened (`float`).

        Returns `-1.0` if the stream is not open. This uses the same time base
        as the presentation timestamps handed out with frames.

        """
        if self._streamStartTime < 0:
            return -1.0

        return time.monotonic() - self._streamStartTime

    @property
    def isOpen(self):
        """Check if the camera stream is open.

        Returns
        -------
        bool
            `True` if the camera stream is open, `False` otherwise.

        """
        return self._capture is not None

    @property
    def isReady(self):
        """`True` if the camera stream is open and producing frames (`bool`).
        """
        return self.isOpen and self._frameCount > 0

    @property
    def paused(self):
        """Check if the camera stream is paused.

        Returns
        -------
        bool
            `True` if the camera stream is paused, `False` otherwise.

        """
        if self._capture is None:
            raise PlayerNotAvailableError(
                "Camera stream is not open. Call `open()` first.")

        return self._pausedEvent.is_set()

    @paused.setter
    def paused(self, value):
        self.setPause(value)

    def setPause(self, pause):
        """Pause or resume the camera stream.

        While paused the stream keeps being read from the camera, but the
        frames are discarded rather than buffered for clients. The camera's own
        buffers therefore cannot overflow while the stream is paused.

        Parameters
        ----------
        pause : bool
            If `True`, pause the camera stream. If `False`, resume the camera
            stream.

        """
        if self._capture is None:
            raise PlayerNotAvailableError(
                "Camera stream is not open. Call `open()` first.")

        if pause:
            self._pausedEvent.set()
            with self._frameLock:
                self._frameQueue.clear()
        else:
            self._pausedEvent.clear()

    # --------------------------------------------------------------------------
    # Opening, reading and closing the stream
    #

    def _applyCaptureSettings(self, capture):
        """Ask the camera for the requested format, size and frame rate.

        Whatever the camera actually gives us is taken back off it afterwards
        and recorded, since drivers substitute the nearest mode they can manage
        without reporting an error.

        Parameters
        ----------
        capture : cv2.VideoCapture
            Open capture to configure.

        """
        import cv2

        # The format goes first: changing it resets the frame size and rate on
        # a good number of drivers, which would throw away anything set before
        # it.
        fourCC = self._requestedFourCC()
        if fourCC is not None:
            if not capture.set(
                    cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*fourCC)):
                logging.warning(
                    "Camera '{}' would not stream in '{}', using whatever "
                    "format it defaults to.".format(self._device, fourCC))

        capture.set(cv2.CAP_PROP_FRAME_WIDTH, float(self._frameSize[0]))
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, float(self._frameSize[1]))
        capture.set(cv2.CAP_PROP_FPS, float(self._frameRate))

        # anything the caller wants set beyond that, applied last so it can
        # override the settings above
        for propName, propValue in self._captureProps.items():
            propId = getattr(cv2, propName, None) if isinstance(
                propName, str) else propName
            if propId is None:
                logging.warning(
                    "OpenCV has no capture property named '{}', "
                    "ignoring.".format(propName))
                continue

            if not capture.set(propId, float(propValue)):
                logging.warning(
                    "Camera '{}' would not accept capture property '{}' = "
                    "{}.".format(self._device, propName, propValue))

    def _readBackCaptureSettings(self, capture):
        """Record the format the camera actually settled on.

        Parameters
        ----------
        capture : cv2.VideoCapture
            Open capture to read the settings back off.

        """
        global v4l2FormatTbl

        import cv2

        actualWidth = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        actualHeight = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if actualWidth > 0 and actualHeight > 0:
            if [actualWidth, actualHeight] != list(self._frameSize):
                logging.warning(
                    "Camera '{}' gave a frame size of {}x{} rather than the "
                    "{}x{} requested.".format(
                        self._device, actualWidth, actualHeight,
                        self._frameSize[0], self._frameSize[1]))
            self._frameSize = [actualWidth, actualHeight]

        actualRate = float(capture.get(cv2.CAP_PROP_FPS))
        if actualRate > 0:
            if abs(actualRate - self._frameRate) > 0.01:
                logging.warning(
                    "Camera '{}' gave a frame rate of {} fps rather than the "
                    "{} fps requested.".format(
                        self._device, actualRate, self._frameRate))
            self._frameRate = actualRate

        self._frameInterval = \
            1.0 / self._frameRate if self._frameRate > 0 else -1.0
        if self._pollingIntervalRequested is None:
            self._pollingInterval = self._frameInterval

        self._fourCC = self._decodeFourCC(capture.get(cv2.CAP_PROP_FOURCC))
        if self._fourCC:
            # report the format under the name the rest of the module uses for
            # it, where we have one for it
            formatName = v4l2FormatTbl.get(
                self._fourCC.lower(), self._fourCC.lower())
            if formatName in ('mjpeg', 'h264', 'hevc'):
                self._codecFormat = formatName
                self._pixelFormat = None
            else:
                self._pixelFormat = formatName
                self._codecFormat = None

    def open(self):
        """Open the camera stream using OpenCV.

        This opens the camera device, works out the format it is actually
        streaming in, and starts the background thread which reads frames from
        it.

        """
        if self.isOpen:
            logging.debug(
                "Camera stream for device '{}' is already open.".format(
                    self._device))
            return

        try:
            import cv2
        except ImportError:
            raise ImportError(
                "The `opencv-python` library is required to open camera "
                "streams with `cameraLib='opencv'`. Install it with "
                "`pip install opencv-python`.")

        # Refuse to open a camera a second time rather than fight the device
        # already streaming from it for the hardware. Asking for a camera which
        # is already open gives back that device (see `__new__()`), so this only
        # catches objects built before the stream was opened.
        openDevice = self._deviceInstances.get(
            self._instanceKeyFor(self.info), None)
        if openDevice is not None and openDevice is not self and \
                openDevice.isOpen:
            raise CameraNotReadyError(
                "Camera '{}' has already been opened by another "
                "`OpenCVCameraDevice`. Bind extra clients to that device with "
                "`bind()` instead of opening the camera again.".format(
                    self._device))

        self._captureIndex = self._captureIndexFor(self._device)
        apiPreference = getattr(
            cv2, self._captureBackends[self._captureAPI], cv2.CAP_ANY)

        logging.info(
            "Opening camera '{}' (OpenCV index {}) with the '{}' backend at "
            "{}x{} @{}fps".format(
                self._device, self._captureIndex,
                self._captureBackends[self._captureAPI],
                self._frameSize[0], self._frameSize[1], self._frameRate))

        try:
            capture = cv2.VideoCapture(self._captureIndex, apiPreference)
        except cv2.error as err:
            raise CameraNotReadyError(
                "Failed to open camera '{}' with OpenCV: {}".format(
                    self._device, err))

        if not capture.isOpened():
            capture.release()
            raise CameraNotReadyError(
                "Failed to open camera '{}' with OpenCV (possibly caused by a "
                "device already in use by another application, or one which "
                "this OpenCV build has no backend for).".format(self._device))

        self._applyCaptureSettings(capture)
        self._readBackCaptureSettings(capture)

        camWidth, camHeight = self._frameSize
        self._frameSizeBytes = int(camWidth * camHeight * 3)
        logging.info(
            "Camera '{}' opened, streaming {}x{} @{}fps as '{}'".format(
                self._device, camWidth, camHeight, self._frameRate,
                self._fourCC or CAMERA_UNKNOWN_VALUE))

        # size the frame buffer to hold `bufferSecs` worth of frames
        bufferedFrameCount = max(1, int(self._bufferSecs * self._frameRate))
        self._frameQueue = collections.deque(maxlen=bufferedFrameCount)
        self._framesDropped = 0
        self._frameCount = 0

        self._capture = capture
        self._streamStartTime = time.monotonic()
        self._ptsAnchor = None  # re-anchor the stream clock on the next frame
        self._usePosMsec = True
        self._lastPosMsec = -1.0

        self._startReaderThread()

        # this device now owns the camera, so hand it to anyone else who asks
        # for the same one instead of opening the camera again
        self._registerOpenDevice()

        if self._pollingTimerThread is None:
            self._setupAutoPolling()

    def _startReaderThread(self):
        """Start the background thread which reads frames from the camera.
        """
        self._stopReaderEvent.clear()
        self._readerThread = threading.Thread(
            target=self._readFramesAsync,
            name='PsychoPy-OpenCVCamera-{}'.format(self._device),
            daemon=True)
        self._readerThread.start()

    def _stopReaderThread(self):
        """Stop the background reader thread and wait for it to finish.

        The thread may be blocked waiting on the camera, and OpenCV gives no
        way to interrupt that, so this can take up to `readTimeout` seconds to
        return.

        """
        if self._readerThread is None:
            return

        self._stopReaderEvent.set()
        self._readerThread.join(timeout=self._readTimeout + 5.0)

        if self._readerThread.is_alive():
            logging.error(
                "Timed out waiting for the capture thread for camera '{}' to "
                "stop.".format(self._device))

        self._readerThread = None

    def _ptsForGrabbedFrame(self, capture, tReceived):
        """Get the presentation timestamp for the frame just grabbed.

        Cameras are supposed to report where each frame sits in the stream
        through `CAP_PROP_POS_MSEC`, but most webcams report nothing usable
        there, so this falls back to timing frames by when they arrived. The
        fallback is decided once, on the first frame that fails to produce a
        sane timestamp, rather than per frame, so that a stream cannot end up
        with its frames timed against two different clocks.

        Parameters
        ----------
        capture : cv2.VideoCapture
            Capture the frame was grabbed from.
        tReceived : float
            Local time in seconds, from `time.monotonic()`, at which the frame
            was grabbed.

        Returns
        -------
        float
            Presentation timestamp of the frame, in seconds since the stream
            was opened.

        """
        import cv2

        if self._usePosMsec:
            try:
                posMsec = float(capture.get(cv2.CAP_PROP_POS_MSEC))
            except Exception:
                posMsec = -1.0

            if posMsec > 0.0 and posMsec > self._lastPosMsec:
                self._lastPosMsec = posMsec
                return posMsec / 1000.0

            logging.debug(
                "Camera '{}' does not report usable frame timestamps, timing "
                "frames by when they arrive instead.".format(self._device))
            self._usePosMsec = False

        return tReceived - self._streamStartTime

    def _frameToRGB(self, frame):
        """Convert a frame as OpenCV read it into RGB.

        Parameters
        ----------
        frame : numpy.ndarray
            Frame as returned by `cv2.VideoCapture.retrieve()`.

        Returns
        -------
        numpy.ndarray
            The frame as RGB24, with shape `(height, width, 3)`.

        """
        import cv2

        if frame.ndim == 2:  # monochrome camera
            return cv2.cvtColor(frame, cv2.COLOR_GRAY2RGB)

        if frame.shape[2] == 4:  # some cameras hand over an alpha channel
            return cv2.cvtColor(frame, cv2.COLOR_BGRA2RGB)

        return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

    def _readFramesAsync(self):
        """Read frames from the camera until asked to stop.

        This runs in the background thread started by `_startReaderThread()`.
        Frames are converted to RGB here, off the main thread, and buffered for
        `_getFrames()` to pick up.

        """
        failedReads = 0

        while not self._stopReaderEvent.is_set():
            capture = self._capture
            if capture is None:  # stream closed from under us
                break

            # `grab()` returns as soon as the camera has handed a frame over,
            # before anything is decoded, so the time taken here is as close as
            # OpenCV lets us get to when the frame was actually captured
            try:
                grabbed = capture.grab()
            except Exception as err:
                logging.error(
                    "Error reading from camera '{}': {}".format(
                        self._device, err))
                break

            tReceived = time.monotonic()

            if not grabbed:
                failedReads += 1
                if failedReads >= self._maxReadFailures:
                    logging.error(
                        "Camera '{}' stopped delivering frames after {} failed "
                        "reads in a row.".format(
                            self._device, failedReads))
                    break

                # the camera may simply be slow to come up, so back off rather
                # than spinning on a device which is not producing yet
                self._stopReaderEvent.wait(self._readRetryInterval)
                continue

            failedReads = 0
            curPts = self._ptsForGrabbedFrame(capture, tReceived)

            if self._pausedEvent.is_set():
                # keep draining the camera so its buffers cannot overflow, but
                # do not pay for decoding frames nobody will see
                continue

            try:
                retrieved, frame = capture.retrieve()
            except Exception as err:
                logging.error(
                    "Error decoding a frame from camera '{}': {}".format(
                        self._device, err))
                break

            if not retrieved or frame is None:
                continue

            absTime = self._absTimeForPTS(curPts, tReceived)

            # Convert here rather than on the main thread. Frames come off
            # OpenCV as BGR, which nothing downstream expects, and the main
            # thread is typically blocked waiting on the display's vertical
            # retrace while this runs.
            colorData = _RGBFrameAdapter(self._frameToRGB(frame))
            del frame

            with self._frameLock:
                if len(self._frameQueue) == self._frameQueue.maxlen:
                    self._framesDropped += 1
                self._frameQueue.append(
                    (colorData, self._frameCount, curPts, absTime))

            self._frameCount += 1

    def _getFrames(self):
        """Get the frames captured since the last call to this method.

        This is called by the `_poll()` method to collect frames from the
        capture thread. It takes everything buffered since the last call and
        dispatches it to bound clients via the `_onNewFrames()` method.

        Returns
        -------
        list
            List of tuples containing the frames and their timestamps. Each
            tuple contains (frame, frame index, pts, absTime).

        """
        if self._capture is None:
            raise PlayerNotAvailableError(
                "Camera stream is not open. Call `open()` first.")

        with self._pollingLock:
            with self._frameLock:
                recentFrames = list(self._frameQueue)
                self._frameQueue.clear()

        self._onNewFrames(recentFrames)  # dispatch to clients any new frames

        return recentFrames

    def close(self):
        """Close the camera stream.

        This stops the capture thread and releases the camera. Camera clients
        should unregister themselves with `unbind()` before calling this from
        their own `close()` method; the stream is left running while any client
        is still bound to it.

        """
        if self._cameraClients:
            logging.debug(
                "Closed called for camera stream for device '{}' that has {} "
                "registered clients remaining. Keeping stream active.".format(
                    self._device, self.clientCount))
            return

        if self._capture is None:
            logging.debug(
                "Camera stream for device '{}' is already closed.".format(
                    self._device))
            return

        self._stopReaderThread()
        self._stopAutoPolling()

        # Hold on to the capture until both threads which touch it have
        # stopped, since releasing it from under a read in progress crashes
        # some backends.
        capture, self._capture = self._capture, None
        try:
            capture.release()
        except Exception as err:
            logging.error(
                "Error closing camera '{}': {}".format(self._device, err))

        with self._frameLock:
            self._frameQueue.clear()

        self._unregisterOpenDevice()

        self._streamStartTime = -1.0
        self._ptsAnchor = None
        self._frameCount = 0  # reset the frame count

    def isSameDevice(self, other):
        """
        Check if this camera device is the same as another camera device.

        Parameters
        ----------
        other : OpenCVCameraDevice or dict
            Another camera device, or a device profile, to compare with.

        Returns
        -------
        bool
            True if both refer to the same physical device, False otherwise.
        """
        if isinstance(other, OpenCVCameraDevice):
            return self._device == other._device
        elif isinstance(other, dict):
            return self._device == other.get('deviceName', None)

        return False

    def __del__(self):
        """Release the camera if the interface is garbage collected.
        """
        try:
            self._forceClose()  # nothing left to keep the stream open for
        except Exception:
            pass

    # --------------------------------------------------------------------------
    # Device enumeration
    #

    @staticmethod
    def getCameras(cameraLib=None):
        """Get a list of devices this interface can open.

        Parameters
        ----------
        cameraLib : str or None
            Ignored, present for signature compatibility with the other camera
            interfaces. This interface only supports `'opencv'`.

        Returns
        -------
        dict
            Mapping where camera names (`str`) are keys and values are an array
            of `CameraInfo` objects describing the modes that camera supports.

        """
        videoDevices = getCameras(cameraLib=CAMERA_LIB_OPENCV)

        if videoDevices or platform.system() != 'Linux':
            return videoDevices

        # Cameras are enumerated on Linux with `v4l2-ctl`, which OpenCV does
        # not otherwise need. Fall back to the device files themselves so that
        # cameras are still selectable on systems without it, accepting that
        # nothing can be said about the formats they support.
        import glob
        devFiles = sorted(
            glob.glob(os.path.join(VIDEO_DEVICE_ROOT_LINUX, 'video*')))

        if not devFiles:
            return videoDevices

        logging.warning(
            "Could not query camera formats (is `v4l2-ctl` installed?), "
            "falling back to listing video devices in '{}'. Some of these may "
            "not be cameras.".format(VIDEO_DEVICE_ROOT_LINUX))

        for devIndex, devFile in enumerate(devFiles):
            videoDevices[devFile] = [CameraInfo(
                index=devIndex,
                name=devFile,
                pixelFormat=CAMERA_UNKNOWN_VALUE,
                codecFormat=CAMERA_UNKNOWN_VALUE,
                frameSize=None,
                frameRate=CAMERA_NULL_FRAMERATE,
                cameraAPI=CAMERA_API_VIDEO4LINUX2,
                cameraLib=CAMERA_LIB_OPENCV)]

        return videoDevices

    @staticmethod
    def getAvailableDevices(best=False):
        """
        Get all available devices of this type.

        Parameters
        ----------
        best : bool
            Unused, retained for compatibility with the other camera
            interfaces.

        Returns
        -------
        list[dict]
            List of dictionaries containing the parameters needed to initialise
            each device.

        """
        profiles = []
        foundCameras = []  # cameras already seen, to avoid duplicates

        for cams in OpenCVCameraDevice.getCameras().values():
            if not cams:  # skip devices with no available formats
                continue

            if cams[0].name in foundCameras:
                continue  # skip duplicate camera names
            foundCameras.append(cams[0].name)

            profiles.append({
                'deviceName': cams[0].name,
                'deviceClass': OpenCVCameraDevice._deviceClassPath,
                # the camera to open, named as `__init__` takes it; profiles are
                # splatted straight into the constructor by
                # `DeviceManager.addDevice()`, so this has to be here
                'device': cams[0].name})

        return profiles


# class name alias for legacy support. NB devices saved with the deviceClass
# `psychopy.hardware.camera.CameraDevice` use `ffpyplayer`, so this can't be
# made to mean `BaseCameraDevice`.
CameraDevice = CameraInterface = FFPyPlayerCameraDevice

# Camera interface to use for each supported capture library.
_cameraDeviceLibTbl = {
    CAMERA_LIB_FFPYPLAYER: FFPyPlayerCameraDevice,
    CAMERA_LIB_PYAV: PyAVCameraDevice,
    CAMERA_LIB_OPENCV: OpenCVCameraDevice
}


def getCameraDeviceClass(cameraLib=None):
    """Get the camera interface class which uses the given capture library.

    Parameters
    ----------
    cameraLib : str or None
        Capture library the interface should use, one of `'ffpyplayer'`,
        `'pyav'` or `'opencv'`. If `None`, the preferred library is used:
        `camera.backend` if it has been set, otherwise the `cameraLib`
        preference.

    Returns
    -------
    type
        Subclass of `BaseCameraDevice` which opens camera streams using
        `cameraLib`.

    """
    global _cameraDeviceLibTbl

    cameraLib = _resolveCameraLib(cameraLib)

    try:
        return _cameraDeviceLibTbl[cameraLib]
    except KeyError:
        raise ValueError(
            "Invalid value for parameter `cameraLib`, expected one of {}, got "
            "'{}'.".format(
                ", ".join(repr(k) for k in _cameraDeviceLibTbl), cameraLib))


# Movie writer to use for each supported encoder library.
import psychopy.tools.movietools as mt
_movieWriterLibTbl = {
    CAMERA_LIB_FFPYPLAYER: mt.FFPyPlayerMovieWriter,
    CAMERA_LIB_PYAV: mt.PyAVMovieWriter,
    CAMERA_LIB_OPENCV: mt.OpenCVMovieWriter
}


def getMovieWriterClass(encoderLib=None):
    """Get the movie writer class which encodes with the given library.

    Parameters
    ----------
    encoderLib : str or None
        Encoder library the writer should use, one of `'ffpyplayer'`, `'pyav'`
        or `'opencv'`. If `None`, the preferred camera library is used:
        `camera.backend` if it has been set, otherwise the `cameraLib`
        preference.

    Returns
    -------
    type
        Subclass of `MovieWriter` which encodes movie files using `encoderLib`.

    """
    global _movieWriterLibTbl

    encoderLib = _resolveCameraLib(encoderLib)

    try:
        return _movieWriterLibTbl[encoderLib]  # these match constants `MOVIE_WRITER_LIB_*`
    except KeyError:
        raise ValueError(
            "Invalid value for parameter `encoderLib`, expected one of {}, got "
            "'{}'.".format(
                ", ".join(repr(k) for k in _movieWriterLibTbl), encoderLib))


class Camera:
    """Class for displaying and recording video from a USB/PCI connected camera.

    This class is capable of opening, recording, and saving camera video streams
    to disk. Camera stream reading/writing is done in a separate thread, 
    allowing capture to occur in the background while the main thread is free to 
    perform other tasks. This allows for capture to occur at higher frame rates
    than the display refresh rate. Audio recording is also supported if a 
    microphone interface is provided, where recording will be synchronized with 
    the video stream (as best as possible). Video and audio can be saved to disk 
    either as a single file or as separate files.

    Several `Camera` objects may name the same physical camera, in which case
    they share the single device which streams from it rather than each trying
    to open the hardware. Each keeps its own recording, so `record()` and
    `stop()` can be called on each of them at whatever times suit it, and the
    camera is released once the last of them has been closed. Since the stream
    is shared, the frame size and rate are those the camera was first opened
    with; asking a later `Camera` for different ones logs a warning and gives
    the settings already in use.

    Parameters
    ----------
    device : int, str, BaseCameraDevice or None
        Camera to open a stream with. If the ID is not valid, an error will be
        raised when `open()` is called. Value can be a string or number. String
        values are platform-dependent: a DirectShow URI or camera name on
        Windows, or a camera name/index on MacOS. Specifying a number (>=0) is a
        platform-independent means of selecting a camera. PsychoPy enumerates
        possible camera devices and makes them selectable without explicitly
        having the name of the cameras attached to the system. Use caution when
        specifying an integer, as the same index may not reference the same
        camera every time.
    mic : :class:`~psychopy.sound.microphone.Microphone`, None or False
        Microphone to record audio samples from during recording. Pass `None`
        to use the first microphone available, or `False` for no audio at all.
        The microphone input device must not be in use when `record()` is 
        called. The audio
        track will be merged with the video upon calling `save()`. Make sure 
        that `Microphone.maxRecordingSize` is specified to a reasonable value to 
        prevent the audio track from being truncated. Specifying a microphone
        adds some latency to starting and stopping camera recording due to the 
        added overhead involved with synchronizing the audio and video streams.
    frameRate : int or None
        Frame rate to record the camera stream at. If `None`, the camera's
        default frame rate will be used.
    frameSize : tuple or None
        Size (width, height) of the camera stream frames to record. If `None`,
        the camera's default frame size will be used. 
    cameraLib : str or None
        Interface library (backend) to use for accessing the camera, one of
        `'ffpyplayer'`, `'pyav'` or `'opencv'`. The first two use FFmpeg
        underneath but bind to it differently; `'pyav'` is the one to use on
        Python versions for which `ffpyplayer` provides no wheels. `'opencv'`
        talks to the platform's capture API through OpenCV instead, which is
        worth reaching for when neither FFmpeg binding can be installed or when
        the experiment is using OpenCV for computer vision work anyway; note
        that it gives less control over how the video is encoded. If `None`
        (the default), the preferred library is used: `camera.backend` if it
        has been set, otherwise the `cameraLib` preference.
        Switching camera libraries could help resolve issues with camera
        compatibility. More camera libraries may be installed via extension
        packages.
    bufferSecs : float
        Size of the real-time camera stream buffer specified in seconds. This 
        will tell the library to allocate a buffer that can hold enough 
        frames to cover the specified number of seconds of video. This should
        be large enough to cover the time it takes to process frames in the
        main thread.
    win : :class:`~psychopy.visual.Window` or None
        Optional window associated with this camera. Some functionality may
        require an OpenGL context for presenting frames to the screen. If you 
        are not planning to display the camera stream, this parameter can be
        safely ignored.
    name : str
        Label for the camera for logging purposes.
    keepFrames : int
        Number of frames to keep in memory for the camera stream. Calling 
        `getVideoFrames()` will return the most recent `keepFrames` frames from
        the camera stream. If `keepFrames` is set to `0`, no frames will be kept
        in memory and the camera stream will not be buffered. This is useful if 
        the user desires to access raw frame data from the camera stream.
    latencyBias : float
        Latency bias to correct for asychrony between the camera and the
        microphone. This is the amount of time in seconds to add to the
        microphone recording start time to shift the audio track to match 
        corresponding events in the video stream. This is needed for some
        cameras whose drivers do not accurately report timestamps for camera 
        frames. Positive values will shift the audio track forward in time, and 
        negative values will shift backwards.
    usageMode : str
        Usage mode hint for the camera aquisition. This with enable 
        optimizations for specific applications that will improve performance 
        and reduce memory usage. The default value is 'video', which is suitable 
        for recording video streams with audio efficently. The 'cv' mode is for 
        computer vision applications where frames from the camera stream are 
        processed in real-time (e.g. object detection, tracking, etc.) and the 
        video is not being saved to disk. Audio will not be recorded in this
        mode even if a microphone is provided. Frames are available as soon as
        the camera is open in 'cv' mode, without calling `record()` first, so a
        live view can be shown straight away. In 'video' mode frames are kept
        only while a recording is in progress, since that is what they are
        captured for.

    Examples
    --------
    Opening a camera stream and closing it::

        camera = Camera(device=0)
        camera.open()  # exception here on invalid camera
        camera.close()

    Recording 5 seconds of video and saving it to disk::

        cam = Camera(0)
        cam.open()
        cam.record()  # starts recording

        while cam.recordingTime < 5.0:  # record for 5 seconds
            if event.getKeys('q'):
                break
            cam.update()

        cam.stop()  # stops recording
        cam.save('myVideo.mp4')
        cam.close()
    
    Providing a microphone as follows enables audio recording::

        mic = Microphone(0)
        cam = Camera(0, mic=mic)
    
    Overriding the default frame rate and size (if `cameraLib` supports it)::

        cam = Camera(0, frameRate=30, frameSize=(640, 480), cameraLib=u'opencv')

    Showing a live view of the camera on screen. Pass the window the frames are
    to be drawn to, then hand the camera to an `ImageStim` as its image. In
    `'cv'` usage mode the stream is live as soon as the camera is open, so no
    recording is needed just to see it::

        cam = Camera(0, win=win, usageMode='cv')
        cam.open()

        # the stim pulls the most recent frame each time it is drawn
        camView = visual.ImageStim(win, image=cam, size=cam.frameSize)

        while not event.getKeys('q'):
            camView.draw()
            win.flip()

        cam.close()

    Recording separate clips from one camera over different intervals. Both
    objects name the same camera, so they share its stream and record from it
    independently::

        practice = Camera(0)
        trials = Camera(0)

        practice.open()
        trials.open()  # the camera is already open, this just joins its stream

        practice.record()
        ...
        practice.stop()
        practice.save('practice.mp4')

        trials.record()  # the camera never stopped streaming in between
        ...
        trials.stop()
        trials.save('trials.mp4')

        practice.close()
        trials.close()  # the camera is released once the last client leaves

    """
    def __init__(self, device=0, mic=None, cameraLib=None,
                 frameRate=None, frameSize=None, bufferSecs=4, win=None,
                 name='cam', keepFrames=5, usageMode='video'):
        # add attributes for setters
        self.__dict__.update(
            {'_device': None,
             '_captureThread': None,
             '_mic': None,
             '_outFile': None,
             '_mode': u'video',
             '_frameRate': None,
             '_frameRateFrac': None,
             '_frameSize': None,
             '_size': None,
             '_cameraLib': u''})
        
        # the library asked for, or `None` if it was left to us; the device this
        # camera ends up reading has the final say, see `_resolveCaptureDevice()`
        self._cameraLibRequested = cameraLib
        self._cameraLib = _resolveCameraLib(cameraLib)

        # transform frameSize if string
        if isinstance(frameSize, str):
            if frameSize in standardResolutions:
                # get from standard resolutions dictionary
                frameSize = standardResolutions[frameSize]
            else:
                # handle WxH format
                if 'x' not in frameSize.lower():
                    raise ValueError(f"Invalid frameSize string: {frameSize}")
                frameSize = tuple(map(int, frameSize.lower().split('x')))

        # validate if framesize is a tuple of two positive integers, `None`
        # is allowed and means the camera's default frame size is used
        if frameSize is not None and not (
                isinstance(frameSize, tuple) and len(frameSize) == 2 and 
                all(isinstance(x, int) and x > 0 for x in frameSize)):
            raise ValueError(f"Invalid frameSize: {frameSize}")

        self._frameSize = frameSize

        # The device this camera was asked for, kept so that the capture
        # device can be resolved again if `open()` is called after `close()`
        # has released it.
        self._deviceSpec = {
            'device': device,
            'frameRate': frameRate,
            'frameSize': frameSize,
            'bufferSecs': bufferSecs}

        # find (or create) the device which does the actual capturing
        self._capture = None
        self._resolveCaptureDevice()

        # handle microphone
        self.mic = None
        if mic is False or usageMode == CAMERA_MODE_CV:
            # `False` explicitly asks for no audio, and CV mode never records it
            self.mic = None
        elif isinstance(mic, MicrophoneDevice.resolveBackend()):
            # if given a device object, use it
            self.mic = mic
        elif isinstance(mic, Microphone):
            # if given a Microphone, use its device
            self.mic = mic.device
        elif mic is None:
            # if given None, get the first available device
            for name, obj in DeviceManager.getInitialisedDevices(MicrophoneDevice).items():
                self.mic = obj
                break
            # if there are none, set one up
            if self.mic is None:
                for profile in MicrophoneDevice.getAvailableDevices():
                    self.mic = DeviceManager.addDevice(**profile)
                    break
        elif isinstance(mic, str) and DeviceManager.getDevice(mic) is not None:
            # if given a device name, get the device
            self.mic = DeviceManager.getDevice(mic)
        else:
            # anything else, try to initialise a new device from params
            self.mic = MicrophoneDevice(
                index=mic
            )

        # current camera frame since the start of recording
        self.status = NOT_STARTED
        self._recording = False
        self._bufferSecs = float(bufferSecs)
        self._lastFrame = None  # use None to avoid imports for ImageStim
        self._keepFrames = keepFrames  # number of frames to keep in memory
        self._frameCount = 0  # number of frames read from the camera stream
        self._frameStore = collections.deque(maxlen=keepFrames)
        self._usageMode = usageMode  # usage mode for the camera
        self._unsaved = False  # is there any footage not saved?

        # other information
        self.name = name
        # timestamp data
        self._streamTime = 0.0
        # store win (unused but needs to be set/got safely for parity with JS)
        self._win = None

        # recording properties
        self._isStarted = False  # is the stream started?
        self._audioReady = False
        self._videoReady = False

        self._latencyBias = 0.0  # latency bias in seconds

        # `_recordingRequested` says a recording has been asked for, while
        # `_isRecording` says frames are actually being kept. They differ while
        # waiting for the camera to reach `_tRecordingStartRequested`.
        #
        # `_isRecording` is shared: microphone backends which stream into their
        # clients' buffers set it on us too, as soon as audio starts arriving.
        # The video side therefore tracks its own start with
        # `_videoRecordingStarted`, so that whichever stream begins first cannot
        # stop the other from recording that it has begun.
        self._recordingRequested = False
        self._videoRecordingStarted = False
        # Microphone backends which stream into their clients' buffers read
        # these directly off us to decide which samples belong to the recording,
        # so the idle value has to be one that excludes everything rather than
        # one that lets every block through.
        self._tRecordingStartRequested = float('inf')
        self._tRecordingStopRequested = None
        self._tRecordingStart = -1.0  # when the first frame actually arrived
        # capture time of the last frame written to the recording
        self._tLastRecordedFrame = -1.0
        # how long `record(waitForStart=True)` waits for both streams to come up
        self._startTimeout = 10.0
        # How long after the stop time to wait for the frame which closes the
        # recording off, see `_checkScheduledStop()`. Frames reach us some time
        # after they are captured, so the last ones of a recording are still on
        # their way when the stop time comes.
        self._stopTimeout = 0.5
        self._recordingBuffer = []  # buffer for storing frames during recording
        self._nRecordedFrames = 0  # number of frames recorded during recording

        # Capture time of the first audio sample of the recording, which
        # microphone backends that stream into their clients' buffers set on
        # us as it arrives. The audio track is lined up with the video track
        # from this, see `_alignAudioToVideo()`.
        self._tFirstAudioSample = -1.0

        self._absAudioRecStartPos = -1.0  # in samples
        self._absAudioRecStopPos = -1.0

        self._isRecording = False

        # Movie writer instance, a `MovieWriter` subclass which knows how to
        # encode frames with whichever library was asked for. Frames are handed
        # to it from the camera's polling thread while the main thread may be
        # opening or closing it, so all access to it is serialised through
        # `_movieWriterLock`.
        self._movieWriterLock = threading.RLock()
        self._movieWriter = None
        self._tempVideoFile = None  # temporary video file for recording

        # thread for polling the microphone
        self._audioTrack = None  # audio track from the recent recording
        # keep track of the last video file saved
        self._lastVideoFile = None

        # OpenGL stuff, just declare these attributes for now
        self._pixbuffId = None
        self._textureId = None
        self._interpolate = True  # use bilinear interpolation by default
        self._texFilterNeedsUpdate = True  # flag to update texture filtering
        # Frame dimensions and buffer size the texture was allocated with, set
        # by `_setupTextureBuffers`. These are cached rather than read back off
        # the capture device on each transfer, so that the texture and the data
        # written into it cannot disagree if the device renegotiates its format
        # mid-stream.
        self._texBufferSizeBytes = None  # size of the texture buffer
        self._texWidth = self._texHeight = 0
        # Whether `_lastFrame` has yet to be transferred to the GPU. Set when a
        # new frame arrives, cleared once it has been uploaded.
        self._frameNeedsUpload = False

        # Cached colour conversion context, built on first use and reused for
        # every frame after that. Creating one per frame costs far more than the
        # conversion itself. `_swsContextKey` records the frame format the
        # context was built for, so it can be rebuilt if that ever changes.
        self._swsContext = None
        self._swsContextKey = None

        # computer vison mode 
        self._cascadeClassifiers = {}  # list of classifiers for CV mode

        # keep track of files to merge
        self._filesToMerge = []  # list of tuples (videoFile, audioFile)

        self.setWin(win)  # sets up OpenGL stuff if needed

    def authorize(self):
        """Get permission to access the camera. Not implemented locally yet.
        """
        pass  # NOP

    @property
    def latencyBias(self):
        """Latency bias in seconds (`float`).

        This is the latency bias that is applied to the timestamps of the frames
        in the camera stream. This is useful for synchronizing the camera stream
        with other devices such as microphones or audio interfaces. The default
        value is `0.0`, which means no latency bias is applied.

        """
        return self._latencyBias
    
    @latencyBias.setter
    def latencyBias(self, value):
        """Set the latency bias in seconds (`float`).

        This is the latency bias that is applied to the timestamps of the frames
        in the camera stream. This is useful for synchronizing the camera stream
        with other devices such as microphones or audio interfaces. The default
        value is `0.0`, which means no latency bias is applied.

        Parameters
        ----------
        value : float
            Latency bias in seconds.

        """
        if not isinstance(value, (int, float)):
            raise TypeError("Latency bias must be a number.")
        
        self._latencyBias = float(value)

    @property
    def streamTime(self):
        """Current stream time in seconds (`float`).

        This is the current absolute time in seconds from the time the PC was 
        booted. This is not the same as the recording time, which is the time
        since the recording started. This can be useful for synchronizing the 
        camera stream with other devices. Value is -1.0 if the capture is not 
        available.

        """
        if self._capture is None:
            return -1.0
        
        return self._capture.streamTime
    
    @property
    def frameSize(self):
        """Size of the video frame obtained from recent metadata (`float` or
        `None`).

        Only valid after an `open()` and successive `_enqueueFrame()` call as
        metadata needs to be obtained from the stream. Returns `None` if not
        valid.
        """
        if self._capture is None:
            return None

        return self._capture.frameSize

    @property
    def frameRate(self):
        """Frame rate of the video stream (`float` or `None`).

        Only valid after an `open()` and successive `_enqueueFrame()` call as
        metadata needs to be obtained from the stream. Returns `None` if not
        valid.

        """
        if self._capture is None:
            return None

        return self._capture.frameRate

    @property
    def frameInterval(self):
        """Frame interval in seconds (`float`).

        This is the time between frames in the video stream. This is computed
        from the frame rate of the video stream. If the frame rate is not set,
        this will return `None`.

        """
        if self._capture is None or self._capture.frameRate is None:
            return -1.0

        return 1.0 / self._capture.frameRate

    def _assertCameraReady(self):
        """Assert that the camera is ready. Raises a `CameraNotReadyError` if
        the camera is not ready.
        """
        if not self.isReady:
            raise CameraNotReadyError("Camera is not ready.")

    @property
    def isRecording(self):
        """`True` if the video is presently recording (`bool`)."""
        # Status flags as properties are pretty useful for users since they are
        # self documenting and prevent the user from touching the status flag
        # attribute directly.
        #
        return self._isRecording
    
    @property
    def isStopping(self):
        """`True` if a scheduled stop is pending (`bool`).

        This is the window between a call to `stop(when=...)` and the moment
        that stop takes effect. The recording is still running and frames are
        still going into it, but it has been told when to end.

        An immediate `stop()` shows up here too, for the short time it takes
        the frames captured before it to arrive from the camera (usually a
        frame interval or two). Those frames still go into the recording,
        although `isRecording` is already `False`. This goes back to `False`
        once the recording has been closed off, at which point `isRecording`
        is `False` too.

        """
        return self._recordingRequested and \
            self._tRecordingStopRequested is not None

    @property
    def isStarted(self):
        """`True` if the stream has started (`bool`). This status is given after
        `open()` has been called on this object.
        """
        if hasattr(self, "_isStarted"):
            return self._isStarted

    @property
    def isNotStarted(self):
        """`True` if the stream may not have started yet (`bool`). This status
        is given before `open()` or after `close()` has been called on this
        object.
        """
        return not self.isStarted

    @property
    def isStopped(self):
        """`True` if the recording has stopped (`bool`). This does not mean that
        the stream has stopped, `getVideoFrame()` will still yield frames until
        `close()` is called.
        """
        return not self._isRecording

    @property
    def metadata(self):
        """Video metadata retrieved during the last frame update
        (`MovieMetadata`).
        """
        return self.getMetadata()

    def getMetadata(self):
        """Get stream metadata.

        Returns
        -------
        MovieMetadata vor None
            Metadata about the video stream, retrieved during the last frame
            update (`_enqueueFrame` call). If no metadata is available,
            returns `None`. This is useful for getting information about the
            video stream such as frame size, frame rate, pixel format, etc.

        """
        return self._capture.getMetadata() if self._capture else None

    _getCamerasCache = {}

    @staticmethod
    def getCameras(cameraLib=None):
        """Get information about installed cameras on this system.

        Parameters
        ----------
        cameraLib : str or None
            Capture library the cameras are to be opened with, either
            `'ffpyplayer'` or `'pyav'`. If `None`, the preferred library is
            used: `camera.backend` if it has been set, otherwise the
            `cameraLib` preference.

        Returns
        -------
        dict
            Mapping of camera information objects.

        """
        # not pluggable yet, needs to be made available via extensions
        return getCameraDeviceClass(cameraLib).getCameras(
            cameraLib=cameraLib)

    @staticmethod
    def getAvailableDevices(cameraLib=None):
        """Get a list of available camera devices on this system.

        Parameters
        ----------
        cameraLib : str or None
            Capture library the cameras are to be opened with, either
            `'ffpyplayer'` or `'pyav'`. If `None`, the preferred library is
            used: `camera.backend` if it has been set, otherwise the
            `cameraLib` preference.

        Returns
        -------
        list
            List of available camera devices. Each device is represented as a
            dictionary containing information about the device.

        """
        return getCameraDeviceClass(cameraLib).getAvailableDevices()

    @staticmethod
    def getCameraDescriptions(collapse=False, cameraLib=None):
        """Get a mapping or list of camera descriptions.

        Camera descriptions are a compact way of representing camera settings
        and formats. Description strings can be used to specify which camera
        device and format to use with it to the `Camera` class.

        Descriptions have the following format (example)::

            '[Live! Cam Sync 1080p] 160x120@30fps, mjpeg'

        This shows a specific camera format for the 'Live! Cam Sync 1080p'
        webcam which supports 160x120 frame size at 30 frames per second. The
        last value is the codec or pixel format used to decode the stream.
        Different pixel formats and codecs vary in performance.

        Parameters
        ----------
        collapse : bool
            Return camera information as string descriptions instead of
            `CameraInfo` objects. This provides a more compact way of
            representing camera formats in a (reasonably) human-readable format.
        cameraLib : str or None
            Capture library the cameras are to be opened with, either
            `'ffpyplayer'` or `'pyav'`. If `None`, the preferred library is
            used: `camera.backend` if it has been set, otherwise the
            `cameraLib` preference.

        Returns
        -------
        dict or list
            Mapping (`dict`) of camera descriptions, where keys are camera names
            (`str`) and values are a `list` of format description strings
            associated with the camera. If `collapse=True`, all descriptions
            will be returned in a single flat list. This might be more useful
            for specifying camera formats from a single GUI list control.

        """
        return getCameraDescriptions(
            collapse=collapse, cameraLib=cameraLib)

    @property
    def device(self):
        """Camera to use (`str` or `None`).

        String specifying the name of the camera to open a stream with. This
        must be set prior to calling `start()`. If the name is not valid, an
        error will be raised when `start()` is called.

        """
        return self._device

    @device.setter
    def device(self, value):
        if value in (None, "None", "none", "Default", "default"):
            value = 0

        self._device = value

    @property
    def _hasPlayer(self):
        """`True` if we have an active media player instance.
        """
        # deprecated - remove in future versions and use `isStarted` instead
        return self.isStarted

    @property
    def mic(self):
        """Microphone to record audio samples from during recording
        (:class:`~psychopy.sound.microphone.Microphone` or `None`). 
        
        If `None`, no audio will be recorded. Cannot be set after opening a 
        camera stream.
        """
        return self._mic

    @mic.setter
    def mic(self, value):
        if self.isStarted:
            raise CameraError("Cannot set microphone after starting camera.")
        
        self._mic = value

    @property
    def _hasAudio(self):
        """`True` if we have a microphone object for audio recording.
        """
        return self._mic is not None
    
    @property
    def keepFrames(self):
        """Number of frames to keep in memory for the camera stream (`int`).
        """
        return self._keepFrames
    
    @keepFrames.setter
    def keepFrames(self, value):
        if value < 0:
            raise ValueError("`keepFrames` must be a non-negative integer.")
        
        self._keepFrames = value
        oldFrames = self._frameStore
        oldStoreSize = len(self._frameStore)

        if oldStoreSize == self._keepFrames:
            # nothing to do, size is the same
            return

        # change the size of the frame store
        self._frameStore = collections.deque(maxlen=self._keepFrames)

        if oldStoreSize > self._keepFrames:
            logging.warning(
                "Reducing `keepFrames` from {} to {} will discard the oldest "
                "frames in the buffer.".format(oldStoreSize, self._keepFrames))

        # add back frames
        if oldStoreSize > 0:
            # copy the last `keepFrames` frames to the new store
            for i in range(oldStoreSize - self._keepFrames, oldStoreSize):
                self._frameStore.append(oldFrames[i])

    @property
    def recordingTime(self):
        """Current recording timestamp (`float`).

        This returns the timestamp of the last frame captured in the recording.

        This value increases monotonically from the last `record()` call. It
        will reset once `stop()` is called. This value is invalid outside
        `record()` and `stop()` calls.

        This is taken from the capture time of the most recent frame rather than
        from the number of frames captured, so that it still reports real
        elapsed time when the camera delivers below its nominal frame rate.

        """
        if self._lastFrame is None or self._tRecordingStart < 0:
            return 0.0

        return self._elapsedInRecording(self._lastFrame.absTime)

    @property
    def recordingBytes(self):
        """Current size of the recording in bytes (`int`).
        """
        if not self._isRecording:
            return 0

        return -1

    def _assertMediaPlayer(self):
        """Assert that we have a media player instance open.

        This will raise a `RuntimeError` if there is no player open. Use this
        function to ensure that a player is present before running subsequent
        code.
        """
        if self._capture is not None:
            return

        raise PlayerNotAvailableError('Media player not initialized.')
    
    @property
    def isReady(self):
        """`True` if the video and audio capture devices are in a ready state 
        (`bool`).

        When this is `True`, the audio and video streams are properly started.

        """
        return self._audioReady and self._videoReady

    def _resolveCaptureDevice(self):
        """Find or create the capture device this camera streams from.

        The capture device is what actually talks to the camera hardware; a
        `Camera` is one of possibly several clients of it. This works out which
        device the `device` value passed to the constructor refers to, reusing
        an already initialised device where one matches and creating one
        otherwise, then stores it as `_capture` and takes its info.

        This is also called by `open()` when the camera is being reopened after
        `close()`, which releases the device, so the lookup is repeated rather
        than done only once at construction.

        """
        device = self._deviceSpec['device']
        frameRate = self._deviceSpec['frameRate']
        frameSize = self._deviceSpec['frameSize']
        bufferSecs = self._deviceSpec['bufferSecs']
        cameraLib = self._cameraLib

        # interface class which talks to the camera using `cameraLib`, raises
        # if the library named is not one we have an interface for
        cameraDeviceClass = getCameraDeviceClass(cameraLib)

        # handle device
        self._capture = None
        if isinstance(device, BaseCameraDevice):
            # if given a device object, use it, whichever library it captures
            # with (`CameraDevice` names only the FFPyPlayer one, every backend
            # subclasses `BaseCameraDevice`)
            self._capture = device
        elif device is None:
            # if given None, get the first available device
            for devName, obj in DeviceManager.getInitialisedDevices(
                    cameraDeviceClass).items():
                self._capture = obj
                break
            # if there are none, set one up
            if self._capture is None:
                for profile in cameraDeviceClass.getAvailableDevices():
                    self._capture = DeviceManager.addDevice(**profile)
                    break
        elif isinstance(device, int):
            # if given an integer, treat it as an index into the available devices
            availableDevices = cameraDeviceClass.getAvailableDevices()
            if 0 <= device < len(availableDevices):
                profile = availableDevices[device]
                self._capture = DeviceManager.addDevice(**profile)
        elif isinstance(device, str):
            if DeviceManager.getDevice(device):
                self._capture = DeviceManager.getDevice(device)
            else:
                # get available devices
                availableDevices = cameraDeviceClass.getAvailableDevices()
                # if given a device name, try to find it
                for profile in availableDevices:
                    if profile['deviceName'] != device:
                        continue
                    paramsMatch = all([
                        profile.get(key) == value
                        for key, value in {
                            'deviceName': device,
                            'captureLib': cameraLib,
                            'frameRate': frameRate if frameRate is not None else True,  # get first
                            'frameSize': frameSize if frameSize is not None else True
                        }.items() if value is not None
                    ])
                    if not paramsMatch:
                        continue
                    
                    device = profile['device']
                    break

                # anything else, try to initialise a new device from params
                self._capture = cameraDeviceClass(
                    device=device,
                    captureLib=cameraLib,
                    frameRate=frameRate,
                    frameSize=frameSize,
                    bufferSecs=bufferSecs,
                    pixelFormat=None,  # use default pixel format
                    codecFormat=None,  # use default codec format
                    captureAPI=None  # use default capture API
                )
        else:
            # anything else, try to initialise a new device from params
            self._capture = cameraDeviceClass(
                device=device,
                frameRate=frameRate,
                frameSize=frameSize,
                bufferSecs=bufferSecs,
            )

        # None of the branches above found or created a device, so say which
        # camera couldn't be resolved rather than failing on `.info` below.
        if self._capture is None:
            knownDevices = [
                profile['deviceName']
                for profile in cameraDeviceClass.getAvailableDevices()]
            raise CameraNotFoundError(
                "Could not find a camera matching `device={}`. Cameras "
                "available through `{}` are: {}".format(
                    repr(device),
                    cameraLib,
                    ', '.join(repr(name) for name in knownDevices)
                    if knownDevices else '(none found)'))

        # Frames have to be converted and written by the library which captured
        # them. A device handed over, or found in DeviceManager by name, may
        # capture with a different one from this camera's, so go with the
        # device's; only worth a warning if a different one was asked for.
        deviceLib = self._capture.captureLib
        if deviceLib and deviceLib != self._cameraLib:
            logFunc = logging.warning \
                if self._cameraLibRequested is not None else logging.debug
            logFunc(
                "Camera device '{}' captures with '{}' rather than '{}', so "
                "reading it with '{}'.".format(
                    self._capture.name, deviceLib, self._cameraLib, deviceLib))
            self._cameraLib = deviceLib

        # get info from device
        self._cameraInfo = self._capture.info

        return self._capture

    def open(self):
        """Open the camera stream and begin decoding frames (if available).

        This function returns when the camera is ready to start getting
        frames.

        Call `record()` to start recording frames to memory. Captured frames
        came be saved to disk using `save()`.

        """
        if self._hasPlayer:
            raise RuntimeError('Cannot open `MediaPlayer`, already opened.')

        # Camera interface to use, these are hard coded but support for each is
        # provided by an extension.
        # desc = self._cameraInfo.description()

        # `close()` releases the capture device, so look it up again if this is
        # a reopen. Doing so here rather than holding on to the closed device
        # means a device shared through `DeviceManager` is picked up in
        # whatever state it is now in.
        if self._capture is None:
            self._resolveCaptureDevice()

        # The device may be one which an earlier client closed, so open it
        # before the movie file writer, which needs the frame size the device
        # only reports while open. Frames don't reach this client until it is
        # bound below, so none are missed by opening the writer after.
        if not self._capture.isOpen:
            self._capture.open()

        # CV mode never writes frames to disk, so opening a writer for it would
        # only create a temporary file and an encoder nothing ever reaches.
        if self._usageMode == CAMERA_MODE_VIDEO:
            self._openMovieFileWriter()

        # register this client with the camera device
        self._capture.bind(self)        
        self.setWin(self._win)  # set the window (if any)
        
        # open the mic when the camera opens
        if hasattr(self.mic, "open"):
            self.mic.open()  # should NOP if already open
            self.mic.bind(self)

        self._isStarted = True

    def _getTime(self):
        """Get the current time in seconds.

        This is a helper function to get the current time in seconds. It uses
        `time.monotonic()` to get a monotonic clock value that is not affected
        by system clock changes. This is useful for measuring elapsed time
        without being affected by system clock changes.

        Returns
        -------
        float
            Current time in seconds.

        """
        return time.monotonic()  # timebase of the stream

    def _whenToLocalTime(self, when):
        """Convert a `when` argument to a time on the camera's own clock.

        Parameters
        ----------
        when : float, `psychopy.visual.Window` or None
            Absolute time in seconds, on the clock `psychopy.clock.getTime()`
            reads. A window stands for its next flip, and `None` for now.

        Returns
        -------
        float
            The same moment on the clock `_getTime()` reads.

        """
        now = self._getTime()
        if when is None:
            return now
        if hasattr(when, 'getFutureFlipTime'):
            return now + when.getFutureFlipTime(clock='now')

        return now + float(when) - clock.getTime()

    def record(self, clearLastRecording=True, waitForStart=False, when=None):
        """Start recording frames.

        This function will start recording frames and audio (if available). The
        value of `lastFrame` will be updated as new frames arrive and the
        `frameCount` will increase. You can access image data for the most 
        recent frame to be captured using `lastFrame`.

        If this is called before `open()` the camera stream will be opened
        automatically. This is not recommended as it may incur a longer than
        expected delay in the recording start time.

        Warnings
        --------
        If a recording has been previously made without calling `save()` it will
        be discarded if `record()` is called again unless 
        `clearLastRecording=False`.

        Parameters
        ----------
        clearLastRecording : bool
            Clear the frame buffer before starting the recording. If `True`,
            the frame buffer will be cleared before starting the recording. If
            `False`, the frame buffer will be kept and new frames will be added
            to the buffer. Default is `True`. This is deprecated and will
            eventually be removed in a future version of PsychoPy. The recording 
            is always cleared when `record()` is called, so this parameter is
            ignored.
        waitForStart : bool
            Capture video only when the camera and microphone are ready. This 
            will result in a longer delay before the recording starts, but will
            ensure the microphone is actually recording valid samples. In some 
            cases this will result in a delay of up to 1 second before the
            recording starts.
        when : float, `psychopy.visual.Window` or None
            Time to start the recording, as an absolute time in seconds on the
            clock `psychopy.clock.getTime()` reads, the same as `when` for
            `Sound.play()`. If a `psychopy.visual.Window` is passed, recording
            starts at its next flip. If `None`, or a time which has already
            passed, recording starts immediately. This is useful for
            synchronizing the recording with other devices or events.

            Frames which arrive before the requested start time are not part
            of the recording. They are left out of `frameCount` and out of the
            saved file, and the recording clock (`recordingTime`) runs from the
            deferred start rather than from the call.

        """
        if self.isNotStarted:
            self.open()   # open the camera stream if we call record() first
            logging.warning(
                "Called `Camera.record()` before opening the camera stream, "
                "opening now. This is not recommended as it may incur a longer "
                "than expected delay in the recording start time."
            )
        
        if self._isRecordingUnstopped():
            logging.warning(
                "Called `Camera.record()` while already recording, stopping "
                "the previous recording first."
            )
            self.stop()

        # A previous recording which has been stopped may still be waiting on
        # the last of its frames. It is about to be discarded, so close it off
        # now rather than let them reach this one.
        if self._recordingRequested:
            self._finaliseRecordingStop()

        # clear previous frames
        if clearLastRecording:
            self._frameStore.clear()  # clear frames from last recording

        # self._capture._clearFrameStore()

        # reset per-recording counters and flags
        self._frameCount = 0
        self._tRecordingStart = -1.0
        self._tLastRecordedFrame = -1.0
        self._videoRecordingStarted = False
        self._audioReady = self._videoReady = False

        # Discard audio captured for any previous recording. A fresh list is
        # assigned rather than cleared in place because the microphone's own
        # thread appends to this one. That thread keeps writing to us between
        # recordings, so it is held off first, by moving the start out of
        # reach: clearing the last recording's stop time with its start still
        # in place would let in everything captured since then.
        self._tRecordingStartRequested = float('inf')
        self._recordingBuffer = []
        self._nRecordedFrames = 0
        self._tFirstAudioSample = -1.0
        self._tRecordingStopRequested = None

        # reset the last frame
        self._lastFrame = None
        self._frameNeedsUpload = False

        # Reopen the file writer if a previous recording closed it, otherwise
        # only the first recording of a session would be written to disk. This
        # is a no-op if the writer is already open.
        if self._usageMode == CAMERA_MODE_VIDEO:
            self._openMovieFileWriter()

        # start camera recording
        self._tRecordingStartRequested = self._whenToLocalTime(when)

        # start microphone recording
        if self._usageMode == CAMERA_MODE_VIDEO:
            if self.mic is not None:
                # The device works from the requested start above, since this
                # camera is bound to it as a client, but is told the same time
                # as an absolute one too.
                self.mic.record(when=clock.getTime() + (
                    self._tRecordingStartRequested - self._getTime()))
            else:
                self._audioReady = True  # no audio stream to wait on
        else:
            self._audioReady = True  # audio is not recorded in CV mode

        # `_isRecording` is set once a frame captured at or after the requested
        # start time arrives, see `_onNewFrames()`
        self._isRecording = False
        self._recordingRequested = True

        # mark that there's unsaved footage
        self._unsaved = True

        if waitForStart:
            self._waitForRecordingStart()

    def _waitForRecordingStart(self):
        """Block until both streams are recording, or until we give up waiting.

        Frames arrive on the camera's polling thread, so this just waits for the
        flags that thread sets. Returns either way; a camera which never reaches
        a ready state logs a warning rather than hanging the experiment.

        Returns
        -------
        bool
            `True` if the streams came up, `False` if we timed out waiting.

        """
        # a recording scheduled for the future cannot start before then, so
        # measure the timeout from the requested start rather than from now
        tTimeout = max(
            self._getTime(), self._tRecordingStartRequested) + self._startTimeout

        while not self.isReady:
            if self._getTime() > tTimeout:
                logging.warning(
                    "Timed out after {}s waiting for the camera and microphone "
                    "to start recording. Recording may be missing its first "
                    "frames or its audio track.".format(self._startTimeout))
                return False

            time.sleep(0.001)

        return True

    def start(self, waitForStart=True):
        """Start the camera stream.

        This will start the camera stream and begin decoding frames. If the
        camera is already started, this will do nothing. Use `record()` to start
        recording frames to memory.

        """
        return self.record(clearLastRecording=False, waitForStart=waitForStart)

    def stop(self, when=None):
        """Stop recording frames and audio (if available).

        The stop time applies to both tracks, so the video ends as close to
        the same moment as the audio as the camera's frame rate allows. The
        recording runs on until the first frame captured at or after the stop
        time, which is left out of it, so the footage ends within one frame
        interval of the requested time.

        This holds for an immediate stop too. Frames reach us a little after
        they are captured, so those captured just before the stop are still
        on their way when it is called, and they go into the recording as they
        arrive. `isRecording` goes `False` when this is called, and
        `isStopping` stays `True` until those frames are in. `save()` waits
        for them, so it can be called straight after this.

        For a stop scheduled for later, keep calling `update()` (or drawing a
        stimulus which polls the camera) until the stop time has passed. The
        recording closes itself off on the frame which crosses the stop time,
        and `update()` closes it off on the clock if the camera stops
        delivering frames first, so a camera nobody is polling will not stop
        when asked. Calling `save()` before then ends the recording early and
        warns.

        Calling this again once the recording has stopped does nothing: it
        stays stopped where it was.

        Parameters
        ----------
        when : float, `psychopy.visual.Window` or None
            Time to stop the recording, as an absolute time in seconds on the
            clock `psychopy.clock.getTime()` reads, the same as `when` for
            `record()`. If a `psychopy.visual.Window` is passed, recording
            stops at its next flip. If `None`, or a time which has already
            passed, recording stops immediately. This is useful for
            synchronizing the end of the recording with other devices or
            events.

        """
        # A recording which has already stopped stays stopped where it was.
        # Moving its stop time later would let in the frames, and the audio,
        # captured since then, which the recording was meant to leave out.
        previousStop = self._tRecordingStopRequested
        if previousStop is not None and previousStop <= self._getTime():
            return

        # stop the camera stream
        self._absVideoRecStopTime = self._whenToLocalTime(when)

        # Setting the stop time tells microphone backends which stream into our
        # buffer to stop adding to it, and gates the frames `_onNewFrames()`
        # takes in, so both tracks end at the same moment.
        self._tRecordingStopRequested = self._absVideoRecStopTime

        # Microphones which stream into their clients' buffers stop adding to
        # ours at the stop time set above, and are left running: stopping one
        # would cut off the samples still on their way to us, and any other
        # client of the device. Others record device-side, so are told to stop.
        if self.hasMic and not self._micStreamsToClients():
            # the microphone calls its scheduled stop time `stopTime`
            self.mic.stop(stopTime=self._absVideoRecStopTime)

        if not self._recordingRequested:
            # nothing is recording, so there are no frames to wait for
            self._finaliseRecordingStop()
            return

        # Either way the recording runs on until a frame captured at or after
        # the stop time comes through `_onNewFrames()`, which closes it off, so
        # that the video track ends alongside the audio track. For an immediate
        # stop that is no time at all, but frames captured before this call
        # are still on their way from the camera, and still belong in the
        # recording. `isRecording` goes `False` here all the same.
        if self._absVideoRecStopTime <= self._getTime():
            self._isRecording = False

    def _isRecordingUnstopped(self):
        """Whether a recording is under way which has not been asked to stop,
        or only at a time still to come (`bool`).
        """
        if not self._recordingRequested:
            return False

        stopTime = self._tRecordingStopRequested
        return stopTime is None or stopTime > self._getTime()

    def _waitForVideoTail(self):
        """Wait for the last frames of a stopped recording to arrive, then
        close it off.

        Frames reach us some time after they are captured, so those captured
        just before the stop time are still on their way when it comes. The
        recording is normally closed off by the first frame captured at or
        after the stop time, see `_onNewFrames()`. This polls the camera until
        that frame has arrived, or `_stopTimeout` seconds after the stop time if
        it never does.

        A stop which is not due yet is not waited for: the recording is closed
        off straight away, so whatever it holds so far is kept. This does
        nothing if no stop is pending.

        """
        stopTime = self._tRecordingStopRequested
        if not self._recordingRequested or stopTime is None:
            return

        if stopTime <= self._getTime():
            deadline = stopTime + self._stopTimeout
            while self._recordingRequested and self._getTime() < deadline:
                capture = self._capture
                if capture is not None and capture.isOpen:
                    capture._poll()
                time.sleep(0.001)

        # closed off already if the frame which crosses the stop time arrived
        self._finaliseRecordingStop()

    def _finaliseRecordingStop(self):
        """Close a recording off once its stop time has arrived.

        This ends the recording and closes the movie file writer, leaving the
        footage ready for `save()`. It is safe to call more than once, and on
        a camera which is not recording, so whichever of `_onNewFrames()`,
        `update()`, `save()`, `record()` or `close()` gets there first can
        finish the recording off.

        This runs on the polling thread as well as the main one, hence the
        lock. Recording is closed off before the writer goes away, so frames
        still in flight are dropped rather than written to a file which is
        about to be closed. Callers which can wait for the last frames use
        `_waitForVideoTail()` instead.

        """
        with self._movieWriterLock:
            self._recordingRequested = False
            self._videoRecordingStarted = False
            self._isRecording = False
            self._audioReady = self._videoReady = False

            self._closeMovieFileWriter()

    def _checkScheduledStop(self):
        """Finish a stop whose time has passed without a frame crossing it.

        A stop is normally completed by the frame which crosses it, so that
        the recording ends on real captured footage and keeps the frames
        captured before the stop which were still on their way from the
        camera. A camera which stops delivering frames before then would
        otherwise leave the recording open indefinitely, so this closes it off
        on the clock instead, once `_stopTimeout` seconds have passed since the
        stop time.

        """
        stopTime = self._tRecordingStopRequested

        if stopTime is None or not self._recordingRequested:
            return  # nothing scheduled, or already finished

        if self._getTime() >= stopTime + self._stopTimeout:
            self._finaliseRecordingStop()

    def close(self):
        """Close the camera.

        This will close the camera stream and free up any resources used by the
        device. If the camera is currently recording, this will stop the 
        recording, but will not discard any frames. You may still call `save()`
        to save the frames to disk.

        """
        # a recording which has been stopped keeps the frames captured before
        # its stop which are still on their way from the camera
        self._waitForVideoTail()

        self._recordingRequested = False
        self._videoRecordingStarted = False
        self._isRecording = False

        if self._capture is not None and self._capture.isOpen:
            self._capture.unbind(self)
            # Release the camera itself now that we are no longer using it.
            # This is a no-op while any other client is still bound to the same
            # stream, and `open()` reopens the device if it is needed again, so
            # a stream shared through DeviceManager survives one client leaving.
            self._capture.close()

        self._capture = None  # clear the capture object

        if self.mic is not None:
            self.mic.unbind(self)
            self.mic.close()

        self._closeMovieFileWriter()

        self._isStarted = False

    def _mergeAudioVideoTracks(self, videoTrackFile, audioTrackFile,
                               filename, writerOpts=None,
                               audioSampleRateHz=None):
        """Use FFMPEG to merge audio and video tracks into a single file.

        The audio track is expected to be lined up with the video track
        already, see `_alignAudioToVideo()`, so both are kept whole rather
        than the longer one being cut down to the shorter.

        Parameters
        ----------
        videoTrackFile : str
            Path to the video track file to merge.
        audioTrackFile : str
            Path to the audio track file to merge.
        filename : str
            Path to the output file to save the merged audio and video tracks.
        writerOpts : dict or None
            Options to pass to the movie writer. If `None`, default options
            will be used. This is useful for specifying the codec, bitrate,
            etc. for the output file.
        audioSampleRateHz : int or None
            Sample rate of the audio track. Below 48 kHz, the audio is
            resampled to 48 kHz as it is encoded, see below. If `None`, it is
            encoded at its own rate.

        Returns
        -------
        str or None
            Path to the output file with merged audio and video tracks, or
            `None` if they could not be merged. Why not is logged as an error,
            and the track files are left for the caller to save some other way.

        """
        # check if the output file already exists
        if os.path.exists(filename):
            logging.warning(
                "Output file `{}` already exists, it will be overwritten.".format(filename))
            os.remove(filename)

        # `addAudioToMovie()` copies the video stream across and transcodes the
        # audio to AAC, which encodes audio in blocks of 1024 samples. By
        # default the merge ends at the shorter of the two tracks, and in doing
        # so drops whole blocks from the end of the audio, which cut tens of
        # milliseconds off a 16 kHz track. The audio has already been cut to
        # the length of the video, so the merge is told to keep all of it
        # instead. The last block is then padded out with silence, which is
        # kept short by encoding at 48 kHz, where a block lasts 21 ms rather
        # than 64 ms at 16 kHz.
        ffmpegOpts = {
            'strict': 'experimental',  # allow experimental codecs
            'threads': 'auto',  # use all available threads
            'shortest': False}  # keep the whole of both tracks
        if audioSampleRateHz is not None and audioSampleRateHz < 48000:
            ffmpegOpts['ar'] = 48000
        if writerOpts is not None:
            ffmpegOpts.update(writerOpts)

        try:
            mt.addAudioToMovie(
                filename, videoTrackFile, audioTrackFile, useThreads=False,
                writerOpts=ffmpegOpts)
        except (OSError, RuntimeError) as err:
            # `OSError` covers a missing track or FFMPEG not being installed,
            # `RuntimeError` FFMPEG failing, with what it had to say about it
            logging.error(
                "Could not merge the audio and video tracks into `{}`: "
                "{}".format(filename, err))
            return None

        return filename
    
    def _isAudioRecording(self):
        """Whether the microphone has actually started capturing samples.

        Microphone backends split into two camps and report this differently.
        The built-in ones (`BaseMicrophoneDevice` subclasses) keep one
        always-running stream and write samples into the buffers of the
        clients bound to it, this camera among them. What their devices report
        is about the stream, not this recording: `ptb` reports itself as
        started whenever its stream runs, before the recording is due to start
        too, and `sounddevice` never reports itself as recording at all. So for
        these, the recording's first samples having reached us is the signal,
        just as the first frame of the recording is for the video. Others
        record on the device itself and say so through
        `isRecording`/`isStarted`.

        Returns
        -------
        bool
            `True` if audio is being captured for this recording.

        """
        if self.mic is None:
            return False

        # the device only writes samples from the requested start onwards
        if self._micStreamsToClients():
            # ask for any samples a device which needs polling (`ptb`) is
            # holding, rather than leave it to its own polling interval, which
            # can be longer than a few frames
            if self._nRecordedFrames == 0:
                self.mic._pollForSamples()

            return self._nRecordedFrames > 0

        # backends which record device-side report it directly
        return any(
            getattr(self.mic, attrName, False)
            for attrName in ('isRecording', 'isStarted'))

    def _micStreamsToClients(self):
        """Whether the microphone streams samples into the buffers of the
        clients bound to it, this camera among them, rather than recording
        device-side (`bool`). See `_isAudioRecording()`.
        """
        return isinstance(self.mic, BaseMicrophoneDevice)

    def _waitForAudioTail(self, timeout=0.5):
        """Wait for the microphone to deliver the samples captured up to the
        requested stop time.

        Samples reach this camera some time after they are captured, so the
        last of them are still on their way when the recording stops. Reading
        the buffer straight away would cut the end off the audio track.

        Parameters
        ----------
        timeout : float
            Longest to wait in seconds, once the stop time has passed.

        """
        tStop = self._tRecordingStopRequested
        if not self._micStreamsToClients() or tStop is None or \
                not np.isfinite(tStop):
            return

        if not self.mic.waitForSamples(tStop, timeout=timeout):
            logging.warning(
                "The microphone did not deliver all the audio up to the end of "
                "the recording, so the audio track may be cut short.")

    def _getRecordedAudio(self):
        """Get the audio captured during the last recording.

        Handles both of the microphone models described in
        `_isAudioRecording()`, so callers do not need to know which backend is
        in use.

        Returns
        -------
        AudioClip or None
            The audio track, or `None` if there is no microphone or nothing was
            captured.

        """
        if self.mic is None:
            return None

        # make sure the end of the recording has arrived before using it
        self._waitForAudioTail()

        # Backends which stream into their clients' buffers have left the
        # samples with us, so those are the recording. They are trimmed to the
        # requested start and stop as they are written, and are lined up with
        # the video track here.
        if self._recordingBuffer:
            self._mergeAudioFragments()
            samples = self._alignAudioToVideo(self._recordingBuffer[0])
            if not len(samples):
                return None

            return AudioClip(samples, sampleRateHz=self.mic.sampleRateHz)

        # otherwise the recording is held by the device itself
        try:
            recording = self.mic.getRecording()
        except Exception as err:
            logging.error(
                "Could not get the audio track from the microphone: "
                "{}".format(err))
            return None

        if recording is None:
            return None

        if isinstance(recording, AudioClip):
            return recording

        # some backends hand back a raw array of samples
        return AudioClip(
            np.asarray(recording), sampleRateHz=self.mic.sampleRateHz)

    def _alignAudioToVideo(self, samples):
        """Line the audio track up with the video track.

        Both tracks are placed at the start of the saved movie, but they do not
        begin at the same moment. The audio begins at the requested start time
        (or when the microphone's stream came up, if that was later) and the
        video on the first frame captured at or after it, up to a frame
        interval later. Left as they are, the sound would lead the picture by
        that much. So this drops the samples captured before the first frame,
        or puts silence in front if the audio began after it.

        It also drops any samples beyond the end of the video track, which is
        a frame interval after the last frame was captured. There are none
        unless the camera stopped delivering frames before the stop time. An
        audio track shorter than the video is left as it is.

        Parameters
        ----------
        samples : ndarray
            Samples of the audio track, one row per sample, as the microphone
            delivered them for this recording.

        Returns
        -------
        ndarray
            The samples which line up with the video track. These are the ones
            given, unchanged, if there is no video track or it is not known when
            the audio began.

        """
        tVideoStart = self._tRecordingStart
        tAudioStart = self._tFirstAudioSample
        if tVideoStart < 0 or tAudioStart < 0:
            return samples  # nothing to line the audio up with

        sampleRateHz = self.mic.sampleRateHz

        # how many samples into the audio the first frame was captured
        offset = round((tVideoStart - tAudioStart) * sampleRateHz)
        if offset >= 0:
            samples = samples[offset:]
        else:
            # the audio began after the first frame, so start it in silence
            silence = np.zeros(
                (-offset,) + samples.shape[1:], dtype=samples.dtype)
            samples = np.concatenate([silence, samples], axis=0)

        frameInterval = self.frameInterval
        if self._tLastRecordedFrame >= tVideoStart and frameInterval > 0:
            tVideoEnd = self._tLastRecordedFrame + frameInterval
            samples = samples[:round((tVideoEnd - tVideoStart) * sampleRateHz)]

        return samples

    def _mergeAudioFragments(self):
        """Merge audio fragments within the recording buffer.
        """
        if not self._recordingBuffer:
            return None

        # concatenate all audio frames into a single audio track
        # collapse recording buffer into a single array
        self._recordingBuffer = [
            np.concatenate(self._recordingBuffer, axis=0, dtype=np.float32)]
            
    def save(self, filename, useThreads=True, mergeAudio=True, writerOpts=None):
        """Save the last recording to file.

        This will write frames to `filename` acquired since the last call of 
        `record()` and subsequent `stop()`. If `record()` is called again before 
        `save()`, the previous recording will be deleted and lost.

        This is a slow operation and will block for some time depending on the 
        length of the video. This can be sped up by setting `useThreads=True` if
        supported.

        Parameters
        ----------
        filename : str
            File to save the resulting video to, should include the extension.
        useThreads : bool
            Use threading where possible to speed up the saving process.
        mergeAudio : bool
            Merge the audio track from the microphone with the video into a 
            single file if `True`. If `False`, the audio track will be saved
            to a separate file with the same name as `filename`, but with a
            `.wav` extension. This is useful if you want to process the audio
            track separately, or merge it with the video later on as the process
            is computationally expensive and memory consuming. If the tracks
            can't be merged, the reason is logged and they are saved as if
            `mergeAudio=False`. Default is `True`.
        writerOpts : dict or None
            Options to pass to the movie writer. If `None`, default options
            will be used.

        Returns
        -------
        str or None
            Path to the saved video, or `None` if nothing was saved: either
            there was no unsaved recording, or no video frames were captured
            during it (which is logged as an error, and any audio track saved
            to a `.wav` file named after `filename`).

        """
        # stop if still recording
        if self._isRecordingUnstopped():
            self.stop()
            logging.warning(
                "Called `Camera.save()` while recording, stopping the "
                "recording first."
            )

        # a stopped recording may still be taking in the frames captured before
        # its stop, so let them arrive before the file is finished off
        self._waitForVideoTail()
        
        # if there's nothing to unsaved, do nothing
        if not self._unsaved:
            return

        if self._usageMode != CAMERA_MODE_VIDEO:
            # Frames are handed to the experiment in CV mode rather than
            # written to a file, so there is no video track to save. Keep the
            # footage marked unsaved, since nothing has been written out.
            logging.warning(
                "Called `Camera.save()` on a camera opened in '{}' usage mode, "
                "which does not record video to disk. Nothing was saved to "
                "`{}`. Use `usageMode='{}'` if you want a recording of the "
                "stream.".format(self._usageMode, filename, CAMERA_MODE_VIDEO))
            return

        # Finish the recording off before it is read back. The writer is
        # dropped rather than only closed, so that a later `record()` opens a
        # new one writing to a new temporary file, since this one is removed
        # below.
        self._closeMovieFileWriter()

        # check if we have a temp movie file
        videoTrackFile = self._tempVideoFile

        tStart = time.time()  # start time for the operation
        # this is `None` if there is no microphone or nothing was captured, and
        # has already had any pre-recording samples trimmed off it
        audioTrack = self._getRecordedAudio()

        # No frames may have reached the recording, if the camera stopped
        # streaming before it started for instance, and some writers don't
        # create their file until the first frame arrives. There is no video to
        # save then, so say so rather than fail on the missing track, and keep
        # whatever audio there is.
        hasVideo = self._frameCount > 0 and videoTrackFile is not None and \
            os.path.isfile(videoTrackFile)

        savedFile = None
        if not hasVideo:
            logging.error(
                "No video frames were captured during the recording, so no "
                "video was saved to `{}`.".format(filename))
            if audioTrack is not None:
                self._saveAudioTrackFor(audioTrack, filename)
        else:
            merged = False
            if audioTrack is not None and mergeAudio:
                logging.debug("Merging audio track with video track...")
                # save it to a temp file
                import tempfile
                tempAudioFile = tempfile.NamedTemporaryFile(
                    suffix='.wav', delete=False)
                audioTrackFile = tempAudioFile.name
                tempAudioFile.close()  # close the file so we can use it later
                try:
                    audioTrack.save(audioTrackFile)
                    # merge audio and video tracks using FFMPEG
                    merged = self._mergeAudioVideoTracks(
                        videoTrackFile,
                        audioTrackFile,
                        filename,
                        writerOpts=writerOpts,
                        audioSampleRateHz=audioTrack.sampleRateHz) is not None
                finally:
                    os.remove(audioTrackFile)  # remove the temp file

                if not merged:
                    # the reason has been logged, don't lose the recording too
                    logging.warning(
                        "Saving the video and audio tracks of the recording to "
                        "separate files instead.")

            if not merged:
                # just copy the video from the temp file to the final file, with
                # the audio (if any) saved alongside it
                import shutil
                shutil.copyfile(videoTrackFile, filename)
                if audioTrack is not None:
                    self._saveAudioTrackFor(audioTrack, filename)

            logging.info(
                "Saved recorded video to `{}` (took {:.6f} seconds)".format(
                    filename, time.time() - tStart))
            savedFile = filename

        if videoTrackFile is not None and os.path.isfile(videoTrackFile):
            os.remove(videoTrackFile)  # remove the temp file

        self._frameStore.clear()  # clear the frame store
        # mark that there's no longer unsaved footage, since what could be
        # saved has been
        self._unsaved = False

        self._lastVideoFile = savedFile  # store the last video file saved

        return self._lastVideoFile

    def _saveAudioTrackFor(self, audioTrack, filename):
        """Save a recording's audio track to its own file beside its video.

        Parameters
        ----------
        audioTrack : AudioClip
            Audio track of the recording.
        filename : str
            File the recording's video is (or would have been) saved to. The
            audio is saved under the same name, with a `.wav` extension.

        Returns
        -------
        str
            Path to the saved audio file.

        """
        tAudioStart = time.time()  # start time for audio saving
        audioTrackFile = os.path.splitext(filename)[0] + '.wav'
        audioTrack.save(audioTrackFile)

        logging.info(
            "Saved recorded audio track to `{}` (took {:.6f} seconds)".format(
                audioTrackFile, time.time() - tAudioStart))

        return audioTrackFile

    def _upload(self):
        """Upload video file to an online repository. Not implemented locally,
        needed for auto translate to JS.
        """
        pass  # NOP

    def _download(self):
        """Download video file to an online repository. Not implemented locally,
        needed for auto translate to JS.
        """
        pass  # NOP

    @property
    def lastClip(self):
        """File path to the last recording (`str` or `None`).

        This value is only valid if a previous recording has been saved
        successfully (`save()` was called), otherwise it will be set to `None`.

        """
        return self.getLastClip()

    def getLastClip(self):
        """File path to the last saved recording.

        This value is only valid if a previous recording has been saved to disk
        (`save()` was called).

        Returns
        -------
        str or None
            Path to the file the most recent call to `save()` created. Returns
            `None` if no file is ready.

        """
        return self._lastVideoFile 

    @property
    def lastFrame(self):
        """Most recent frame pulled from the camera (`VideoFrame`) since the
        last call of `getVideoFrame`.
        """
        return self._lastFrame
    
    @property
    def frameCount(self):
        """Total number of frames captured in the current recording (`int`).

        This is the total number of frames captured since the last call to
        `record()`. This value is reset when `record()` is called again.

        """
        return self._frameCount

    @property
    def hasMic(self):
        """`True` if the camera has a microphone attached (`bool`).

        This is `True` if the camera has a microphone attached and is ready to
        record audio. If the camera does not have a microphone, this will be
        `False`.

        """
        return self.mic is not None

    def _convertFrameToRGB(self, frame):
        """Convert a frame from the capture library in use to RGB format.

        Parameters
        ----------
        frame : Any
            Frame to convert, as handed over by the camera interface.

        Returns
        -------
        object
            The frame in RGB format. Whatever the capture library, the returned
            object exposes `to_memoryview()`, `get_size()` and
            `get_pixel_format()`, so callers do not need to know which backend
            produced it.

        """
        if self._cameraLib == CAMERA_LIB_FFPYPLAYER:
            return self._convertFrameToRGBFFPyPlayer(frame)
        elif self._cameraLib == CAMERA_LIB_PYAV:
            return self._convertFrameToRGBPyAV(frame)
        elif self._cameraLib == CAMERA_LIB_OPENCV:
            return self._convertFrameToRGBOpenCV(frame)

        raise ValueError(
            "Cannot convert frames captured with '{}', expected one of "
            "`'ffpyplayer'`, `'pyav'` or `'opencv'`.".format(self._cameraLib))

    def _convertFrameToRGBPyAV(self, frame):
        """Convert a PyAV frame to RGB format.

        Frames coming off `PyAVCameraDevice` have already been converted on the
        capture thread, so this is usually a no-op. It is still needed for
        frames obtained from PyAV directly, which are handed over in whatever
        format the camera is streaming in.

        Parameters
        ----------
        frame : av.VideoFrame or _RGBFrameAdapter
            The frame to convert. If already an `_RGBFrameAdapter` (i.e.
            previously converted), it is returned unchanged.

        Returns
        -------
        _RGBFrameAdapter
            The converted frame, wrapped to present an `ffpyplayer`-like
            interface to downstream code.

        """
        if isinstance(frame, _RGBFrameAdapter):
            return frame  # already converted

        if self._swsContext is None:
            from av.video.reformatter import VideoReformatter
            self._swsContext = VideoReformatter()

        return _RGBFrameAdapter(
            self._swsContext.reformat(frame, format='rgb24').to_ndarray())

    def _convertFrameToRGBOpenCV(self, frame):
        """Convert an OpenCV frame to RGB format.

        Frames coming off `OpenCVCameraDevice` have already been converted on
        the capture thread, so this is usually a no-op. It is still needed for
        frames obtained from OpenCV directly, which are handed over as BGR
        arrays.

        Parameters
        ----------
        frame : numpy.ndarray or _RGBFrameAdapter
            The frame to convert. If already an `_RGBFrameAdapter` (i.e.
            previously converted), it is returned unchanged.

        Returns
        -------
        _RGBFrameAdapter
            The converted frame, wrapped to present an `ffpyplayer`-like
            interface to downstream code.

        """
        if isinstance(frame, _RGBFrameAdapter):
            return frame  # already converted

        import cv2

        return _RGBFrameAdapter(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))

    def _convertFrameToRGBFFPyPlayer(self, frame):
        """Convert a frame to RGB format.

        This function converts a frame to RGB format. The frame is returned as
        a Numpy array. The resulting array will be in the correct format to
        upload to OpenGL as a texture.

        Parameters
        ----------
        frame : FFPyPlayer frame
            The frame to convert.

        Returns
        -------
        ffpyplayer.pic.Image
            The converted frame in RGB format.

        """
        from ffpyplayer.pic import SWScale

        srcPixFmt = frame.get_pixel_format()
        if srcPixFmt == 'rgb24':  # already converted
            return frame

        frameWidth, frameHeight = frame.get_size()

        # Rebuild the scaling context only when the frame format or size
        # changes; creating one per frame costs far more than the conversion.
        contextKey = (frameWidth, frameHeight, srcPixFmt)
        if self._swsContext is None or self._swsContextKey != contextKey:
            self._swsContext = SWScale(
                frameWidth, frameHeight, srcPixFmt, ofmt='rgb24')
            self._swsContextKey = contextKey

        return self._swsContext.scale(frame)
    
    def _onNewFrames(self, frames):
        """Callback for when new frames are available from the camera.

        This is called by the camera stream when new frames are available. It
        will update the frame store and last frame, and transfer the frames to
        the GPU if a window is set.

        Parameters
        ----------
        frames : list of tuple
            Frames from the camera interface, each a tuple of the frame data,
            its index in the stream, the presentation timestamp the camera
            reported, and the time it was captured on the local clock.

        """
        # iterate over frames and add them to the frame store
        if not frames:
            return  # no frames to process

        # CV mode has nothing to write to disk and no audio track to line up
        # with, so a frame is useful the moment it arrives rather than only
        # within a recording. Keeping such frames is what lets the live view
        # work without calling `record()` first, whether that is an `ImageStim`
        # showing the stream or code pulling frames to process. Video mode
        # keeps waiting for `record()`, since a frame outside the recording
        # interval has no file to go to.
        liveView = self._usageMode == CAMERA_MODE_CV

        if not self._recordingRequested and not liveView:
            return  # not recording, nothing to do with these

        # A stop ends the recording on the first frame captured at or after its
        # time, so that the video track runs up to the same moment as the audio
        # track, and keeps the frames captured before it which arrive after
        # `stop()` was called. `None` means no stop has been asked for.
        stopTime = self._tRecordingStopRequested
        reachedScheduledStop = False

        for colorData, frameIndex, pts, absTime in frames:
            # Whether this frame belongs to a recording, as opposed to one only
            # passing through for the live view. Frames captured before the
            # recording was asked to start, or at or after a scheduled stop,
            # are not part of it.
            inRecording = (self._recordingRequested and
                           absTime >= self._tRecordingStartRequested)

            if self._recordingRequested and stopTime is not None and \
                    absTime >= stopTime:
                # The recording ends just before this frame, which goes on to
                # the live view (if any) but not into the recording. Frames
                # arrive in the order they were captured, so all those from
                # before the stop are in. This holds for a recording stopped
                # before it was due to start too, which this closes off.
                inRecording = False
                reachedScheduledStop = True

            if not inRecording and not liveView:
                continue

            if inRecording and not self._videoRecordingStarted:
                # This is the first frame at or after the requested start time,
                # so the video recording begins here. The flag is set from this
                # side rather than in `record()` because the camera may not
                # reach the requested start time until some frames later.
                self._videoRecordingStarted = True
                # unless the recording has already been asked to stop, and this
                # frame is one of those captured before then, see `stop()`
                self._isRecording = stopTime is None or \
                    stopTime > self._getTime()
                self._videoReady = True
                self._tRecordingStart = absTime
                logging.debug(
                    "Recording started on frame {} of the stream (requested "
                    "{:.6f}, started {:.6f})".format(
                        frameIndex, self._tRecordingStartRequested, absTime))

            # the microphone is started alongside the camera, but takes its own
            # time to come up, so keep checking until it reports it is running
            if inRecording and not self._audioReady and self.hasMic:
                self._audioReady = self._isAudioRecording()

            # if camera is in CV mode, convert the frame to RGB by default
            # otherwise frames are converted only when needed
            if self._usageMode == CAMERA_MODE_CV:
                colorData = self._convertFrameToRGB(colorData)
            elif inRecording:
                # if we are recording video, pass the frame to the movie writer
                self._submitFrameToFile(
                    (colorData, frameIndex, pts, absTime))
                self._tLastRecordedFrame = absTime

            # add the frame to the frame store
            cameraFrame = CameraFrame(
                colorData, 
                pts, 
                absTime, 
                captureLib=self._cameraLib)
            self._frameStore.append(cameraFrame)
            self._lastFrame = cameraFrame  # most recent frame, for display
            self._frameNeedsUpload = True  # and it has yet to reach the GPU

            if inRecording:
                # `frameCount` counts the current recording, so frames shown
                # only in the live view are left out of it
                self._frameCount += 1  # increment the frame count

        # The footage now runs up to the scheduled stop, so close the recording
        # off. This happens after the loop so that any remaining frames in this
        # batch still reach the live view.
        if reachedScheduledStop:
            self._finaliseRecordingStop()

    def update(self):
        """Acquire the newest data from the camera and audio streams.

        This must be called periodically to ensure that stream buffers are 
        flushed before they overflow to prevent data loss. Furthermore, 
        calling this too infrequently may result also result in more frames 
        needing to be processed at once, which may result in performance issues.

        Returns
        -------
        int
            Number of frames captured since the last call to this method. This
            will be `0` if no new frames were captured since the last call, 
            indicating that the poll function is getting called too 
            frequently or that the camera is not producing new frames (i.e.
            paused or closed). If `-1` is returned, it indicates that the
            either or both the camera and microphone are not in a ready state 
            albiet both interfaces are open. This can happen if `update()` is
            called very shortly after `record()`.

        """
        # Nothing to poll before `open()` or after `close()`, which clears the
        # capture object. This is not an error: a stimulus handed this camera
        # as its image goes on drawing after the camera is closed, and the
        # texture already uploaded stays valid, so it simply keeps showing the
        # last frame instead of raising.
        if self._capture is None or not self._capture.isOpen:
            return

        # force the device interface to poll to ensure most recent frame
        self._capture._poll()
        # Frames retrieved by that poll have been handled by now, so a stop
        # scheduled for a time which has since passed can be closed off. Does
        # nothing unless a stop is pending and its moment has come.
        self._checkScheduledStop()
        # transfer most recent frames to the GPU if we have a window
        self._pixelTransfer()

    def poll(self):
        """Poll the camera for new frames.
        
        Alias for `update()`.
        """
        return self.update()

    def getVideoFrames(self):
        """Get the most recent frame from the stream (if available).

        Returns
        -------
        list of tuple
            List of recent video frames. This will return a list of frame images 
            as numpy arrays, their presentation timestamp in the recording, and 
            the absolute stream time in seconds. Frames will be converted
            to RGB format if they are not already. The number of frames returned
            will be limited by the `keepFrames` parameter set when creating the
            camera object. If no frames are available, an empty list will be
            returned.

        """
        self.update()
        recentFrames = [
            self._convertFrameToRGB(frame.colorData) for frame in self._frameStore]

        return recentFrames
    
    def getRecentVideoFrame(self):
        """Get the most recent video frame from the camera.

        Returns
        -------
        CameraFrame or None
            Most recent video frame. Returns `None` if no frame was available,
            or we timed out.

        """
        self.update()

        return self._lastFrame
    
    # --------------------------------------------------------------------------
    # Audio track
    #

    def getAudioTrack(self):
        """Get the audio track data.

        Returns
        -------
        AudioClip or None
            Audio track data from the microphone if available, or `None` if
            no microphone is set or no audio was recorded.

        """
        return self._getRecordedAudio()
    
    # --------------------------------------------------------------------------
    # Video rendering
    #
    # These methods are used to render live video frames to a window. If a 
    # window is set, this class will automatically create the necessary
    # OpenGL texture buffers and transfers the most recent video frame to the
    # GPU when `update` is called. The `ImageStim` class can access these 
    # buffers for rendering by setting this class as the `image`.
    #

    @property
    def win(self):
        """Window to render the video frames to (`psychopy.visual.Window` or
        `None`).

        If `None`, no rendering will be done and the video frames will not be
        displayed. If a window is set, the video frames will be rendered to the
        window using OpenGL textures.

        """
        return self._win
    
    @win.setter
    def win(self, value):
        """Set the window to render the video frames to.

        This will set the window to render the video frames to. If the window
        is not `None`, it will automatically create OpenGL texture buffers for
        rendering the video frames. If the window is `None`, no rendering will
        be done and the video frames will not be displayed.

        Parameters
        ----------
        value : psychopy.visual.Window or None
            Window to render the video frames to. If `None`, no rendering will
            be done and the video frames will not be displayed.

        """
        self.setWin(value)

    def setWin(self, win):
        """Set the window to render the video frames to.

        Parameters
        ----------
        win : psychopy.visual.Window
            Window to render the video frames to. If `None`, no rendering will
            be done and the video frames will not be displayed.

        """
        self._win = win

        if self._capture is None or not self._capture.isOpen:
            return  # nothing to do if we don't have a player

        # if we have a window, setup texture buffers for displaying
        if self._win is not None:
            self._setupTextureBuffers()
            return
        
        # if we don't have a window, free any texture buffers
        self._freeTextureBuffers()  # free any existing buffers

    @property
    def interpolate(self):
        """Whether the video texture should be filtered using linear or nearest
        neighbor interpolation (`bool`).

        If `True`, the video texture will be filtered using linear interpolation.
        If `False`, the video texture will be filtered using nearest neighbor
        interpolation (pass-through). Default is `True`.

        """
        return self._interpolate
    
    @interpolate.setter
    def interpolate(self, value):
        """Set whether the video texture should be filtered using linear or 
        nearest neighbor interpolation.

        Parameters
        ----------
        value : bool
            If `True`, the video texture will be filtered using linear
            interpolation. If `False`, the video texture will be filtered using
            nearest neighbor interpolation (pass-through). Default is `True`.

        """
        self.setTextureFilter(value)

    def setTextureFilter(self, smooth=True):
        """Set whether the video texture should be filtered using linear or 
        nearest neighbor interpolation.

        Parameters
        ----------
        smooth : bool
            If `True`, the video texture will be filtered using linear
            interpolation. If `False`, the video texture will be filtered using
            nearest neighbor interpolation (pass-through.) Default is `True`.

        """
        self._interpolate = bool(smooth)
        self._texFilterNeedsUpdate = True  # flag to update texture filtering

    def _freeTextureBuffers(self):
        """Free any texture buffers used by the camera.

        This is used to free up any texture buffers used by the camera. This
        is called when the camera is closed or when the window is closed.
        """
        import psychopy.tools.opengl as GL

        try:
            # delete buffers and textures if previously created
            if self._pixbuffId is not None and self._pixbuffId.value > 0:
                GL.glDeleteBuffers(1, self._pixbuffId)
            # delete the old texture if present
            if self._textureId is not None and self._textureId.value > 0:
                GL.glDeleteTextures(1, self._textureId)
        except (TypeError, AttributeError):
            pass
        
        # clear the IDs
        self._pixbuffId = GL.GLuint(0)
        self._textureId = GL.GLuint(0)

        # nothing is allocated to upload into any more
        self._texBufferSizeBytes = None
        self._texWidth = self._texHeight = 0
        self._frameNeedsUpload = False

    def _setupTextureBuffers(self):
        """Setup texture buffers for the camera.

        This allocates OpenGL texture buffers for video frames to be written
        to which then can be rendered to the screen. This is only called if the
        camera is opened and a window is set.

        """
        if self.win is None:
            return 

        self._freeTextureBuffers()  # free any existing buffers

        import psychopy.tools.opengl as GL

        # Get the size of the camera frame and compute the buffer size. Both
        # are cached so that `_pixelTransfer` works from the dimensions the
        # texture was actually allocated with.
        vidWidth, vidHeight = self.frameSize
        self._texWidth, self._texHeight = vidWidth, vidHeight
        nBufferBytes = self._texBufferSizeBytes = (
            vidWidth * vidHeight * 3)

        # Create the pixel buffer object which will serve as the texture memory
        # store. Pixel data will be copied to this buffer each frame.
        GL.glGenBuffers(1, ctypes.byref(self._pixbuffId))
        GL.glBindBuffer(GL.GL_PIXEL_UNPACK_BUFFER, self._pixbuffId)
        GL.glBufferData(
            GL.GL_PIXEL_UNPACK_BUFFER,
            nBufferBytes * ctypes.sizeof(GL.GLubyte),
            None,
            GL.GL_STREAM_DRAW)  # one-way app -> GL
        GL.glBindBuffer(GL.GL_PIXEL_UNPACK_BUFFER, 0)

        # Create a texture which will hold the data streamed to the pixel
        # buffer. Only one texture needs to be allocated.
        GL.glEnable(GL.GL_TEXTURE_2D)
        GL.glGenTextures(1, ctypes.byref(self._textureId))
        GL.glBindTexture(GL.GL_TEXTURE_2D, self._textureId)
        GL.glTexImage2D(
            GL.GL_TEXTURE_2D,
            0,
            GL.GL_RGB8,
            vidWidth, vidHeight,  # frame dims in pixels
            0,
            GL.GL_RGB,
            GL.GL_UNSIGNED_BYTE,
            None)

        # setup texture filtering
        self._updateTexFilter()

        GL.glTexParameteri(
            GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
        GL.glTexParameteri(
            GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
        GL.glDisable(GL.GL_TEXTURE_2D)

        GL.glFlush()  # make sure all buffers are ready

        # The texture just allocated is empty, so whatever frame is in hand has
        # to be uploaded into it again. Without this, reattaching a window to a
        # camera which is not producing frames would leave a blank texture where
        # the last frame captured should still be showing.
        self._frameNeedsUpload = True

    def _updateTexFilter(self):
        """Apply the texture filtering mode for the `interpolate` setting.

        The video texture must be bound before calling this.

        """
        import psychopy.tools.opengl as GL

        if self._interpolate:
            texFilter = GL.GL_LINEAR
        else:
            texFilter = GL.GL_NEAREST

        GL.glTexParameteri(
            GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, texFilter)
        GL.glTexParameteri(
            GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, texFilter)

        self._texFilterNeedsUpdate = False

    def _pixelTransfer(self):
        """Copy pixel data from most recent video frame to texture.

        This is called when a new frame is available. The pixel data is copied
        from the video frame to the texture store on the GPU.

        """
        if self.win is None:
            return  # no window to render to

        if self._lastFrame is None:
            return  # no frame to upload

        import psychopy.tools.opengl as GL

        if self._texBufferSizeBytes is None or self._textureId is None or \
                self._textureId.value == 0:
            return  # no texture buffers allocated to upload into

        if not self._frameNeedsUpload:
            # The frame already on the GPU is the one to show. This is the
            # common case whenever the window refreshes faster than the camera
            # produces frames (e.g. a 30 FPS camera in a 60 Hz window), where
            # re-uploading would burn a whole-frame copy and a texture transfer
            # per call to no effect. A change to `interpolate` since the last
            # transfer still needs applying to the texture already up there.
            if self._texFilterNeedsUpdate:
                GL.glBindTexture(GL.GL_TEXTURE_2D, self._textureId)
                self._updateTexFilter()
                GL.glBindTexture(GL.GL_TEXTURE_2D, 0)

            return

        # frame size and buffer size are cached by `_setupTextureBuffers`
        vidWidth, vidHeight = self._texWidth, self._texHeight
        nBufferBytes = self._texBufferSizeBytes

        # Make sure the frame is in RGB before uploading it, since the camera
        # hands frames over in whatever format it is streaming in. The result is
        # stored back on the frame so that redisplaying it costs nothing. This
        # is done before the pixel buffer is mapped, as the conversion can be a
        # whole-frame colour transform and holding a mapping open across it only
        # gives the driver more to stall on.
        colorData = self._lastFrame.colorData = self._convertFrameToRGB(
            self._lastFrame.colorData)

        # map the video frame to a memoryview
        # suggested by Alex Forrence (aforren1) originally in PR #6439
        videoBuffer = colorData.to_memoryview()[0].memview
        videoFrameArray = np.frombuffer(videoBuffer, dtype=np.uint8)

        if videoFrameArray.nbytes < nBufferBytes:
            # Guards against uploading a frame which does not fill the buffers
            # allocated for it, which would read past the end of it. This can
            # happen if the device renegotiates its frame size mid-stream.
            logging.error(
                "Camera frame is smaller than the texture buffer allocated for "
                "it, skipping the pixel transfer.")
            self._frameNeedsUpload = False
            return

        # bind pixel unpack buffer
        GL.glBindBuffer(GL.GL_PIXEL_UNPACK_BUFFER, self._pixbuffId)

        # Free last storage buffer before mapping and writing new frame
        # data. This allows the GPU to process the extant buffer in VRAM
        # uploaded last cycle without being stalled by the CPU accessing it.
        GL.glBufferData(
            GL.GL_PIXEL_UNPACK_BUFFER,
            nBufferBytes * ctypes.sizeof(GL.GLubyte),
            None,
            GL.GL_STREAM_DRAW)

        # Map the buffer to client memory, `GL_WRITE_ONLY` to tell the
        # driver to optimize for a one-way write operation if it can.
        bufferPtr = GL.glMapBuffer(
            GL.GL_PIXEL_UNPACK_BUFFER,
            GL.GL_WRITE_ONLY)

        if not bufferPtr:
            # The driver refused the mapping, which can happen if the context
            # has been lost. Copying to the null pointer handed back in that
            # case would take the whole process down.
            GL.glBindBuffer(GL.GL_PIXEL_UNPACK_BUFFER, 0)
            logging.error(
                "Failed to map the pixel buffer for the camera video texture, "
                "skipping the pixel transfer.")
            return

        # copy the frame data to the buffer
        ctypes.memmove(bufferPtr,
            videoFrameArray.ctypes.data,
            nBufferBytes)

        # Very important that we unmap the buffer data after copying, but
        # keep the buffer bound for setting the texture.
        GL.glUnmapBuffer(GL.GL_PIXEL_UNPACK_BUFFER)

        # Bind the texture in OpenGL. Note that `GL_TEXTURE_2D` does not need
        # enabling for this; the enable bit only gates fixed-function drawing,
        # which whichever stimulus displays this texture sets up for itself.
        GL.glActiveTexture(GL.GL_TEXTURE0)
        GL.glBindTexture(GL.GL_TEXTURE_2D, self._textureId)

        # Rows here are tightly packed, so the default unpack alignment of 4
        # has to be overridden. Left alone, it skews the image for any frame
        # width where `width * 3` is not a multiple of it.
        GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, 1)

        # copy the PBO to the texture (blocks on AMD for some reason)
        GL.glTexSubImage2D(
            GL.GL_TEXTURE_2D, 0, 0, 0,
            vidWidth, vidHeight,
            GL.GL_RGB,
            GL.GL_UNSIGNED_BYTE,
            0)  # point to the presently bound buffer

        # update texture filtering only if needed
        if self._texFilterNeedsUpdate:
            self._updateTexFilter()

        # important to unbind the PBO
        GL.glBindBuffer(GL.GL_PIXEL_UNPACK_BUFFER, 0)
        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)

        self._frameNeedsUpload = False  # texture now matches `_lastFrame`

    @property
    def colorTexture(self):
        """OpenGL texture ID for the most recent video frame (`int` or `None`).

        This is the OpenGL texture ID that can be used to render the most
        recent video frame to a window. If no window is set, this will be `None`.
        """
        if self._textureId is None or self._textureId.value <= 0:
            return None
        
        return self._textureId

    @property
    def colorTextureSizeBytes(self):
        """Size of the texture buffer used for rendering video frames 
        (`int` or `None`).

        This returns the size of the texture buffer in bytes used for rendering
        video frames. This is only valid if the camera is opened.

        """
        if self._cameraInfo is None:
            return None

        return self._texBufferSizeBytes
    
    # --------------------------------------------------------------------------
    # Movie file writer methods
    #
    # Frames are encoded and written to disk by a `MovieWriter`, which the
    # camera opens for whichever encoder library it was asked for. These
    # methods look after that writer; they are not exposed to the user
    # directly.
    #

    def _elapsedInRecording(self, absTime):
        """Get how far into the current recording a frame was captured.

        Parameters
        ----------
        absTime : float
            Time the frame was captured, on the local monotonic clock.

        Returns
        -------
        float
            Seconds from the start of the recording, never negative.

        """
        if self._tRecordingStart < 0:  # no frame has started the recording yet
            return 0.0

        return max(0.0, absTime - self._tRecordingStart)

    def _openMovieFileWriter(self, encoderLib=None, encoderOpts=None):
        """Open a movie file writer to save frames to disk.

        This will open a movie file writer to save frames to disk. The frames
        will be saved to a temporary file and then merged with the audio 
        track (if available) when `save()` is called.

        Parameters
        ----------
        encoderLib : str or None
            Encoder library to use for saving the video. This can be
            `'ffpyplayer'`, `'pyav'` or `'opencv'`. If `None`, the same library
            that was used to open the camera stream. Default is `None`.
        encoderOpts : dict or None
            Options to pass to the encoder. This is a dictionary of options
            specific to the encoder library being used. See the `MovieWriter`
            subclass for that library for the options it understands.

        Returns
        -------
        str
            Path to the temporary file that will be used to save the video. The
            file will be deleted when the movie file writer is closed or when
            `save()` is called.

        """
        with self._movieWriterLock:
            return self._openMovieFileWriterLocked(encoderLib, encoderOpts)

    def _openMovieFileWriterLocked(self, encoderLib=None, encoderOpts=None):
        """Body of `_openMovieFileWriter()`, called with the writer lock held.
        """
        if self._movieWriter is not None:
            return self._tempVideoFile  # already open, return temp file
        
        if encoderLib is None:
            encoderLib = self._cameraLib
        logging.debug(
            "Using encoder library '{}' to save video.".format(encoderLib))

        # Which writer to open. This is looked up before anything is created,
        # so that an unsupported library is rejected before it leaves a
        # temporary file behind.
        writerCls = getMovieWriterClass(encoderLib)

        # check if we have a temporary file to write to
        import tempfile
        # create a temporary file to write the video to
        tempVideoFile = tempfile.NamedTemporaryFile(
            suffix='.mp4', delete=True)
        self._tempVideoFile = tempVideoFile.name
        tempVideoFile.close()
        
        logging.debug("Using temporary file '{}' for video.".format(self._tempVideoFile))  

        # The writer is only stored once it is open, since a writer which threw
        # on the way up has nothing to submit frames to or close. Frames are
        # converted to RGB by the camera, as only it knows which library
        # captured them; writers which cannot encode the capture library's
        # frames directly use this to get at them.
        try:
            movieWriter = writerCls(
                self._tempVideoFile,
                frameSize=self.frameSize,
                frameRate=self._capture.frameRate,
                encoderOpts=encoderOpts,
                frameConverter=self._convertFrameToRGB)
        except mt.InvalidFrameSizeError:
            # the writer is general purpose and does not know where its frame
            # size came from; from here it can only have come from a camera
            # whose stream is not open yet, so it is reported as that
            raise CameraNotReadyError(
                "Cannot record before the camera stream is open, since the "
                "size of the frames it will capture is not known yet.")

        movieWriter.open()

        self._movieWriter = movieWriter

        return self._tempVideoFile

    def _submitFrameToFile(self, frames, pts=None):
        """Submit a frame to the movie file writer.

        This is used to submit frames to the movie file writer. It is called by
        the camera interface when a new frame is captured.

        Parameters
        ----------
        frames : list or tuple
            Frames to submit to the movie file writer, each a tuple of the
            frame data, its index in the stream, the presentation timestamp the
            camera reported, and the time it was captured on the local clock. A
            single such tuple may be passed instead of a list.
        pts : float or None
            Unused. Frames are placed in the file by when they were captured,
            which the writer works out from the capture times in `frames`.

        Returns
        -------
        int
            Number of bytes written to the movie file, or zero for encoders
            which do not report it.

        """
        tStart = time.time()  # start time for the operation

        if not isinstance(frames, list):
            frames = [frames]

        with self._movieWriterLock:
            if self._movieWriter is None:
                # the writer has been closed (or was never opened), drop the
                # frames rather than write to a file which is going away
                return 0

            # Writers place frames by how far into the recording they were
            # captured, which only the camera can work out, since it is the
            # camera which knows when the recording started.
            toReturn = self._movieWriter.write(
                [(colorData, self._elapsedInRecording(absTime))
                    for colorData, _, _, absTime in frames])
        
        logging.debug(
            "Submitted {} frames to the movie file writer (took {:.6f} seconds)".format(
                len(frames), time.time() - tStart))
        
        return toReturn
        
    def _closeMovieFileWriter(self):
        """Close the movie file writer.

        This will close the movie file writer and free up any resources used by
        the writer. If the writer is not open, this will do nothing.
        """
        with self._movieWriterLock:
            if self._movieWriter is None:
                return

            self._movieWriter.close()
            self._movieWriter = None

    # --------------------------------------------------------------------------
    # Destructor
    #

    def __del__(self):
        """Try to cleanly close the camera and output file.
        """
        # Exceptions here are swallowed rather than handled: this may run during
        # interpreter shutdown, when the module globals it needs are already
        # gone, and there is nothing useful to be done about a failure anyway.
        if hasattr(self, '_capture'):
            if self._capture is not None:
                try:
                    self.close()
                except Exception:
                    pass

        if hasattr(self, '_movieWriter'):
            if self._movieWriter is not None:
                try:
                    # go through the writer's own close so the encoder is
                    # flushed, otherwise the last frames never reach the file
                    self._closeMovieFileWriter()
                except Exception:
                    pass


DeviceManager.registerClassAlias("camera", "psychopy.hardware.camera.Camera")

# ------------------------------------------------------------------------------
# Functions
#

# AVFoundation values used by the MacOS camera enumeration below. Spelled out
# here so the constants can be referenced without importing `AVFoundation` on
# platforms which don't have it.
AVF_MEDIA_TYPE_VIDEO = u'vide'
AVF_AUTHORIZATION_RESTRICTED = 1
AVF_AUTHORIZATION_DENIED = 2

# Names of the `AVCaptureDeviceType` constants to discover cameras under, with
# the MacOS version each was introduced in. Which of these AVFoundation defines
# depends on the MacOS version, and `pyobjc` resolves them against the framework
# at the moment they're accessed, so they're looked up by name and any which
# aren't there are skipped. Note that on MacOS 14+ `AVCaptureDeviceTypeExternal`
# and `AVCaptureDeviceTypeExternalUnknown` are two names for the same value, so
# the list is deduplicated before use.
AVF_CAMERA_DEVICE_TYPES = (
    'AVCaptureDeviceTypeBuiltInWideAngleCamera',  # built-in cameras, 10.15+
    'AVCaptureDeviceTypeExternal',                # USB cameras, 14.0+
    'AVCaptureDeviceTypeExternalUnknown',         # USB cameras, 10.15 - 14.0
    'AVCaptureDeviceTypeContinuityCamera',        # iPhone as a webcam, 14.0+
    'AVCaptureDeviceTypeDeskViewCamera',          # Desk View camera, 13.0+
)


def _getAVCaptureDevicesMacOS():
    """Get the video capture devices AVFoundation knows about on MacOS.

    Don't call this function directly unless testing, use
    `_getCameraInfoMacOS()` instead.

    Cameras are discovered with `AVCaptureDeviceDiscoverySession` where it's
    available (MacOS 10.15 onwards). `AVCaptureDevice.devices()` was deprecated
    in favour of it in 10.15, and while that call does still report USB and
    built-in cameras, it doesn't report Continuity Cameras (an iPhone used as a
    webcam) or the Desk View camera, which are only reachable by asking the
    discovery session for those device types.

    The deprecated call is still used afterwards, to cover MacOS 10.14 and
    earlier where there is no discovery session, and to top up the results on
    newer systems, since the discovery session only returns the device types it
    was asked for. Devices found both ways are deduplicated by their unique ID.

    Returns
    -------
    list
        List of `AVCaptureDevice` objects for the video capture devices found.

    """
    import AVFoundation as avf  # only works on MacOS

    foundDevices = []
    seenDeviceIDs = set()  # a camera can be discovered under more than one type

    # The device types to search for, minus any this version of MacOS (or of
    # `pyobjc`) doesn't define, and minus the duplicates that leaves behind.
    deviceTypes = []
    for typeName in AVF_CAMERA_DEVICE_TYPES:
        deviceType = getattr(avf, typeName, None)
        if deviceType is not None and deviceType not in deviceTypes:
            deviceTypes.append(deviceType)

    # `AVCaptureDeviceDiscoverySession` is MacOS 10.15+, and `pyobjc` raises
    # `AttributeError` for a class the running system doesn't have, so fall
    # through to the deprecated enumeration below on older systems.
    discoverySessionClass = getattr(
        avf, 'AVCaptureDeviceDiscoverySession', None)

    if discoverySessionClass is not None and deviceTypes:
        discoverySession = discoverySessionClass.\
            discoverySessionWithDeviceTypes_mediaType_position_(
                deviceTypes,
                AVF_MEDIA_TYPE_VIDEO,
                avf.AVCaptureDevicePositionUnspecified)

        for device in discoverySession.devices():
            seenDeviceIDs.add(device.uniqueID())
            foundDevices.append(device)

    # Fall back on the deprecated enumeration for anything the discovery session
    # missed, and for MacOS 10.14 and earlier where there was no discovery
    # session at all. `devices()` returns audio devices too, which the caller
    # filters out by media type.
    for device in avf.AVCaptureDevice.devices():
        if device.uniqueID() in seenDeviceIDs:
            continue
        foundDevices.append(device)

    return foundDevices


def _getCameraInfoMacOS(cameraLib=CAMERA_LIB_FFPYPLAYER):
    """Get a list of capabilities associated with a camera attached to the 
    system.

    This is used by `getCameraInfo()` for querying camera details on MacOS.
    Don't call this function directly unless testing.

    Cameras are enumerated through AVFoundation, which is independent of the
    capture library which will later open them, so the same information serves
    every backend.

    Parameters
    ----------
    cameraLib : str
        Capture library to record against the returned descriptors, one of
        `'ffpyplayer'` or `'pyav'`.

    Returns
    -------
    list of CameraInfo
        List of camera descriptors.

    """
    if platform.system() != 'Darwin':
        raise OSError(
            "Cannot query cameras with this function, platform not 'Darwin'.")

    # import objc  # may be needed in the future for more advanced stuff
    import AVFoundation as avf  # only works on MacOS
    import CoreMedia as cm

    # Warn early if the app has been refused camera access, since the discovery
    # session then comes back empty and the cause is otherwise invisible. Camera
    # access is only gated from MacOS 10.14 onwards, and the call to check it
    # only exists from then too, so skip this on anything older.
    if hasattr(avf.AVCaptureDevice, 'authorizationStatusForMediaType_'):
        authStatus = avf.AVCaptureDevice.authorizationStatusForMediaType_(
            AVF_MEDIA_TYPE_VIDEO)
        if authStatus in (AVF_AUTHORIZATION_DENIED, AVF_AUTHORIZATION_RESTRICTED):
            logging.warning(
                "This application has not been granted access to the camera, "
                "so no cameras can be found. Grant access under System Settings "
                "> Privacy & Security > Camera.")

    # get a list of capture devices
    allDevices = _getAVCaptureDevicesMacOS()

    # get video devices
    videoDevices = {}
    devIdx = 0
    for device in allDevices:
        devFormats = device.formats()
        # not a video device, or one which reports no formats at all
        if not devFormats or devFormats[0].mediaType() != AVF_MEDIA_TYPE_VIDEO:
            continue

        # camera details
        cameraName = device.localizedName()

        # found video formats
        supportedFormats = []
        for _format in devFormats:
            # get the format description object
            formatDesc = _format.formatDescription()

            # get dimensions in pixels of the video format
            dimensions = cm.CMVideoFormatDescriptionGetDimensions(formatDesc)
            frameHeight = dimensions.height
            frameWidth = dimensions.width

            # Extract the codec in use, pretty useless since FFMPEG uses its
            # own conventions, we'll need to map these ourselves to those
            # values
            codecType = cm.CMFormatDescriptionGetMediaSubType(formatDesc)

            # Convert codec code to a FourCC code using the following byte
            # operations.
            #
            # fourCC = ((codecCode >> 24) & 0xff,
            #           (codecCode >> 16) & 0xff,
            #           (codecCode >> 8) & 0xff,
            #           codecCode & 0xff)
            #
            pixelFormat4CC = ''.join(
                [chr((codecType >> bits) & 0xff) for bits in (24, 16, 8, 0)])

            # Get the range of supported framerate, use the largest since the
            # ranges are rarely variable within a format.
            frameRateRange = _format.videoSupportedFrameRateRanges()[0]
            frameRateMax = frameRateRange.maxFrameRate()
            # frameRateMin = frameRateRange.minFrameRate()  # don't use for now

            # Create a new camera descriptor
            thisCamInfo = CameraInfo(
                index=devIdx,
                name=cameraName,
                pixelFormat=pixelFormat4CC,  # macs only use pixel format
                codecFormat=u'Null',
                frameSize=(int(frameWidth), int(frameHeight)),
                frameRate=frameRateMax,
                cameraAPI=u'AVFoundation',
                cameraLib=cameraLib,
            )

            supportedFormats.append(thisCamInfo)

            devIdx += 1

        # add to output dictionary
        videoDevices[cameraName] = supportedFormats

    return videoDevices


def _getDShowDevicesPyAV():
    """Enumerate DirectShow video devices using PyAV.

    This is a fallback used by `_getCameraInfoWindows()` when `ffpyplayer` is
    not installed, so that the PyAV backend can be used on its own. FFmpeg has
    no API for listing devices, it only writes them to its log, so the device
    list is recovered by capturing that log.

    Only device names are recovered this way, see `_getDShowFormatsPyAV()`
    for the formats each device supports.

    Returns
    -------
    list of str
        Names of the video capture devices DirectShow knows about.

    """
    import av

    deviceNames = []

    # PyAV (>=13) does not forward FFmpeg's log messages unless a log level is
    # set, in which case nothing would be captured below. Temporarily raise the
    # level so the device list (logged at INFO) comes through.
    prevLogLevel = av.logging.get_level()
    av.logging.set_level(av.logging.INFO)
    try:
        with av.logging.Capture(local=True) as logs:
            try:
                av.open(
                    'dummy', format='dshow',
                    options={'list_devices': 'true'})
            except av.FFmpegError:
                # FFmpeg always errors out after listing the devices, since
                # 'dummy' is not a device it can open
                pass
    except Exception as err:
        logging.error(
            "Could not enumerate DirectShow cameras with PyAV: {}".format(err))
        return deviceNames
    finally:
        av.logging.set_level(prevLogLevel)

    # FFmpeg emits each line in fragments (e.g. '"Integrated Camera"',
    # ' (video', ')', '\n'), so join the messages back up and split them into
    # whole lines before parsing.
    logText = ''.join(
        message for _, name, message in logs if name == 'dshow')

    # Lines naming a device look like '"Integrated Camera" (video)' on modern
    # FFmpeg. Older builds omit the '(video)' suffix and instead group devices
    # under a 'DirectShow video devices' heading.
    inVideoSection = True
    for message in logText.splitlines():
        message = message.strip()

        if message.startswith('DirectShow'):
            inVideoSection = 'video' in message
            continue

        if not message.startswith('"'):
            continue

        endQuote = message.find('"', 1)
        if endQuote < 0:
            continue

        suffix = message[endQuote + 1:].strip()
        if suffix.startswith('(') and suffix != '(video)':
            continue  # an audio device, or something else we can't capture
        if not suffix and not inVideoSection:
            continue

        deviceName = message[1:endQuote]
        if deviceName not in deviceNames:
            deviceNames.append(deviceName)

    return deviceNames


# A capture mode as FFmpeg lists it for a DirectShow camera, e.g.
# '  vcodec=mjpeg  min s=640x480 fps=30 max s=640x480 fps=30' or
# '  pixel_format=yuyv422  min s=640x480 fps=5 max s=640x480 fps=30 (tv, ...)'
_dshowModePattern = re.compile(
    r'(?:vcodec=(?P<codecFormat>\S+)|pixel_format=(?P<pixelFormat>\S+))\s+'
    r'min s=\d+x\d+ fps=[\d.]+\s+'
    r'max s=(?P<width>\d+)x(?P<height>\d+) fps=(?P<frameRate>[\d.]+)')


def _getDShowFormatsPyAV(deviceName):
    """Get the capture modes a DirectShow camera supports, using PyAV.

    Like `_getDShowDevicesPyAV()`, this recovers what FFmpeg writes to its log,
    here when asked to list the options for a device. Each mode is reported at
    its largest frame size and highest frame rate, as `ffpyplayer` reports
    them.

    Parameters
    ----------
    deviceName : str
        Name of the camera, as `_getDShowDevicesPyAV()` gives it.

    Returns
    -------
    list of tuple
        Modes the camera supports, each as `(pixelFormat, codecFormat,
        (width, height), frameRate)`, in the order FFmpeg lists them. Whichever
        of `pixelFormat` and `codecFormat` does not apply is
        `CAMERA_NULL_VALUE`. Empty if the modes could not be found, for
        example because the camera is in use.

    """
    import av

    # see `_getDShowDevicesPyAV()`, the options are logged at INFO and only
    # come through if a log level is set
    prevLogLevel = av.logging.get_level()
    av.logging.set_level(av.logging.INFO)
    try:
        with av.logging.Capture(local=True) as logs:
            try:
                av.open(
                    'video={}'.format(deviceName), format='dshow',
                    options={'list_options': 'true'})
            except av.FFmpegError:
                # FFmpeg always exits after listing the options, rather than
                # opening the device
                pass
    except Exception as err:
        logging.error(
            "Could not get the formats for camera '{}' with PyAV: {}".format(
                deviceName, err))
        return []
    finally:
        av.logging.set_level(prevLogLevel)

    # see `_getDShowDevicesPyAV()`, the log comes in fragments
    logText = ''.join(
        message for _, name, message in logs if name == 'dshow')

    return _parseDShowModes(logText)


def _parseDShowModes(logText):
    """Read the capture modes out of FFmpeg's DirectShow option listing.

    Parameters
    ----------
    logText : str
        What FFmpeg logged when asked to list a camera's options.

    Returns
    -------
    list of tuple
        Modes listed, see `_getDShowFormatsPyAV()`.

    """
    modes = []
    for line in logText.splitlines():
        match = _dshowModePattern.search(line)
        if match is None:
            continue

        frameRate = float(match.group('frameRate'))
        if frameRate.is_integer():
            frameRate = int(frameRate)

        mode = (
            match.group('pixelFormat') or CAMERA_NULL_VALUE,
            match.group('codecFormat') or CAMERA_NULL_VALUE,
            (int(match.group('width')), int(match.group('height'))),
            frameRate)
        # each mode is listed again for every colour space it supports, which
        # makes no difference to how it's opened
        if mode not in modes:
            modes.append(mode)

    return modes


def _getCameraInfoWindows(cameraLib=CAMERA_LIB_PYAV):
    """Get a list of capabilities for the specified associated with a camera
    attached to the system.

    This is used by `getCameraInfo()` for querying camera details on Windows.
    Don't call this function directly unless testing.

    Parameters
    ----------
    cameraLib : str
        Capture library to record against the returned descriptors, one of
        `'ffpyplayer'`, `'pyav'` or `'opencv'`.

    Returns
    -------
    list of CameraInfo
        List of camera descriptors.

    """
    if platform.system() != 'Windows':
        raise OSError(
            "Cannot query cameras with this function, platform not 'Windows'.")

    # FFPyPlayer can query the OS via DirectShow for Windows cameras. It is used
    # here even when the caller wants to capture with another library if it's
    # installed, otherwise PyAV (which PsychoPy always has) gets the same
    # details from FFmpeg's log. FFmpeg lists cameras in the same order either
    # way, which OpenCV relies on to work out a camera's index.
    try:
        from ffpyplayer.tools import list_dshow_devices
    except ImportError:
        if cameraLib == CAMERA_LIB_FFPYPLAYER:
            raise  # can't capture with it anyway

        videoDevices = {}
        for devIndex, cameraName in enumerate(_getDShowDevicesPyAV()):
            modes = _getDShowFormatsPyAV(cameraName)
            if not modes:
                # the camera is still listed by name, with its format left
                # for FFmpeg to pick when the stream is opened
                videoDevices[cameraName] = [CameraInfo(
                    index=devIndex,
                    name=cameraName,
                    pixelFormat=CAMERA_UNKNOWN_VALUE,
                    codecFormat=CAMERA_UNKNOWN_VALUE,
                    frameSize=None,
                    frameRate=CAMERA_NULL_FRAMERATE,
                    cameraAPI=u'DirectShow',
                    cameraLib=cameraLib)]
                continue

            videoDevices[cameraName] = [
                CameraInfo(
                    index=devIndex,
                    name=cameraName,
                    pixelFormat=pixelFormat,
                    codecFormat=codecFormat,
                    frameSize=frameSize,
                    frameRate=frameRate,
                    cameraAPI=u'DirectShow',
                    cameraLib=cameraLib)
                for pixelFormat, codecFormat, frameSize, frameRate in modes]

        return videoDevices

    videoDevs, _, names = list_dshow_devices()

    # get all the supported modes for the camera
    videoDevices = {}

    # iterate over names
    devIndex = 0
    for devURI in videoDevs.keys():
        supportedFormats = []
        cameraName = names[devURI]
        for _format in videoDevs[devURI]:
            pixelFormat, codecFormat, frameSize, frameRateRng = _format
            _, frameRateMax = frameRateRng
            temp = CameraInfo(
                index=devIndex,
                name=cameraName,
                pixelFormat=pixelFormat,
                codecFormat=codecFormat,
                frameSize=frameSize,
                frameRate=frameRateMax,
                cameraAPI=u'DirectShow',
                cameraLib=cameraLib,
            )
            supportedFormats.append(temp)
            devIndex += 1

        videoDevices[names[devURI]] = supportedFormats

    return videoDevices


def _getCameraInfoLinux(cameraLib=CAMERA_LIB_FFPYPLAYER):
    """Get camera information on Linux systems.

    This is used by `getCameraInfo()` for querying camera details on Linux. Don't
    call this function directly unless testing. Requires `v4l2-ctl` to be installed
    on the host system. If the command is not found, an empty list is returned.

    Cameras are enumerated through `v4l2-ctl`, which is independent of the
    capture library which will later open them, so the same information serves
    every backend.

    Parameters
    ----------
    cameraLib : str
        Capture library to record against the returned descriptors, one of
        `'ffpyplayer'` or `'pyav'`.

    Returns
    -------
    list of CameraInfo
        List of camera descriptors.
    
    """
    if platform.system() != 'Linux':
        raise OSError(
            "Cannot query cameras with this function, platform not 'Linux'.")

    # get video devices
    videoDevices = {}

    # find devices in /dev
    import glob
    devFiles = glob.glob('/dev/video*')

    if not devFiles:
        return videoDevices
    
    # sort the device files
    devFiles.sort()

    # call ffmpeg to get camera details
    import subprocess as sp
    for vf in devFiles:
        try:
            proc = sp.Popen(
                ['v4l2-ctl', '--list-formats-ext', '-d', vf],
                stderr=sp.PIPE,
                stdout=sp.PIPE
            )
            stdout, stderr = proc.communicate()
            output = stdout.decode('utf-8')
        except Exception as err:
            logging.error(f"Could not query cameras via v4l2-ctl: {err}")
            return videoDevices

        if not output:
            continue

        # parse the output
        lines = output.split('\n')
        lines = [line.strip() for line in lines]

        cameraModes = {}
        pixelFormat = None
        devIndex = 0
        for line in lines:
            if line.startswith('[') and line[1:2].isdigit():
                modeIdx = int(line[1:line.index(']')])
                # get the pixel format
                pixelFormat = line.split(' ')[1].strip("'").strip()
                cameraModes[modeIdx] = []
                continue

            if pixelFormat is None:  # no pixel format, skip
                continue
            
            # inside a valid mode description
            if line.startswith('Size:'):
                sizeStr = line.split(' ')[-1].strip()
                if 'x' in sizeStr:
                    width, height = sizeStr.split('x')
                    width = int(width.strip())
                    height = int(height.strip())
                else:
                    width = height = 0
                continue

            if line.startswith('Interval:'):
                fpsStr = line.split('(')[-1].rstrip(')').strip()
                fpsVal = float(fpsStr.split(' ')[0].strip())
                cameraModes[modeIdx].append(
                    (devIndex, pixelFormat, (width, height), fpsVal))
                devIndex += 1

        if not cameraModes:  # reject anything without modes
            continue

        # reformat into the output structure
        supportedFormats = []
        for modeIdx, modes in cameraModes.items():
            for mode in modes:
                devIndex, pixelFormat, frameSize, frameRate = mode

                pixelFormat = pixelFormat.lower()
                if pixelFormat == 'mjpg':
                    codecFormat = 'mjpg'
                    pixelFormat = None
                else:
                    codecFormat = None

                thisCamInfo = CameraInfo(
                    index=devIndex,
                    name=vf,
                    pixelFormat=pixelFormat,
                    codecFormat=codecFormat,    
                    frameSize=frameSize,
                    frameRate=frameRate,
                    cameraAPI=u'Video4Linux2',
                    cameraLib=cameraLib,
                )
                supportedFormats.append(thisCamInfo)

        videoDevices[vf] = supportedFormats

    return videoDevices


# Mapping for platform specific camera getter functions used by `getCameras`.
_cameraGetterFuncTbl = {
    'Darwin': _getCameraInfoMacOS,
    'Windows': _getCameraInfoWindows,
    'Linux': _getCameraInfoLinux, 
}


def getCameras(cameraLib=None):
    """Get information about installed cameras and their formats on this system.

    Use `getCameraDescriptions` to get a mapping or list of human-readable
    camera formats.

    Parameters
    ----------
    cameraLib : str or None
        Capture library the cameras are to be opened with, one of
        `'ffpyplayer'`, `'pyav'` or `'opencv'`. Cameras are enumerated the same
        way for all of them; this only sets the `cameraLib` field of the
        descriptors returned, except on Windows where enumeration falls back to
        PyAV when `ffpyplayer` is not installed, unless it is `'ffpyplayer'`.
        If None, the default backend will be used.

    Returns
    -------
    dict
        Mapping where camera names (`str`) are keys and values are and array of
        `CameraInfo` objects.

    """
    cameraLib = _resolveCameraLib(cameraLib)

    systemName = platform.system()  # get the system name

    # lookup the function for the given platform
    getCamerasFunc = _cameraGetterFuncTbl.get(systemName, None)
    if getCamerasFunc is None:  # if unsupported
        raise OSError(
            "Cannot get cameras, unsupported platform '{}'.".format(
                systemName))

    return getCamerasFunc(cameraLib=cameraLib)


def getCameraDescriptions(collapse=False, cameraLib=None):
    """Get a mapping or list of camera descriptions.

    Camera descriptions are a compact way of representing camera settings and
    formats. Description strings can be used to specify which camera device and
    format to use with it to the `Camera` class.

    Descriptions have the following format (example)::

        '[Live! Cam Sync 1080p] 160x120@30fps, mjpeg'

    This shows a specific camera format for the 'Live! Cam Sync 1080p' webcam
    which supports 160x120 frame size at 30 frames per second. The last value
    is the codec or pixel format used to decode the stream. Different pixel
    formats and codecs vary in performance.

    Parameters
    ----------
    collapse : bool
        Return camera information as string descriptions instead of `CameraInfo`
        objects. This provides a more compact way of representing camera formats
        in a (reasonably) human-readable format.
    cameraLib : str or None
        Capture library the cameras are to be opened with, either
        `'ffpyplayer'` or `'pyav'`. If None, the default backend will be used.

    Returns
    -------
    dict or list
        Mapping (`dict`) of camera descriptions, where keys are camera names
        (`str`) and values are a `list` of format description strings associated
        with the camera. If `collapse=True`, all descriptions will be returned
        in a single flat list. This might be more useful for specifying camera
        formats from a single GUI list control.

    """
    cameraLib = _resolveCameraLib(cameraLib)

    connectedCameras = getCameras(cameraLib=cameraLib)

    cameraDescriptions = {}
    for devName, formats in connectedCameras.items():
        cameraDescriptions[devName] = [
            _format.description() for _format in formats]

    if not collapse:
        return cameraDescriptions

    # collapse to a list if requested
    collapsedList = []
    for _, formatDescs in cameraDescriptions.items():
        collapsedList.extend(formatDescs)

    return collapsedList


def getFormatsForDevice(device, cameraLib=None):
    """Get a list of formats available for the given device.

    Parameters
    ----------
    device : str or int
        Name or index of the device
    cameraLib : str or None
        Capture library the device is to be opened with, either `'ffpyplayer'`
        or `'pyav'`. If None, the default backend will be used.

    Returns
    -------
    list
        List of formats, specified as strings in the format 
        `{width}x{height}@{frame rate}fps`
    """
    cameraLib = _resolveCameraLib(cameraLib)

    # get all devices
    connectedCameras = getCameras(cameraLib=cameraLib)
    # get formats for this device
    formats = connectedCameras.get(device, [])
    # sanitize
    formats = [f"{_format.frameSize[0]}x{_format.frameSize[1]}@{_format.frameRate}fps" for _format in formats]

    return formats


def getAllCameraInterfaces():
    """Get a list of all camera interfaces supported by the system.

    Returns
    -------
    dict
        Mapping of camera interface class names and references to the class.

    """
    # get all classes in this module
    classes = inspect.getmembers(sys.modules[__name__], inspect.isclass)

    # filter for classes that are camera interfaces
    cameraInterfaces = {}
    for name, cls in classes:
        if issubclass(cls, BaseCameraDevice):
            cameraInterfaces[name] = cls

    return cameraInterfaces


def getOpenCameras():
    """Get a list of all open cameras.

    These are the camera devices which presently hold a stream open, of which
    there is at most one per camera however many clients are reading from it.

    Returns
    -------
    list
        List of references to open camera objects.

    """
    return BaseCameraDevice.getOpenDevices()


def closeAllOpenCameras():
    """Close all open cameras.
    
    This closes all open cameras and releases any resources associated with
    them. This should only be called before exiting the application or after you 
    are done using the cameras. 
    
    This is automatically called when the application exits to cleanly free up 
    resources, as it is registered with `atexit` when the module is imported.

    Returns
    -------
    int
        Number of cameras closed. Useful for debugging to ensure all cameras
        were closed.

    """
    openCameras = BaseCameraDevice.getOpenDevices()
    for cam in openCameras:
        try:
            # shutdown cannot wait for clients to unbind themselves, so close
            # the camera whether or not any are still bound to it
            cam._forceClose()
        except Exception as e:
            logging.error(f"Error closing camera device {cam}: {e}")

    return len(openCameras)

# ------------------------------------------------------------------------------
# Cleanup functions
#
# These functions are used to clean up resources when the application exits, 
# usually unexpectedly. This helps to ensure hardware interfaces are closed
# and resources are freed up as best we can.
#

def _closeAllCaptureInterfaces():
    """Close all open capture interfaces.

    This is registered with `atexit` to ensure that all open cameras are closed
    when the application exits. This is important to free up resources and
    ensure that cameras are not left open unintentionally.

    """
    closeAllOpenCameras()


# Register the function to close all cameras on exit
atexit.register(_closeAllCaptureInterfaces)


if __name__ == "__main__":
    ## Testing code for opening a camera and taking a short recording
    # dev = CameraDevice.getAvailableDevices()[0]
    # print(CameraDevice.getDeviceCapabilities(dev['deviceName'], by='frameRate'))

    # cam = Camera(dev, mic=5)
    # #cam.open()
    # cam.record(when=1.0)

    # t0 = time.time()
    # while time.time() - t0 < 6.0:
    #     time.sleep(0.001)

    # cam.stop()
    # cam.save('./test_camera_output.mp4')
    # cam.close()

    pass
