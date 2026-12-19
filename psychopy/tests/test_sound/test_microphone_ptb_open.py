"""Tests for a Psychtoolbox microphone's stream: opening and closing it, sharing
it between device objects on the same device, and the thread which reads it.

Only one thing reads a stream (its reader thread, or with no polling interval
whoever polls), and it hands each block to every device object recording from
it, so that a recording fills with no window or frame loop polling. These run
without audio hardware: Psychtoolbox's streams are stood in for.
"""
import threading
import time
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
    # nor are streams, as they start, waited on for sound which these don't give, except in
    # the tests of that wait (see `BaseMicrophoneDevice._waitOutWarmUp`)
    monkeypatch.setattr(PsychtoolboxMicrophoneDevice, '_warmUpTimeout', 0)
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


# --- Waiting for the device to warm up ---
#
# A device starting up may give silence for a while: a webcam's microphone gave 0.96 s of
# samples of exactly 0, with the stream's position carrying on as usual, so a recording started
# then (by a camera recording straight after it's made, say) started silent. Starting the
# stream waits for sound instead.

def _silence(n=10):
    """A block of `n` samples of silence, as a read of a device warming up gives it."""
    return np.zeros((n, 1), dtype=np.float32), 0, 0, 1.0


class _WarmingUpStream(_FakeStream):
    """A stream whose reads give silence `silentReads` times each time it starts, then sound,
    or more silence if `silent` (as a muted microphone gives)."""

    silentReads = 0
    silent = False

    def start(self, **kwargs):
        self.pending = [_silence() for _ in range(self.silentReads)]
        return super().start(**kwargs)

    def get_audio_data(self, *args):
        if args:
            return None  # allocating the buffer
        if self.pending:
            return self.pending.pop(0)
        return _silence() if self.silent else _block()


@pytest.fixture
def warmingUp(fakeAudio, monkeypatch):
    """Have streams warm up as `_WarmingUpStream` does, and devices wait up to 1.5 s for them
    to. Gives the warnings logged."""
    fakeAudio.Stream = _WarmingUpStream
    monkeypatch.setattr(PsychtoolboxMicrophoneDevice, '_warmUpTimeout', 1.5)
    warnings = []
    monkeypatch.setattr(
        microphone_psychtoolbox.logging, 'warning',
        lambda msg, *args, **kwargs: warnings.append(msg))

    return warnings


def test_openWaitsForSound(warmingUp, monkeypatch):
    """Opening reads the stream until it gives sound, handing over what it reads as usual."""
    monkeypatch.setattr(_WarmingUpStream, 'silentReads', 3)
    device = _makeDevice()

    device.open()

    assert device.blocks == [10] * 4  # the silence, then the sound
    assert warmingUp == []


def test_openWaitsForSoundFromTheReader(warmingUp, monkeypatch):
    """With a thread reading the stream, opening has it read sooner than its polling interval
    would, so as to stop waiting as soon as there's sound."""
    monkeypatch.setattr(_WarmingUpStream, 'silentReads', 3)
    device = _makeDevice(pollingInterval=60.0)
    try:
        device.open()

        assert device.blocks == [10] * 4
        assert warmingUp == []
    finally:
        device.close()


def test_openWarnsAboutSilence(warmingUp, monkeypatch):
    """A device giving only silence (a muted microphone, or a virtual device with nothing
    playing into it) is waited for until the timeout, with a warning, and left started."""
    monkeypatch.setattr(_WarmingUpStream, 'silent', True)
    monkeypatch.setattr(PsychtoolboxMicrophoneDevice, '_warmUpTimeout', 0.1)
    device = _makeDevice()

    tStart = time.monotonic()
    device.open()

    assert time.monotonic() - tStart >= 0.1
    assert len(warmingUp) == 1 and "only silence" in warmingUp[0]
    assert device.isStarted and _isCapturing(device)


def test_openOnARunningStreamDoesntWait(warmingUp):
    """A device object opening a stream which another has running doesn't wait: the device is
    already running, so no longer warming up."""
    first, second = _makeDevice(), _makeDevice()
    first.open()
    first._stream.silent = True  # (so that waiting would wait the timeout out)

    second.open()

    assert second.blocks == []  # the stream wasn't read
    assert warmingUp == []


def test_startAfterStoppingWaitsForSoundAgain(warmingUp, monkeypatch):
    """A stream stopped (by the last device object using it stopping), then started again, is
    waited for again, as the device may have stopped with it."""
    monkeypatch.setattr(_WarmingUpStream, 'silentReads', 2)
    device = _makeDevice()
    device.open()
    device.stop()
    device.blocks.clear()

    device.start()

    assert device.blocks == [10] * 3
    assert warmingUp == []
