"""Tests for scheduling recordings with `psychopy.sound.Microphone`.

These run without a microphone: `Microphone` only works out when a recording
should start, in its device's timebase, and leaves it to the device to start
recording then. So the device is stood in for, and the clocks are frozen.
"""
import types

import numpy as np
import pytest

import psychopy.sound.microphone as micModule
from psychopy.sound.microphone import Microphone


DEVICE_NOW = 5.0  # the device's (frozen) clock during a test
# The (frozen) `psychopy.clock.getTime()` during a test, which `when` is given
# in. Far from DEVICE_NOW, so that mixing up the two clocks can't go unnoticed.
CLOCK_NOW = 1000.0


class _DeviceStandIn:
    """Stands in for a microphone device, which keeps time on its own clock."""

    def __init__(self):
        self.clients = []

    def _getTime(self):
        return DEVICE_NOW

    def bind(self, mic):
        self.clients.append(mic)


class _MicrophoneStandIn(Microphone):
    """A `Microphone` on a stand-in device, skipping the hardware setup (and
    saving clips on deletion) but keeping the real scheduling methods."""

    def __init__(self):
        self.device = _DeviceStandIn()
        self._tRecordingStartRequested = None
        self._tRecordingStopRequested = None

    def __del__(self):
        pass


class _FakeWindow:
    """Stands in for a Window: ``getFutureFlipTime(clock='now')`` returns the
    delay until the next flip, as `Window.getFutureFlipTime` does."""

    def __init__(self, flipIn):
        self.flipIn = flipIn

    def getFutureFlipTime(self, targetTime=0, clock=None):
        if clock == 'now':
            return self.flipIn
        return CLOCK_NOW + self.flipIn if clock == 'ptb' else 100.0 + self.flipIn


@pytest.fixture(autouse=True)
def frozenClock(monkeypatch):
    """Freeze the clock `Microphone` converts `when` from."""
    monkeypatch.setattr(
        micModule, "clock", types.SimpleNamespace(getTime=lambda: CLOCK_NOW))


def test_recordWithoutWhenStartsNow():
    mic = _MicrophoneStandIn()

    assert mic.record() == pytest.approx(DEVICE_NOW)
    assert mic in mic.device.clients


@pytest.mark.parametrize("delay", [0.0, 0.25, 3.0])
def test_recordWhenIsAbsoluteTime(delay):
    """``when`` is an absolute time, as for `Sound.play()`, and is converted to
    the device's own timebase."""
    mic = _MicrophoneStandIn()

    tStart = mic.record(when=CLOCK_NOW + delay)

    assert tStart == pytest.approx(DEVICE_NOW + delay)
    assert mic._tRecordingStartRequested == pytest.approx(DEVICE_NOW + delay)


@pytest.mark.parametrize("when", [0.0, CLOCK_NOW - 1.0])
def test_recordWhenAlreadyPassedStartsNow(when):
    """A time which has already passed (including 0) is not taken as a delay,
    so the device starts recording straight away."""
    mic = _MicrophoneStandIn()

    assert mic.record(when=when) <= DEVICE_NOW


def test_recordWhenWindowStartsOnNextFlip():
    mic = _MicrophoneStandIn()

    tStart = mic.record(when=_FakeWindow(0.0123))

    assert tStart == pytest.approx(DEVICE_NOW + 0.0123)


def test_recordStopTimeIsFromTheScheduledStart():
    mic = _MicrophoneStandIn()

    mic.record(when=CLOCK_NOW + 1.0, stopTime=2.0)

    assert mic._tRecordingStopRequested == pytest.approx(DEVICE_NOW + 3.0)


def test_startSchedulesLikeRecord():
    mic = _MicrophoneStandIn()

    assert mic.start(when=CLOCK_NOW + 0.5) == pytest.approx(DEVICE_NOW + 0.5)


# --- Recording through the sounddevice backend ---
#
# The sounddevice backend writes samples into the buffer of each `Microphone`
# bound to it from its stream callback, trimming the first block of each
# recording to the requested start time. These use a real `Microphone`, made
# the usual way (the stand-in above skips `__init__`, which hid a missing
# attribute), on a device whose stream is stood in for by calling its callback.

SAMPLE_RATE = 1000  # Hz, so one sample is one ms
BLOCK = 100  # samples per callback block
DEVICE_NAME = "testMicrophoneSoundDevice"
# AudioClip keeps samples within +/-1, so sample times (ms) are stored as
# (time - TIME_OFFSET) / TIME_SCALE
TIME_OFFSET = round(DEVICE_NOW * SAMPLE_RATE)
TIME_SCALE = 4096


