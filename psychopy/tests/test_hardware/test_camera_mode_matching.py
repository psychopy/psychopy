"""Tests for matching a requested frame size and rate to a mode a camera reports.

Cameras report rates a hair off the nominal one (e.g. 30.00003000003 for
30 fps on macOS), which an exact comparison never matches. The capabilities
are stood in for, so these run without a camera.
"""

import pytest

from psychopy import logging
from psychopy.hardware.camera import (
    BaseCameraDevice, OpenCVCameraDevice, PyAVCameraDevice
)

# modes as AVFoundation reports them for a webcam on macOS
MAC_MODES = [
    {'frameSize': (160, 120), 'frameRate': 30.00003000003,
     'pixelFormat': 'yuvs', 'codecFormat': 'Null'},
    {'frameSize': (640, 480), 'frameRate': 14.99999250000375,
     'pixelFormat': 'yuvs', 'codecFormat': 'Null'},
    {'frameSize': (640, 480), 'frameRate': 30.00003000003,
     'pixelFormat': 'yuvs', 'codecFormat': 'Null'},
    {'frameSize': (640, 480), 'frameRate': 30.00003000003,
     'pixelFormat': '420v', 'codecFormat': 'Null'},
]

# a camera whose first mode is in a different format to the one asked for
MIXED_MODES = [
    {'frameSize': (1920, 1080), 'frameRate': 30.0,
     'pixelFormat': None, 'codecFormat': 'mjpeg'},
    {'frameSize': (640, 480), 'frameRate': 29.97002997002997,
     'pixelFormat': 'nv12', 'codecFormat': None},
    {'frameSize': (640, 480), 'frameRate': 30.0,
     'pixelFormat': 'yuyv422', 'codecFormat': None},
]


@pytest.mark.parametrize("a, b, expected", [
    (30.00003000003, 30, True),
    (30.00003000003, 30.0, True),
    (14.99999250000375, 15, True),
    (12.5, 12.5, True),
    (29.97002997002997, 30, False),
    (59.94005994005994, 60, False),
    (15, 30, False),
])
def test_frame_rates_match(a, b, expected):
    assert BaseCameraDevice.frameRatesMatch(a, b) is expected
    assert BaseCameraDevice.frameRatesMatch(b, a) is expected


@pytest.mark.parametrize("frameSize, frameRate, expected", [
    # nominal rates find the mode reported a hair off them, the first listed
    ([640, 480], 30.0, MAC_MODES[2]),
    ((640, 480), 30, MAC_MODES[2]),
    ([640, 480], 15, MAC_MODES[1]),
    # the exact reported rate still works
    ([640, 480], 30.00003000003, MAC_MODES[2]),
    # sizes or rates the camera doesn't report
    ([640, 480], 60, None),
    ([1280, 720], 30, None),
])
def test_find_capture_mode(frameSize, frameRate, expected):
    assert BaseCameraDevice.findCaptureMode(
        MAC_MODES, frameSize, frameRate) is expected


def test_find_capture_mode_prefers_closest_rate():
    """
    30 fps should get the 30 fps mode rather than the 29.97 fps one listed
    before it.
    """
    found = BaseCameraDevice.findCaptureMode(MIXED_MODES, [640, 480], 30)
    assert found is MIXED_MODES[2]
    found = BaseCameraDevice.findCaptureMode(
        MIXED_MODES, [640, 480], 29.97002997002997)
    assert found is MIXED_MODES[1]


def test_supported_resolutions_at_nominal_rate(monkeypatch):
    """
    Listing resolutions for a nominal frame rate should include the modes
    reported a hair off it.
    """
    monkeypatch.setattr(
        BaseCameraDevice, "getDeviceCapabilities",
        classmethod(lambda cls, device, by=None: MAC_MODES))
    assert BaseCameraDevice.getSupportedResolutions("cam", frameRate=30) == [
        None, (160, 120), (640, 480)]
    assert BaseCameraDevice.getSupportedResolutions("cam", frameRate=15) == [
        None, (640, 480)]


class _LogCatcher:
    """Collects warnings logged while a test runs."""

    def __init__(self):
        self.messages = []

    def __call__(self, msg, *args, **kwargs):
        self.messages.append(msg)


@pytest.mark.parametrize("deviceCls", [PyAVCameraDevice, OpenCVCameraDevice])
@pytest.mark.parametrize("modes, frameSize, frameRate, expected, warns", [
    # default request on a macOS webcam: matched, no warning
    (MAC_MODES, [640, 480], 30.0, MAC_MODES[2], False),
    # the format of the matching mode is used, not the first one listed
    (MIXED_MODES, [640, 480], 30.0, MIXED_MODES[2], False),
    # nothing matches: first mode, with a warning
    (MIXED_MODES, [1280, 720], 30.0, MIXED_MODES[0], True),
])
def test_select_capture_format(
        monkeypatch, deviceCls, modes, frameSize, frameRate, expected, warns):
    # a device with just what `_selectCaptureFormat` reads, so no camera opens
    device = object.__new__(deviceCls)
    device._device = "Test Camera"
    device._frameSize = frameSize
    device._frameRate = frameRate
    device._pixelFormat = device._codecFormat = None
    monkeypatch.setattr(
        deviceCls, "getDeviceCapabilities",
        classmethod(lambda cls, dev, by=None: modes))
    caught = _LogCatcher()
    monkeypatch.setattr(logging, "warning", caught)

    device._selectCaptureFormat()

    assert device._pixelFormat == expected['pixelFormat']
    assert device._codecFormat == expected['codecFormat']
    assert any("does not report a" in msg for msg in caught.messages) is warns
