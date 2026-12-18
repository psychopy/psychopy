"""Tests for a Psychtoolbox microphone's stream: opening and closing it, sharing
it between device objects on the same device, and the thread which reads it.

Only one thing reads a stream (its reader thread, or with no polling interval
whoever polls), and it hands each block to every device object recording from
it, so that a recording fills with no window or frame loop polling. These run
without audio hardware: Psychtoolbox's streams are stood in for.
"""
import threading
import types

import numpy as np
import pytest

from psychopy.hardware.microphone import microphone_psychtoolbox
from psychopy.hardware.microphone.microphone_psychtoolbox import \
    PsychtoolboxMicrophoneDevice, _SharedStream


class _FakeStream:
    """Stands in for `psychtoolbox.audio.Stream`. Blocks put in `pending` are
    given by the next reads, and a read gives no samples once they run out."""

    failOnClose = False
    opened = []  # every one opened, in order

    def __init__(self, **kwargs):
        self._closed = False
        self.status = {'Active': 0}
        self.pending = []
        self.failOnRead = None  # an error to raise when read, if any
        self.onClose = None  # called on closing, if given
        _FakeStream.opened.append(self)

    def get_audio_data(self, *args):
        if args:
            return None  # allocating the buffer
        if self.failOnRead is not None:
            raise self.failOnRead
        if self.pending:
            return self.pending.pop(0)
        return np.zeros((0, 1), dtype=np.float32), 0, 0, 1.0

    def start(self, **kwargs):
        self.status['Active'] = 1
        return 1.0

    def stop(self, **kwargs):
        self.status['Active'] = 0
        return 1.0, 0.0, 0, 2.0

    def close(self):
        if self.onClose is not None:
            self.onClose()
        if self.failOnClose:
            raise RuntimeError("PsychPortAudio failed to close the stream")
        self._closed = True
        self.status['Active'] = 0


@pytest.fixture(autouse=True)
def fakeAudio(monkeypatch):
    """Stand in for Psychtoolbox's audio module, with no streams open yet."""
    fake = types.SimpleNamespace(Stream=_FakeStream)
    monkeypatch.setattr(microphone_psychtoolbox, 'audio', fake, raising=False)
    monkeypatch.setattr(_SharedStream, '_open', {})
    monkeypatch.setattr(_FakeStream, 'opened', [])
    # (stopping readers at exit is tested on its own)
    monkeypatch.setattr(microphone_psychtoolbox.atexit, 'register', lambda func: None)
    return fake


def _makeDevice(pollingInterval=None):
    """A Psychtoolbox microphone on device #1, with no stream open yet. The
    blocks with samples it's handed are noted in `blocks` (by their length)."""
    device = PsychtoolboxMicrophoneDevice.__new__(PsychtoolboxMicrophoneDevice)
    device._device = types.SimpleNamespace(
        deviceIndex=1.0, defaultSampleRate=48000, inputChannels=1)
    device._audioLatencyMode = 1
    device._mode = 2
    device._audioRunMode = 0
    device._streamBufferSecs = 2.0
    device._pollingInterval = pollingInterval
    device._clients = []
    device.listeners = []
    device._sharedStream = None
    device._isStarted = False
    device._absRecStartTime = -1.0
    device.blocks = []
    device.restarts = []

    def handleBlock(audioData, *args):
        if len(audioData):
            device.blocks.append(len(audioData))
    device._handleBlock = handleBlock
    device._onStreamRestarted = device.restarts.append

    return device


def _isCapturing(device):
    return not device._stream._closed and device._stream.status['Active'] == 1


def _block(n=10):
    """A block of `n` samples, as a read of the stream gives it."""
    return np.ones((n, 1), dtype=np.float32), 0, 0, 1.0


def _waitFor(condition, timeout=5.0):
    """Wait until `condition()` is true, or the timeout passes."""
    tick = threading.Event()
    for _ in range(int(timeout / 0.01)):
        if condition():
            return True
        tick.wait(0.01)

    return condition()


# --- Opening and closing ---

def test_openStartsTheStream():
    device = _makeDevice()
    device.open()

    assert device.isStarted
    assert _isCapturing(device)


def test_openFailing(fakeAudio):
    """A device whose stream failed to open can open it later."""
    def failToOpen(**kwargs):
        raise RuntimeError("PsychPortAudio failed to open the device")
    fakeAudio.Stream = failToOpen
    device = _makeDevice()

    with pytest.raises(RuntimeError):
        device.open()

    fakeAudio.Stream = _FakeStream
    device.open()
    assert _isCapturing(device)


def test_closeFailing():
    """A stream which fails to close is let go of all the same, so the device
    opens a new one next time."""
    device = _makeDevice()
    device.open()
    oldStream = device._stream
    oldStream.failOnClose = True

    with pytest.raises(RuntimeError):
        device.close()

    device.open()
    assert device._stream is not oldStream
    assert _isCapturing(device)


def test_closeLeavesTheDeviceStopped():
    device = _makeDevice()
    device.open()
    device.close()

    assert not device.isStarted
    assert device._stream is None


def test_reopenStartsTheNewStream():
    device = _makeDevice()
    device.open()
    oldStream = device._stream

    device.reopen()

    assert oldStream._closed
    assert device._stream is not oldStream
    assert _isCapturing(device)