@pytest.fixture
def soundDeviceMic(tmp_path):
    """A `Microphone` on a sounddevice backend device with no stream.

    Returns
    -------
    types.SimpleNamespace
        `mic` is the Microphone, `device` its device, and `feed(t0, n)` calls
        the device's callback with `n` blocks starting at device time `t0`.
        Each sample's value encodes its own time (see `_recordedTimes`), so
        recordings show which samples they hold.
    """
    from psychopy.hardware.manager import DeviceManager
    from psychopy.hardware.microphone.microphone_soundevice import \
        SoundDeviceMicrophoneDevice

    # a device which has had nothing opened (no stream, nothing to clean up)
    device = SoundDeviceMicrophoneDevice.__new__(SoundDeviceMicrophoneDevice)
    device._opening = device._closing = False
    device._sampleRateHz = SAMPLE_RATE
    device._clients = []
    device._rtBuffer = None
    device._getTime = lambda: DEVICE_NOW
    DeviceManager.devices[DEVICE_NAME] = device

    mic = Microphone(device=DEVICE_NAME, recordingFolder=tmp_path)

    def feed(t0, n=1):
        for i in range(n):
            tBlock = t0 + i * BLOCK / SAMPLE_RATE
            # each sample's value is its time in ms, scaled to fit in an AudioClip
            times = np.arange(BLOCK) + round(tBlock * SAMPLE_RATE)
            samples = ((times - TIME_OFFSET) / TIME_SCALE).astype(np.float32)
            device._callback(
                samples[:, np.newaxis], BLOCK,
                types.SimpleNamespace(inputBufferAdcTime=tBlock), None)

    yield types.SimpleNamespace(mic=mic, device=device, feed=feed)

    mic.clear()
    DeviceManager.devices.pop(DEVICE_NAME, None)


def _recordedTimes(mic):
    """Get the times (ms) of the samples in a Microphone's recording."""
    samples = mic.getRecording().samples[:, 0]

    return (np.round(samples * TIME_SCALE) + TIME_OFFSET).astype(int).tolist()


def test_soundDeviceRecordingReceivesSamples(soundDeviceMic):
    """A `Microphone` made the usual way can record from the sounddevice
    backend: its callback used to fail on every block, as `Microphone` didn't
    have the `_isRecording` flag the callback keeps on it."""
    mic, feed = soundDeviceMic.mic, soundDeviceMic.feed
    tNow = DEVICE_NOW * 1000  # ms

    mic.record()
    feed(DEVICE_NOW, n=3)
    mic.stop()

    assert _recordedTimes(mic) == list(range(int(tNow), int(tNow) + 3 * BLOCK))


def test_soundDeviceRecordingStartsWhenAsked(soundDeviceMic):
    """Samples from before the requested start are dropped from the block the
    start falls in."""
    mic, feed = soundDeviceMic.mic, soundDeviceMic.feed

    tStart = mic.record(when=CLOCK_NOW + 0.025)
    # the block the start falls in, then one more
    feed(DEVICE_NOW, n=2)
    mic.stop()

    times = _recordedTimes(mic)
    assert times[0] == round(tStart * SAMPLE_RATE)
    assert times[-1] == round(DEVICE_NOW * SAMPLE_RATE) + 2 * BLOCK - 1
    assert len(times) == 2 * BLOCK - 25


def test_soundDeviceSecondRecordingTrimsItsOwnStart(soundDeviceMic):
    """Each recording is trimmed to its own start, even when a recording is
    already in the buffer: the trim used to be kept until `getRecording()` and
    applied to the first block in the buffer, so a second recording's trim was
    taken off the first recording."""
    mic, feed = soundDeviceMic.mic, soundDeviceMic.feed
    tNow = round(DEVICE_NOW * SAMPLE_RATE)

    mic.record(when=CLOCK_NOW + 0.010)
    feed(DEVICE_NOW, n=1)
    mic.stop()
    # second recording, starting 30 ms into a block a second later
    soundDeviceMic.device._getTime = lambda: DEVICE_NOW + 1.0
    mic.record(when=CLOCK_NOW + 0.030)
    feed(DEVICE_NOW + 1.0, n=1)
    mic.stop()

    first = list(range(tNow + 10, tNow + BLOCK))
    second = list(range(tNow + 1000 + 30, tNow + 1000 + BLOCK))
    assert _recordedTimes(mic) == first + second
