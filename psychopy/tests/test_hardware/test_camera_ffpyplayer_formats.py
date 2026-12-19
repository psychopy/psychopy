"""Tests for the formats FFPyPlayerCameraDevice opens cameras in and reports.

A DirectShow mode is in either a pixel format (raw video) or a codec (e.g.
MJPEG). Only the pixel format can be asked of DirectShow through FFPyPlayer:
its `vcodec` option forces the decoder instead, which can't decode a stream
DirectShow gave in another format. So a raw mode should be asked for by its
pixel format, and a compressed one left to DirectShow and FFmpeg.

Windows and the camera are stood in for, so these run on any platform.
"""

import platform

import pytest

pytest.importorskip("ffpyplayer")

from psychopy.hardware.camera import FFPyPlayerCameraDevice

# modes as FFPyPlayer lists them for a webcam over DirectShow, with frame rates
# a hair off the nominal ones, as DirectShow reports them
DSHOW_MODES = [
    {'frameSize': (1920, 1080), 'frameRate': 30.00003000003,
     'pixelFormat': '', 'codecFormat': 'mjpeg'},
    {'frameSize': (640, 480), 'frameRate': 30.00003000003,
     'pixelFormat': '', 'codecFormat': 'mjpeg'},
    {'frameSize': (640, 480), 'frameRate': 30.00003000003,
     'pixelFormat': 'yuyv422', 'codecFormat': ''},
    {'frameSize': (1280, 720), 'frameRate': 10.0,
     'pixelFormat': 'nv12', 'codecFormat': ''},
    {'frameSize': (320, 240), 'frameRate': 30.00003000003,
     'pixelFormat': '', 'codecFormat': ''},
]

INFO = {'deviceName': "Test Camera", 'name': "Test Camera"}

# the real `open()`, which `makeDevice` swaps out so that no camera opens
_open = FFPyPlayerCameraDevice.open


class _Opened(Exception):
    """Raised by the stand-in player to stop `open()` once it has its options."""

    def __init__(self, ffOpts):
        self.ffOpts = ffOpts


class _FakeMediaPlayer:
    def __init__(self, filename, ff_opts=None, lib_opts=None):
        raise _Opened(ff_opts)


@pytest.fixture
def makeDevice(monkeypatch):
    """Make a device as it would be on Windows, without opening a camera."""
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    monkeypatch.setattr(
        FFPyPlayerCameraDevice, "getDeviceCapabilities",
        classmethod(lambda cls, device, by=None: DSHOW_MODES))
    monkeypatch.setattr(
        FFPyPlayerCameraDevice, "_getDeviceProfile", lambda self, device: INFO)
    monkeypatch.setattr(
        FFPyPlayerCameraDevice, "_isReusedInstance", lambda self, **kw: False)
    monkeypatch.setattr(FFPyPlayerCameraDevice, "open", lambda self: None)

    def _make(**kwargs):
        device = object.__new__(FFPyPlayerCameraDevice)
        FFPyPlayerCameraDevice.__init__(device, "Test Camera", **kwargs)

        return device

    return _make


def _openOptions(monkeypatch, device):
    """Get the FFmpeg options `open()` would give the player."""
    monkeypatch.setattr(FFPyPlayerCameraDevice, "open", _open)
    monkeypatch.setattr("ffpyplayer.player.MediaPlayer", _FakeMediaPlayer)
    with pytest.raises(_Opened) as opened:
        device.open()

    return opened.value.ffOpts


@pytest.mark.parametrize("kwargs, pixelFormat, codecFormat", [
    # the first matching mode is in MJPEG, which is used rather than the first
    # mode overall, and found although its rate is a hair off 30
    (dict(frameSize=[640, 480], frameRate=30), '', 'mjpeg'),
    # a raw mode is opened in its own pixel format
    (dict(frameSize=[1280, 720], frameRate=10), 'nv12', ''),
    # a mode with no format given gets the usual raw format
    (dict(frameSize=[320, 240], frameRate=30), 'yuyv422', ''),
    # asking for a format uses just that
    (dict(frameSize=[640, 480], frameRate=30, pixelFormat='yuyv422'),
     'yuyv422', None),
    (dict(frameSize=[1280, 720], frameRate=10, codecFormat='mjpeg'),
     None, 'mjpeg'),
])
def test_windows_format_from_mode(makeDevice, kwargs, pixelFormat, codecFormat):
    device = makeDevice(**kwargs)
    assert device._pixelFormat == pixelFormat
    assert device._codecFormat == codecFormat