def test_startAfterStopping():
    """A stopped device starts the stream again."""
    device = _makeDevice()
    device.open()
    device.stop()
    assert device._stream.status['Active'] == 0

    device.start()

    assert device.isStarted
    assert _isCapturing(device)


# --- Device objects sharing a stream ---
#
# Two device objects on the same device (e.g. `Microphone(device=None)` and
# `Microphone(device=<the default's index>)`) share one stream. Each used to
# poll it, so each got only some of its samples, and one stopping or closing
# it did so for the other too.

def test_openUsingAnotherDevicesStream():
    """A second device object on the same device uses the first's stream, and
    is started too."""
    first, second = _makeDevice(), _makeDevice()
    first.open()
    second.open()

    assert second._sharedStream is first._sharedStream
    assert len(_FakeStream.opened) == 1
    assert second.isStarted


def test_everyDeviceGetsEveryBlock():
    first, second = _makeDevice(), _makeDevice()
    first.open()
    second.open()
    first._stream.pending = [_block(10), _block(20)]

    first.poll()
    second.poll()

    assert first.blocks == second.blocks == [10, 20]


def test_stoppingOneLeavesTheStreamRunningForTheOther():
    first, second = _makeDevice(), _makeDevice()
    first.open()
    second.open()

    first.stop()
    assert _isCapturing(second)

    second._stream.pending = [_block(10)]
    second.poll()
    assert first.blocks == [] and second.blocks == [10]

    second.stop()
    assert second._stream.status['Active'] == 0


def test_closingTheLastClosesTheStream():
    first, second = _makeDevice(), _makeDevice()
    first.open()
    second.open()
    stream = first._stream

    first.close()
    assert _isCapturing(second)

    second.close()
    assert stream._closed


# --- The reader ---

def test_readerHandsBlocksOver():
    """With a polling interval, the reader reads the stream, so blocks reach
    the device with nothing polling."""
    device = _makeDevice(pollingInterval=0.005)
    device.open()
    try:
        device._stream.pending = [_block(10)]
        assert _waitFor(lambda: device.blocks)
        assert device.blocks == [10]
    finally:
        device.close()


def test_noReaderWithoutAPollingInterval():
    device = _makeDevice(pollingInterval=None)
    device.open()

    assert not device._sharedStream.readerRunning


def test_readerSurvivesErrors(monkeypatch):
    """The reader carries on after a read fails, logging the error once rather
    than every interval it keeps happening."""
    errors = []
    monkeypatch.setattr(
        microphone_psychtoolbox.logging, 'error',
        lambda msg, *args, **kwargs: errors.append(msg))
    device = _makeDevice(pollingInterval=0.005)
    device.open()
    stream = device._stream
    reads = []
    error = RuntimeError("Invalid audio device handle provided.")

    def failingRead(*args):
        reads.append(1)
        raise error
    try:
        stream.get_audio_data = failingRead
        assert _waitFor(lambda: len(reads) >= 3)
        del stream.get_audio_data  # (back to the class's)
        stream.pending = [_block(10)]
        assert _waitFor(lambda: device.blocks), "the reader stopped after an error"
        assert device._sharedStream.readerRunning
    finally:
        device.close()

    assert len(errors) == 1
    assert "Invalid audio device handle" in errors[0]


def test_closeStopsTheReaderBeforeTheStreamCloses():
    device = _makeDevice(pollingInterval=0.005)
    device.open()
    reader = device._sharedStream._reader
    readerAliveAtClose = []
    device._stream.onClose = lambda: readerAliveAtClose.append(reader.is_alive())

    device.close()

    assert readerAliveAtClose == [False]


def test_readerStopsAtExit(monkeypatch):
    """Psychtoolbox closes a stream at exit itself, so opening one registers a
    handler (run before psychtoolbox's, as it's registered after it) which
    stops the reader reading it."""
    handlers = []
    monkeypatch.setattr(microphone_psychtoolbox.atexit, 'register', handlers.append)
    device = _makeDevice(pollingInterval=0.005)
    device.open()
    reader = device._sharedStream._reader
    assert reader.is_alive()

    assert len(handlers) == 1
    handlers[0]()

    assert not reader.is_alive()
    device.close()


def test_sleepingDeviceReopened(monkeypatch):
    """A started stream which gives no samples for a while is taken to have
    gone to sleep, and opened again (started), with its device objects still
    getting its samples."""
    monkeypatch.setattr(_SharedStream, 'asleepAfter', 0.0)
    first, second = _makeDevice(), _makeDevice()
    first.open()
    second.open()
    oldStream = first._stream

    first.poll()  # no samples: possibly asleep
    threading.Event().wait(0.01)
    first.poll()  # still none: asleep

    assert oldStream._closed
    newStream = first._stream
    assert newStream is not oldStream and _isCapturing(first)
    assert first.restarts == second.restarts == [1.0]

    newStream.pending = [_block(10)]
    first.poll()
    assert first.blocks[-1:] == second.blocks[-1:] == [10]


def test_streamGettingGoingNotStartedAgain():
    """Psychtoolbox reports a stream as not active for 50 ms or so after
    starting it, while it gets going, so a second device object opening it then
    used to start it again (which Psychtoolbox warns about, restarting it)."""
    first, second = _makeDevice(), _makeDevice()
    first.open()
    stream = first._stream
    starts = []
    stream.start = lambda **kwargs: starts.append(kwargs) or 1.0
    stream.status['Active'] = 0  # still getting going

    second.open()

    assert starts == []
    assert second.isStarted
