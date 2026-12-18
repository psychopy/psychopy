"""Tests for opening and closing a Psychtoolbox microphone's stream.

`poll` refuses to read a stream while it's flagged as opening or closing, so
those flags must be cleared however `open` and `close` end, and a stream which
`open` makes must be started, or the microphone never records. These run
without audio hardware: Psychtoolbox's streams are stood in for.
"""
import threading
import types

import pytest

from psychopy.hardware.microphone import microphone_psychtoolbox
from psychopy.hardware.microphone.microphone_psychtoolbox import \
    PsychtoolboxMicrophoneDevice


class _FakeStream:
    """Stands in for `psychtoolbox.audio.Stream`."""

    failOnClose = False

    def __init__(self, **kwargs):
        self._closed = False
        self.status = {'Active': 0}

    def get_audio_data(self, *args):
        pass

    def start(self, **kwargs):
        self.status['Active'] = 1
        return 1.0

    def stop(self, **kwargs):
        self.status['Active'] = 0
        return 1.0, 0.0, 0, 2.0

    def close(self):
        if self.failOnClose:
            raise RuntimeError("PsychPortAudio failed to close the stream")
        self._closed = True
        self.status['Active'] = 0


@pytest.fixture(autouse=True)
def fakeAudio(monkeypatch):
    """Stand in for Psychtoolbox's audio module, with no streams open yet."""
    fake = types.SimpleNamespace(Stream=_FakeStream)
    monkeypatch.setattr(microphone_psychtoolbox, 'audio', fake, raising=False)
    monkeypatch.setattr(PsychtoolboxMicrophoneDevice, '_streams', {})
    return fake


def _makeDevice():
    """A Psychtoolbox microphone on device #1, with no stream open yet."""
    device = PsychtoolboxMicrophoneDevice.__new__(PsychtoolboxMicrophoneDevice)
    device._device = types.SimpleNamespace(
        deviceIndex=1.0, defaultSampleRate=48000, inputChannels=1)
    device._audioLatencyMode = 1
    device._mode = 2
    device._audioRunMode = 0
    device._streamBufferSecs = 2.0
    device._pollingInterval = None  # no polling thread
    device._pollingTimerThread = None
    device._pollingLock = threading.Lock()
    device._clients = []
    device.listeners = []
    device._stream = None
    device._isStarted = False
    device._opening = device._closing = False
    device.poll = lambda: (0, 0)

    return device


def _isCapturing(device):
    return not device._stream._closed and device._stream.status['Active'] == 1


def test_openStartsTheStream():
    device = _makeDevice()
    device.open()

    assert device._opening is False
    assert device.isStarted
    assert _isCapturing(device)


def test_openUsingAnotherDevicesStream():
    """A second device object on the same device uses the first's stream."""
    first, second = _makeDevice(), _makeDevice()
    first.open()
    second.open()

    assert second._stream is first._stream
    assert second._opening is False


def test_openFailing(fakeAudio):
    def failToOpen(**kwargs):
        raise RuntimeError("PsychPortAudio failed to open the device")
    fakeAudio.Stream = failToOpen
    device = _makeDevice()

    with pytest.raises(RuntimeError):
        device.open()

    assert device._opening is False


def test_closeFailing():
    device = _makeDevice()
    device.open()
    device._stream.failOnClose = True

    with pytest.raises(RuntimeError):
        device.close()

    assert device._closing is False


def test_closeLeavesTheDeviceStopped():
    device = _makeDevice()
    device.open()
    device.close()

    assert not device.isStarted


def test_reopenStartsTheNewStream():
    device = _makeDevice()
    device.open()
    oldStream = device._stream

    device.reopen()

    assert device._stream is not oldStream
    assert device._opening is False
    assert _isCapturing(device)


def test_startAfterAnotherDeviceClosedTheStream():
    """A device whose stream another device object closed gets a new one, and
    starts it, the next time it's started."""
    first, second = _makeDevice(), _makeDevice()
    first.open()
    second.open()
    second.close()  # closes the stream they share
    assert first._stream._closed and first.isStarted  # which `first` doesn't know

    first.start()

    assert first._opening is False
    assert _isCapturing(first)