@pytest.mark.parametrize("kwargs, expected", [
    # a compressed mode can't be asked for, and the decoder isn't forced
    (dict(frameSize=[640, 480], frameRate=30), {}),
    (dict(frameSize=[1280, 720], frameRate=10, codecFormat='mjpeg'), {}),
    (dict(frameSize=[1280, 720], frameRate=10), {'pixel_format': 'nv12'}),
    (dict(frameSize=[320, 240], frameRate=30), {'pixel_format': 'yuyv422'}),
    (dict(frameSize=[640, 480], frameRate=30, pixelFormat='yuyv422'),
     {'pixel_format': 'yuyv422'}),
])
def test_windows_open_asks_for_pixel_format_only(
        monkeypatch, makeDevice, kwargs, expected):
    """
    FFmpeg should get the pixel format of a raw mode, and never `vcodec`.
    """
    device = makeDevice(**kwargs)
    ffOpts = _openOptions(monkeypatch, device)
    assert ffOpts['f'] == 'dshow'
    assert {
        key: ffOpts[key] for key in ('vcodec', 'pixel_format') if key in ffOpts
    } == expected


def _deviceWith(pixelFormat, isOpen, metadata=None):
    """A device with just what `pixelFormat` reads, so no camera opens."""
    device = object.__new__(FFPyPlayerCameraDevice)
    device._pixelFormat = pixelFormat
    device._capture = object() if isOpen else None
    if metadata is not None:
        device._metadata = metadata

    return device


@pytest.mark.parametrize("pixelFormat, isOpen, metadata, expected", [
    # open: the format FFmpeg reports the stream in (bytes, as FFPyPlayer gives
    # it), not the AVFoundation FourCC asked for
    ('yuvs', True, {'src_pix_fmt': b'yuyv422'}, 'yuyv422'),
    ('', True, {'src_pix_fmt': 'yuvj422p'}, 'yuvj422p'),
    # open, but FFmpeg didn't say: the format asked for
    ('yuyv422', True, {'src_vid_size': (640, 480)}, 'yuyv422'),
    ('yuyv422', True, {'src_pix_fmt': b''}, 'yuyv422'),
    # closed, so the metadata left from when it was open is out of date
    ('yuvs', False, {'src_pix_fmt': b'yuyv422'}, 'yuvs'),
    # never opened
    ('yuvs', False, None, 'yuvs'),
    # no format known either way
    (None, False, None, ''),
    ('Null', False, None, ''),
    ('', True, {'src_pix_fmt': None}, ''),
])
def test_pixel_format_property(pixelFormat, isOpen, metadata, expected):
    device = _deviceWith(pixelFormat, isOpen, metadata)
    assert device.pixelFormat == expected


@pytest.mark.parametrize("kwargs, expected", [
    # asked for a raw mode's pixel format, so DirectShow gives raw video
    (dict(frameSize=[1280, 720], frameRate=10), 'rawvideo'),
    (dict(frameSize=[320, 240], frameRate=30), 'rawvideo'),
    (dict(frameSize=[640, 480], frameRate=30, pixelFormat='yuyv422'),
     'rawvideo'),
    # a compressed mode is left to DirectShow, so the codec isn't known
    (dict(frameSize=[640, 480], frameRate=30), ''),
    (dict(frameSize=[1280, 720], frameRate=10, codecFormat='mjpeg'), ''),
])
def test_windows_codec_format_property(makeDevice, kwargs, expected):
    device = makeDevice(**kwargs)
    assert device.codecFormat == expected


@pytest.mark.parametrize("system, expected", [
    # FFmpeg reads AVFoundation cameras as raw video
    ("Darwin", 'rawvideo'),
    # the driver picks the format, which FFPyPlayer doesn't report
    ("Linux", ''),
])
def test_codec_format_property(monkeypatch, makeDevice, system, expected):
    monkeypatch.setattr(platform, "system", lambda: system)
    device = makeDevice(frameSize=[640, 480], frameRate=30)
    assert device.codecFormat == expected
