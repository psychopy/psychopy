"""Tests for scheduling recordings with `psychopy.sound.Microphone`.

These run without a microphone: `Microphone` only works out when a recording
should start, in its device's timebase, and leaves it to the device to start
recording then. So the device is stood in for, and the clocks are frozen.
"""
import sys
import threading
import time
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
        self._bound = False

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


@pytest.fixture(autouse=True)
def noWarmUpWait(monkeypatch):
    """Don't have devices wait, as their streams start, for sound which
    stand-in streams don't give (see `BaseMicrophoneDevice._waitOutWarmUp`),
    except in the tests of that wait, which set it themselves."""
    from psychopy.hardware.microphone._base import BaseMicrophoneDevice
    monkeypatch.setattr(BaseMicrophoneDevice, "_warmUpTimeout", 0)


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

    assert mic.record(when=when) == pytest.approx(DEVICE_NOW)


@pytest.mark.parametrize("when", [0.0, CLOCK_NOW - 1.0, CLOCK_NOW - 2.5])
def test_recordStopTimeFromAPassedStartIsFromNow(when):
    """`stopTime` counts from the start, which for a time already passed is
    now: it used to count from the time passed, so the recording came out
    short by however long ago that was, or empty (`when=0` always was)."""
    mic = _MicrophoneStandIn()

    mic.record(when=when, stopTime=2.0)

    assert mic._tRecordingStopRequested == pytest.approx(DEVICE_NOW + 2.0)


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


# --- Recording through the microphone backends ---
#
# The sounddevice and Psychtoolbox backends write samples into the buffer of
# each `Microphone` bound to them, as blocks arrive from the stream (from the
# stream callback, or each `poll()`). Blocks are trimmed to the requested start
# and stop times. These use a real `Microphone`, made the usual way (the
# stand-in above skips `__init__`, which hid a missing attribute), on a device
# with no stream: blocks are handed to it as its stream would.

SAMPLE_RATE = 1000  # Hz, so one sample is one ms
BLOCK = 100  # samples per block
DEVICE_NAME = "testMicrophoneBackend"
# AudioClip keeps samples within +/-1, so sample times (ms) are stored as
# (time - TIME_OFFSET) / TIME_SCALE
TIME_OFFSET = round(DEVICE_NOW * SAMPLE_RATE)
TIME_SCALE = 4096
INPUT_LATENCY = 0.022  # s, as PortAudio reported for a WASAPI stream


def _blockSamples(tBlock, n=BLOCK):
    """Samples for a block captured from `tBlock`, each sample's value being
    its time in ms (scaled to fit in an AudioClip, see `_recordedTimes`)."""
    times = np.arange(n) + round(tBlock * SAMPLE_RATE)

    return ((times - TIME_OFFSET) / TIME_SCALE).astype(np.float32)[:, np.newaxis]


def _makeSoundDeviceDevice():
    """A sounddevice backend device with nothing opened, and a function giving
    it a block as its stream callback would."""
    from psychopy.hardware.microphone.microphone_soundevice import \
        SoundDeviceMicrophoneDevice

    device = SoundDeviceMicrophoneDevice.__new__(SoundDeviceMicrophoneDevice)
    device._opening = device._closing = False
    device._heardSound = False
    device._rtBuffer = None
    device._inputLatency = INPUT_LATENCY
    device._absLastBlockEndTime = float('-inf')
    device._stream = types.SimpleNamespace(active=True)
    device._resetBlockClock()
    device._getTime = lambda: DEVICE_NOW
    tNextBlock = [None]

    def giveBlock(samples, tBlock):
        # Tests skip ahead between blocks, where a real stream's follow on from
        # each other. The device counts samples to time blocks, so would take
        # a skip for lost samples, so start it counting again.
        if tNextBlock[0] is not None and abs(tBlock - tNextBlock[0]) > 1e-9:
            device._resetBlockClock()
        tNextBlock[0] = tBlock + len(samples) / SAMPLE_RATE
        # as a host API which timestamps blocks properly would: the block
        # arrives after it's been captured, with the time it was captured
        tArrived = tBlock + len(samples) / SAMPLE_RATE + INPUT_LATENCY
        device._callback(
            samples, len(samples),
            types.SimpleNamespace(currentTime=tArrived, inputBufferAdcTime=tBlock), None)

    return device, giveBlock


def _shareStream(device, stream, started=True):
    """Have a Psychtoolbox device record from a stand-in for a Psychtoolbox
    stream, as the only device object using it, with no thread reading it."""
    from psychopy.hardware.microphone.microphone_psychtoolbox import \
        _SharedStream

    shared = _SharedStream(stream)
    shared.devices.append(device)
    if started:
        shared.started.append(device)
    device._sharedStream = shared

    return shared


def _makePsychtoolboxDevice():
    """A Psychtoolbox backend device with nothing opened, and a function giving
    it a block as polling its stream would."""
    from psychopy.hardware.microphone.microphone_psychtoolbox import \
        PsychtoolboxMicrophoneDevice

    device = PsychtoolboxMicrophoneDevice.__new__(PsychtoolboxMicrophoneDevice)
    device._rtBuffer = None
    device._absLastBlockEndTime = float('-inf')
    device._isStarted = True
    device._pollingInterval = None  # read by hand
    device._tLastRead = None
    device._blockSecs = None
    device._resetClockDrift()
    # the real clock is Psychtoolbox's `GetSecs`, which isn't there when
    # Psychtoolbox isn't installed
    device._getTime = lambda: DEVICE_NOW
    pending = []

    def getAudioData():
        # `get_audio_data()` gives the samples, the position of the first in
        # the recording (in samples), overflow and the time the recording
        # started, with no samples if none have been captured since last time
        if pending:
            return pending.pop(0)
        return np.zeros((0, 1), dtype=np.float32), 0, 0, 0.0

    _shareStream(device, types.SimpleNamespace(
        _closed=False, get_audio_data=getAudioData))

    def queueBlock(samples, tBlock):
        """Leave a block in the stream, for the next poll to pick up."""
        pending.append((samples, round(tBlock * SAMPLE_RATE), 0, 0.0))

    def giveBlock(samples, tBlock):
        queueBlock(samples, tBlock)
        device.poll()

    giveBlock.queueBlock = queueBlock

    return device, giveBlock


@pytest.fixture(params=["sounddevice", "ptb"])
def backendMic(request, tmp_path):
    """A `Microphone` on a device of each streaming backend, with no stream.

    Returns
    -------
    types.SimpleNamespace
        `mic` is the Microphone, `device` its device, and `feed(t0, n)` gives
        the device `n` blocks starting at device time `t0`. Each sample's value
        encodes its own time (see `_recordedTimes`), so recordings show which
        samples they hold.
    """
    from psychopy.hardware.manager import DeviceManager

    if request.param == "sounddevice":
        device, giveBlock = _makeSoundDeviceDevice()
    else:
        device, giveBlock = _makePsychtoolboxDevice()
    device._sampleRateHz = SAMPLE_RATE
    device._clients = []
    DeviceManager.devices[DEVICE_NAME] = device

    mic = Microphone(device=DEVICE_NAME, recordingFolder=tmp_path)

    def feed(t0, n=1):
        for i in range(n):
            tBlock = t0 + i * BLOCK / SAMPLE_RATE
            giveBlock(_blockSamples(tBlock), tBlock)

    yield types.SimpleNamespace(
        mic=mic, device=device, feed=feed, giveBlock=giveBlock,
        backend=request.param)

    mic.clear()
    DeviceManager.devices.pop(DEVICE_NAME, None)


def _recordedTimes(mic):
    """Get the times (ms) of the samples in a Microphone's recording."""
    samples = mic.getRecording().samples[:, 0]

    return (np.round(samples * TIME_SCALE) + TIME_OFFSET).astype(int).tolist()


def _msRange(start, stop):
    """Times (ms) of the samples from `start` to `stop` ms after DEVICE_NOW."""
    return list(range(TIME_OFFSET + start, TIME_OFFSET + stop))


def test_recordingReceivesSamples(backendMic):
    """A `Microphone` made the usual way can record: the sounddevice callback
    used to fail on every block, as `Microphone` didn't have the
    `_isRecording` flag the callback keeps on it."""
    mic, feed = backendMic.mic, backendMic.feed

    mic.record()
    feed(DEVICE_NOW, n=3)
    mic.stop()

    assert _recordedTimes(mic) == _msRange(0, 3 * BLOCK)


def test_recordingStartsWhenAsked(backendMic):
    """Samples from before the requested start are dropped from the block the
    start falls in."""
    mic, feed = backendMic.mic, backendMic.feed

    mic.record(when=CLOCK_NOW + 0.025)
    # the block the start falls in, then one more
    feed(DEVICE_NOW, n=2)
    mic.stop()

    assert _recordedTimes(mic) == _msRange(25, 2 * BLOCK)


def test_secondRecordingTrimsItsOwnStart(backendMic):
    """Each recording is trimmed to its own start, even when a recording is
    already in the buffer: the trim used to be kept until `getRecording()` and
    applied to the first block in the buffer, so a second recording's trim was
    taken off the first recording."""
    mic, feed = backendMic.mic, backendMic.feed

    mic.record(when=CLOCK_NOW + 0.010)
    feed(DEVICE_NOW, n=1)
    mic.stop()
    # second recording, starting 30 ms into a block a second later
    backendMic.device._getTime = lambda: DEVICE_NOW + 1.0
    mic.record(when=CLOCK_NOW + 0.030)
    feed(DEVICE_NOW + 1.0, n=1)
    mic.stop()

    assert _recordedTimes(mic) == _msRange(10, BLOCK) + _msRange(1030, 1000 + BLOCK)


def test_recordingStopsWhenAsked(backendMic):
    """Samples from after the requested stop are dropped from the block the
    stop falls in, and later blocks aren't recorded: the whole block used to be
    kept, overshooting the stop by up to a block."""
    mic, feed = backendMic.mic, backendMic.feed

    mic.record(stopTime=0.150)
    # the stop falls in the second block, then two more which should be ignored
    feed(DEVICE_NOW, n=4)

    assert _recordedTimes(mic) == _msRange(0, 150)


def test_recordingStartsAndStopsInOneBlock(backendMic):
    mic, feed = backendMic.mic, backendMic.feed

    mic.record(when=CLOCK_NOW + 0.020, stopTime=0.050)
    feed(DEVICE_NOW, n=2)

    assert _recordedTimes(mic) == _msRange(20, 70)


@pytest.mark.parametrize("when", [0.0, CLOCK_NOW - 1.0])
def test_recordingFromAPassedStartLastsItsStopTime(backendMic, when):
    """A recording asked to start at a time already passed records from now
    for its whole `stopTime`, leaving out samples from before now still on
    their way from the device: `when=0` used to record nothing."""
    mic, feed = backendMic.mic, backendMic.feed

    mic.record(when=when, stopTime=0.150)
    # a block from before now, then on past the stop
    feed(DEVICE_NOW - 0.1, n=4)

    assert _recordedTimes(mic) == _msRange(0, 150)


def test_soundDeviceFlagsRecordingUntilStop(backendMic):
    """The sounddevice backend flags its clients as recording from their
    first block until their stop time (Camera reads this flag)."""
    if backendMic.backend != "sounddevice":
        pytest.skip("only the sounddevice backend sets `_isRecording`")
    mic, feed = backendMic.mic, backendMic.feed

    mic.record(stopTime=0.150)
    assert not mic._isRecording
    feed(DEVICE_NOW, n=1)
    assert mic._isRecording
    feed(DEVICE_NOW + 0.1, n=1)
    assert not mic._isRecording


# --- Timestamping sounddevice blocks ---

@pytest.fixture
def soundDeviceDevice():
    """A sounddevice backend device with nothing opened."""
    device, giveBlock = _makeSoundDeviceDevice()
    device._sampleRateHz = SAMPLE_RATE
    device._clients = []

    return device


def _timeInfo(currentTime, inputBufferAdcTime):
    return types.SimpleNamespace(
        currentTime=currentTime, inputBufferAdcTime=inputBufferAdcTime)


def test_blockStartTrustsPlausibleTimestamp(soundDeviceDevice):
    """A timestamp from before the block could have arrived is used as is."""
    tArrived = DEVICE_NOW + 0.5
    tAdc = tArrived - 0.137

    assert soundDeviceDevice._estimateBlockStartTime(_timeInfo(tArrived, tAdc), BLOCK) == tAdc


@pytest.mark.parametrize("tAdcFromArrival", [
    BLOCK / SAMPLE_RATE,  # after it arrived, as WASAPI reports it
    -BLOCK / SAMPLE_RATE / 2,  # before it arrived, but too late to hold a whole block
    None,  # not reported (0)
])
def test_blockStartEstimatedFromImpossibleTimestamp(soundDeviceDevice, tAdcFromArrival):
    """A timestamp the block couldn't have been captured by is replaced with
    one from when it arrived, the input latency and the block's length."""
    tArrived = DEVICE_NOW + 0.5
    tAdc = 0.0 if tAdcFromArrival is None else tArrived + tAdcFromArrival

    tStart = soundDeviceDevice._estimateBlockStartTime(_timeInfo(tArrived, tAdc), BLOCK)

    assert tStart == pytest.approx(tArrived - INPUT_LATENCY - BLOCK / SAMPLE_RATE)


def test_blockStartWithoutCallbackTime(soundDeviceDevice):
    """A host API which doesn't give the time of the callback either is
    timed by the device's own clock, which PortAudio's is the same as."""
    tStart = soundDeviceDevice._estimateBlockStartTime(_timeInfo(0.0, 0.0), BLOCK)

    assert tStart == pytest.approx(DEVICE_NOW - INPUT_LATENCY - BLOCK / SAMPLE_RATE)


def test_blockStartIgnoresCaptureTimeWithoutCallbackTime(soundDeviceDevice):
    """Without the time of the callback, there's no telling which clock a
    capture time is on, so it isn't used."""
    tStart = soundDeviceDevice._estimateBlockStartTime(_timeInfo(0.0, 0.3), BLOCK)

    assert tStart == pytest.approx(DEVICE_NOW - INPUT_LATENCY - BLOCK / SAMPLE_RATE)


# PortAudio's PulseAudio host API timestamps blocks on a clock of its own,
# which starts at 0 with the stream, drifts from the host's, and jitters.

STREAM_CLOCK_BEHIND = 1792.3  # s, as far as the host had been up (measured)


def _giveStreamClockBlocks(device, tHost, tStream):
    """Give a device blocks whose callbacks were called at the times `tHost`
    on its clock and `tStream` on the stream's, each captured a block and the
    input latency before that, and get the times the device puts them at."""
    tBlocks = []
    for host, stream in zip(tHost, tStream):
        device._getTime = lambda: host
        tBlocks.append(device._estimateBlockStartTime(
            _timeInfo(stream, stream - BLOCK_SECS - INPUT_LATENCY), BLOCK))

    return np.array(tBlocks)


def test_blockStartOnTheStreamsOwnClock(soundDeviceDevice):
    """Timestamps on a clock of the stream's own are converted to the
    device's."""
    tHost = DEVICE_NOW + np.arange(20) * BLOCK_SECS

    tBlocks = _giveStreamClockBlocks(soundDeviceDevice, tHost, tHost - STREAM_CLOCK_BEHIND)

    np.testing.assert_allclose(
        tBlocks, tHost - BLOCK_SECS - INPUT_LATENCY, rtol=0, atol=1e-9)


def test_blockStartFollowsTheStreamClockDrifting(soundDeviceDevice):
    """The stream's clock drifts from the device's, so how far off it is
    goes on being followed, where it jitters around that."""
    drift = 91e-6  # as measured
    tHost = DEVICE_NOW + np.arange(3000) * BLOCK_SECS  # 5 min
    jitter = np.random.default_rng(0).normal(0, 0.0019, len(tHost))
    tStream = tHost - STREAM_CLOCK_BEHIND - drift * (tHost - DEVICE_NOW) + jitter

    tBlocks = _giveStreamClockBlocks(soundDeviceDevice, tHost, tStream)

    # off by the jitter, not by the 27 ms the clock drifted, give or take what
    # averaging over 20 blocks leaves of the jitter (real callbacks come much
    # more often) and lags behind the drift (0.2 ms)
    error = (tBlocks - (tHost - BLOCK_SECS - INPUT_LATENCY) - jitter)[100:]
    assert abs(np.mean(error)) < 0.0003
    assert np.std(error) < 0.0005
    assert np.max(np.abs(error)) < 0.002


def test_streamClockOffsetLeavesOutHeldUpCallbacks(soundDeviceDevice):
    """A callback held up reads the device's clock late, which isn't the
    stream's clock being further off, whether it's the first or a later one."""
    tHost = DEVICE_NOW + np.arange(40) * BLOCK_SECS
    tStream = tHost - STREAM_CLOCK_BEHIND
    heldUp = np.zeros(len(tHost))
    heldUp[[0, 20]] = 0.150

    tBlocks = _giveStreamClockBlocks(soundDeviceDevice, tHost + heldUp, tStream)

    np.testing.assert_allclose(
        tBlocks[1:], tHost[1:] - BLOCK_SECS - INPUT_LATENCY, rtol=0, atol=1e-9)


def test_sameClockFoundAfterHeldUpCallback(soundDeviceDevice):
    """A stream whose first callback was held up for longer than
    `_sameClockTolerance` is found to be on the device's clock from the next,
    and its timestamps are used as they are from then on."""
    device = soundDeviceDevice
    tHost = DEVICE_NOW + np.arange(10) * BLOCK_SECS
    heldUp = np.zeros(len(tHost))
    heldUp[0] = device._sameClockTolerance + 0.5

    tBlocks = _giveStreamClockBlocks(device, tHost + heldUp, tHost)

    assert device._streamClockSame
    np.testing.assert_allclose(
        tBlocks[1:], tHost[1:] - BLOCK_SECS - INPUT_LATENCY, rtol=0, atol=1e-9)


def test_streamClockFoundAgainWhenReopened(soundDeviceDevice):
    """Each stream's clock is found out from its own callbacks."""
    device = soundDeviceDevice
    tHost = DEVICE_NOW + np.arange(5) * BLOCK_SECS
    _giveStreamClockBlocks(device, tHost, tHost)
    device._resetStreamClock()

    tBlocks = _giveStreamClockBlocks(device, tHost, tHost - STREAM_CLOCK_BEHIND)

    np.testing.assert_allclose(
        tBlocks, tHost - BLOCK_SECS - INPUT_LATENCY, rtol=0, atol=1e-9)


# Each block's own timestamp is only as good as the time its callback was
# called, which varies, so blocks are timed by counting samples instead, at
# the rate and from the start a fit to the timestamps gives.

BLOCK_SECS = BLOCK / SAMPLE_RATE


def _giveTimedBlocks(device, tTrue, jitter=None, overflow=False):
    """Give a device blocks captured at the times `tTrue`, with no
    `inputBufferAdcTime` (as WASAPI, in effect), their callbacks called late by
    `jitter`, and get the times the device puts them at."""
    if jitter is None:
        jitter = np.zeros(len(tTrue))
    status = types.SimpleNamespace(input_overflow=overflow)

    return np.array([
        device._getBlockStartTime(
            _timeInfo(t + BLOCK_SECS + INPUT_LATENCY + j, 0.0), BLOCK, status)
        for t, j in zip(tTrue, jitter)])


def test_blockTimesCountSamples(soundDeviceDevice):
    """Blocks follow on from each other steadily, where the callbacks don't:
    once the first second has been averaged over, only the small nudges which
    keep the count to the timestamps are left."""
    tTrue = DEVICE_NOW + np.arange(40) * BLOCK_SECS
    jitter = np.random.default_rng(0).uniform(0, 0.002, len(tTrue))

    tBlocks = _giveTimedBlocks(soundDeviceDevice, tTrue, jitter)

    # the callbacks come up to 2 ms early or late on the last
    assert np.max(np.abs(np.diff(jitter))) > 0.0015
    assert np.max(np.abs(np.diff(tBlocks)[10:] - BLOCK_SECS)) < 0.0002


def test_blockTimesAverageOutJitter(soundDeviceDevice):
    """Where the blocks are put is averaged over their timestamps, so ends up
    much closer to when they were captured than the timestamps are."""
    tTrue = DEVICE_NOW + np.arange(60) * BLOCK_SECS
    # callbacks 1 ms early and late by turns, about their usual time
    jitter = np.where(np.arange(len(tTrue)) % 2, -0.001, 0.001)

    tBlocks = _giveTimedBlocks(soundDeviceDevice, tTrue, jitter)

    assert np.max(np.abs(tBlocks - tTrue)[30:]) < 0.0002


def test_blockTimesFollowDrift(soundDeviceDevice):
    """The sound card's clock drifts from the host's, which counting samples
    alone would drift with."""
    drift = 200e-6  # the sound card runs this much slow
    tTrue = DEVICE_NOW + np.arange(200) * BLOCK_SECS * (1 + drift)

    tBlocks = _giveTimedBlocks(soundDeviceDevice, tTrue)

    # counting alone would be 4 ms out by the end
    assert abs(tBlocks[-1] - tTrue[-1]) < 0.0005


def test_blockTimesKeepSteadyThroughJitter(soundDeviceDevice):
    """A recording's length is how far the times counting puts its first and
    last samples at are apart, so those times should go on as steadily as the
    samples do. Kept to the timestamps by averaging them over a second, they
    moved with the timestamps' jitter (by 30 us SD over half a second, live,
    which put half of 0.5 s recordings more than a sample out); now the count
    goes on at the rate a fit to the timestamps gives, which follows the
    drift, from a start averaged over much longer."""
    drift = 100e-6
    tTrue = DEVICE_NOW + np.arange(900) * BLOCK_SECS * (1 + drift)
    # callbacks late by up to 2 ms (0.6 ms SD, as measured)
    jitter = np.random.default_rng(0).uniform(0, 0.002, len(tTrue))

    tBlocks = _giveTimedBlocks(soundDeviceDevice, tTrue, jitter)

    # from 30 s on, no half second is further than 0.1 ms from the drift's
    # (it was up to 0.32 ms) ...
    halfSecond = tBlocks[305:] - tBlocks[300:-5] - 5 * BLOCK_SECS * (1 + drift)
    assert np.max(np.abs(halfSecond)) < 0.0001
    # ... and the blocks are within 0.2 ms of when they were captured, as the
    # timestamps have them on average (it was up to 0.38 ms)
    assert np.max(np.abs(tBlocks - tTrue - 0.001)[300:]) < 0.0002


def test_heldUpCallbackLeftOut(soundDeviceDevice):
    """A callback which was held up doesn't put its block (or later ones)
    late."""
    tTrue = DEVICE_NOW + np.arange(20) * BLOCK_SECS
    jitter = np.zeros(len(tTrue))
    jitter[10] = 0.030

    tBlocks = _giveTimedBlocks(soundDeviceDevice, tTrue, jitter)

    np.testing.assert_allclose(tBlocks, tTrue, rtol=0, atol=1e-6)


@pytest.mark.parametrize("overflow", [False, True])
def test_countMovesOnWhenSamplesGoMissing(soundDeviceDevice, overflow):
    """Blocks which keep arriving the same amount away from where counting
    puts them mean samples went missing, whether or not there's an overflow
    to say so, and the count is moved on by that much."""
    device = soundDeviceDevice
    nOff = device._blockTimeMaxErrorBlocks
    _giveTimedBlocks(device, DEVICE_NOW + np.arange(10) * BLOCK_SECS)
    # 37 ms of samples lost
    tAfter = DEVICE_NOW + 10 * BLOCK_SECS + 0.037 + np.arange(nOff + 5) * BLOCK_SECS

    tBlocks = _giveTimedBlocks(device, tAfter, overflow=overflow)

    # taken for held up callbacks, until there are enough in a row
    np.testing.assert_allclose(
        tBlocks[:nOff - 1], tAfter[:nOff - 1] - 0.037, rtol=0, atol=1e-6)
    np.testing.assert_allclose(tBlocks[nOff - 1:], tAfter[nOff - 1:], rtol=0, atol=1e-6)


def test_countMovesOnByWholeBlocks(soundDeviceDevice):
    """Samples go missing a block at a time (with WASAPI, when the stream's
    buffer holds a whole number of blocks), so the count moves on by whole
    blocks, not by however far the jittery timestamps put the step, and the
    count is as exact after the loss as it was before."""
    device = soundDeviceDevice
    nOff = device._blockTimeMaxErrorBlocks
    _giveTimedBlocks(device, DEVICE_NOW + np.arange(10) * BLOCK_SECS)
    # two blocks lost, the callbacks after it 2 ms late and 1 ms early by
    # turns, so the step looks 2 ms longer than it was
    tAfter = DEVICE_NOW + 12 * BLOCK_SECS + np.arange(nOff + 5) * BLOCK_SECS
    jitter = np.tile([0.002, -0.001], len(tAfter))[:len(tAfter)]

    tBlocks = _giveTimedBlocks(device, tAfter, jitter)

    # exact from the block the step was found at, then nudged a little by
    # averaging in the jittery timestamps as usual
    assert tBlocks[nOff - 1] == pytest.approx(tAfter[nOff - 1], abs=1e-6)
    np.testing.assert_allclose(tBlocks[nOff:], tAfter[nOff:], rtol=0, atol=0.0003)


def test_heldUpCallbacksCatchingUpLeftOut(soundDeviceDevice):
    """Callbacks held up for several blocks then come all at once, each block
    less late than the one before, which isn't samples going missing."""
    tTrue = DEVICE_NOW + np.arange(30) * BLOCK_SECS
    tArrived = tTrue + BLOCK_SECS + INPUT_LATENCY
    # blocks 10-15 held up until block 15 arrived
    jitter = np.zeros(len(tTrue))
    jitter[10:16] = tArrived[15] - tArrived[10:16]

    tBlocks = _giveTimedBlocks(soundDeviceDevice, tTrue, jitter)

    np.testing.assert_allclose(tBlocks, tTrue, rtol=0, atol=1e-6)


def test_heldUpCallbacksThenSamplesMissing(soundDeviceDevice):
    """Samples go missing when callbacks are held up for longer than the
    stream's buffer: the count only moves on once they've caught up."""
    device = soundDeviceDevice
    nOff = device._blockTimeMaxErrorBlocks
    _giveTimedBlocks(device, DEVICE_NOW + np.arange(10) * BLOCK_SECS)
    # a block lost, then the next 4 come all at once
    tAfter = DEVICE_NOW + 11 * BLOCK_SECS + np.arange(10) * BLOCK_SECS
    tArrived = tAfter + BLOCK_SECS + INPUT_LATENCY
    jitter = np.zeros(len(tAfter))
    jitter[:4] = tArrived[3] - tArrived[:4]

    tBlocks = _giveTimedBlocks(device, tAfter, jitter)

    # the count moves on once 3 steady blocks are seen: blocks 3, 4 and 5
    nSettled = 3 + nOff - 1
    np.testing.assert_allclose(
        tBlocks[:nSettled], tAfter[:nSettled] - BLOCK_SECS, rtol=0, atol=1e-6)
    np.testing.assert_allclose(tBlocks[nSettled:], tAfter[nSettled:], rtol=0, atol=1e-6)


def test_recordingWithWASAPITimestamps(tmp_path, soundDeviceDevice):
    """With blocks timestamped as WASAPI does (one block after they arrive),
    a recording still holds exactly the samples between its start and stop:
    taking those timestamps as they were, it was given samples from about 50 ms
    earlier than asked for, or missed its start if that block arrived before
    recording began."""
    from psychopy.hardware.manager import DeviceManager

    device = soundDeviceDevice
    DeviceManager.devices[DEVICE_NAME] = device
    try:
        mic = Microphone(device=DEVICE_NAME, recordingFolder=tmp_path)
        mic.record(stopTime=0.150)
        # blocks captured from 50 ms before the start, each arriving a block
        # plus the input latency after it began, timestamped a block later
        for i in range(-5, 30):
            tBlock = DEVICE_NOW + i * BLOCK / SAMPLE_RATE / 10
            n = BLOCK // 10
            tArrived = tBlock + n / SAMPLE_RATE + INPUT_LATENCY
            device._callback(
                _blockSamples(tBlock, n), n,
                _timeInfo(tArrived, tArrived + n / SAMPLE_RATE), None)

        assert _recordedTimes(mic) == _msRange(0, 150)
    finally:
        mic.clear()
        DeviceManager.devices.pop(DEVICE_NAME, None)


def test_countMovesOnByTheStepMeasured(soundDeviceDevice):
    """Core Audio drops however much was captured while the callback was held
    up, not whole blocks, and timestamps blocks to within 0.01 ms. A step
    that close to a whole number of blocks was rounded to it all the same,
    which put the count up to half a block out (2 ms, with 4 ms blocks)."""
    device = soundDeviceDevice
    nOff = device._blockTimeMaxErrorBlocks
    _giveTimedBlocks(device, DEVICE_NOW + np.arange(10) * BLOCK_SECS)
    # a block and 1.5 ms lost
    tAfter = DEVICE_NOW + 11 * BLOCK_SECS + 0.0015 + np.arange(nOff + 5) * BLOCK_SECS

    tBlocks = _giveTimedBlocks(device, tAfter)

    np.testing.assert_allclose(tBlocks[nOff - 1:], tAfter[nOff - 1:], rtol=0, atol=1e-6)


# --- Samples going missing from a recording ---
#
# The count moved on when samples went missing, so blocks after the loss were
# timed right, but the recording went without the samples: it came out short
# by as much, and everything after the loss early, as against when it was
# captured (27.6 ms short, two losses in a 10 s camera recording, measured).
# The blocks which showed the loss went to the recording timed by the old
# count too, so were in the wrong place, which a stop among them would take.

def _streamBlocks(device, tBlocks, lateBy=None):
    """Give a device blocks captured at `tBlocks`, timestamped as a host API
    which timestamps them properly would, unless `lateBy` (s) is given for a
    block: then its callback was held up by that much, and it's timestamped
    only by when that was, as WASAPI does."""
    for i, tBlock in enumerate(tBlocks):
        tArrived = tBlock + BLOCK_SECS + INPUT_LATENCY
        if lateBy is not None and lateBy[i]:
            timeInfo = _timeInfo(tArrived + lateBy[i], 0.0)
        else:
            timeInfo = _timeInfo(tArrived, tBlock)
        device._callback(_blockSamples(tBlock), BLOCK, timeInfo, None)


def _recordingOf(cam):
    """Get the samples in a client's recording as times (ms), with `None`
    for silence (so a sample captured at DEVICE_NOW reads as silence too)."""
    samples = np.concatenate(cam._recordingBuffer)[:, 0]
    times = (np.round(samples * TIME_SCALE) + TIME_OFFSET).astype(int)

    return [None if value == 0 else int(t) for value, t in zip(samples, times)]


def _withSilence(*parts):
    """Times (ms) a recording should hold: `(start, stop)` for samples
    captured from `start` to `stop` ms, and an `int` for that much silence."""
    times = []
    for part in parts:
        times += [None] * part if isinstance(part, int) else _msRange(*part)

    return times


def test_missingSamplesFilledWithSilence():
    device, _ = _makeStreamingDevice("sounddevice")
    cam = _makeCameraClient(device, DEVICE_NOW + 0.050, DEVICE_NOW + 1.250)
    # samples from 500 to 537 ms lost
    tBlocks = np.concatenate([
        DEVICE_NOW + np.arange(5) * BLOCK_SECS,
        DEVICE_NOW + 0.537 + np.arange(8) * BLOCK_SECS])

    _streamBlocks(device, tBlocks)

    assert _recordingOf(cam) == _withSilence((50, 500), 37, (537, 1250))


def test_stopAmongBlocksShowingMissingSamples():
    """The blocks which showed samples going missing go to the recording
    where they were captured, so a stop among them cuts it in the right
    place."""
    device, _ = _makeStreamingDevice("sounddevice")
    cam = _makeCameraClient(device, DEVICE_NOW + 0.050, DEVICE_NOW + 0.600)
    tBlocks = np.concatenate([
        DEVICE_NOW + np.arange(5) * BLOCK_SECS,
        DEVICE_NOW + 0.537 + np.arange(8) * BLOCK_SECS])

    _streamBlocks(device, tBlocks)

    assert _recordingOf(cam) == _withSilence((50, 500), 37, (537, 600))


def test_heldUpCallbackNotTakenForMissingSamples():
    """A block held back as it might show samples going missing, but whose
    callback was only held up, goes to the recording as it was."""
    device, _ = _makeStreamingDevice("sounddevice")
    cam = _makeCameraClient(device, DEVICE_NOW + 0.050, DEVICE_NOW + 0.950)
    tBlocks = DEVICE_NOW + np.arange(10) * BLOCK_SECS
    lateBy = np.zeros(len(tBlocks))
    lateBy[5] = 0.030

    _streamBlocks(device, tBlocks, lateBy)

    assert _recordingOf(cam) == _withSilence((50, 950))
    assert not device._heldBlocks


def test_heldBackBlocksWaitedFor():
    """A block held back hasn't reached the clients, which those waiting for
    the end of a recording wait on."""
    device, _ = _makeStreamingDevice("sounddevice")
    _makeCameraClient(device, DEVICE_NOW, None)
    tBlocks = DEVICE_NOW + np.arange(6) * BLOCK_SECS
    lateBy = np.zeros(len(tBlocks))
    lateBy[5] = 0.030

    _streamBlocks(device, tBlocks, lateBy)

    assert len(device._heldBlocks) == 1
    assert device._absLastBlockEndTime == pytest.approx(DEVICE_NOW + 5 * BLOCK_SECS)


def test_heldBackBlocksPassedOnWhenCountStartsAgain():
    """Blocks held back when the count starts again (a new stream) go to the
    clients as they were timed, rather than being lost."""
    device, _ = _makeStreamingDevice("sounddevice")
    cam = _makeCameraClient(device, DEVICE_NOW + 0.050, None)
    tBlocks = DEVICE_NOW + np.arange(6) * BLOCK_SECS
    lateBy = np.zeros(len(tBlocks))
    lateBy[5] = 0.030
    _streamBlocks(device, tBlocks, lateBy)

    device._resetBlockClock()

    assert _recordingOf(cam) == _withSilence((50, 600))
    assert not device._heldBlocks


# --- Stopping a Microphone ---
#
# `Microphone.stop()` used to unbind from the device straight away, so the end
# of the recording, still on its way from the device, was lost: about 100 ms
# with Psychtoolbox (its polling interval) and 30 ms with sounddevice. Its
# `stopTime` did nothing either, as the stop time was cleared along with it.
# Now it sets the stop time and stays bound, and `getRecording()` waits for the
# end to arrive before unbinding.

def _setDeviceTime(device, t):
    """Move a stand-in device's clock to `t` s after DEVICE_NOW."""
    device._getTime = lambda: DEVICE_NOW + t


def _deliverLater(backendMic, t0, n=1):
    """Have the device deliver `n` blocks from `t0` only once something waits
    for them: left in the Psychtoolbox stream for a poll to pick up, or given
    to the sounddevice callback from another thread shortly.

    Returns
    -------
    callable
        Call once done, to wait for any thread used to finish.
    """
    times = [t0 + i * BLOCK / SAMPLE_RATE for i in range(n)]
    if backendMic.backend == "ptb":
        for tBlock in times:
            backendMic.giveBlock.queueBlock(_blockSamples(tBlock), tBlock)
        return lambda: None

    def giveBlocks():
        for tBlock in times:
            backendMic.giveBlock(_blockSamples(tBlock), tBlock)

    thread = threading.Timer(0.05, giveBlocks)
    thread.start()
    return thread.join


def test_stopKeepsTheEndOfTheRecording(backendMic):
    """Samples from before the stop which arrive after it are kept."""
    mic, device, feed = backendMic.mic, backendMic.device, backendMic.feed

    mic.record()
    feed(DEVICE_NOW)
    _setDeviceTime(device, 0.150)
    mic.stop()
    # the rest of the recording arrives after `stop()`
    feed(DEVICE_NOW + 0.1, n=2)

    assert _recordedTimes(mic) == _msRange(0, 150)


def test_getRecordingWaitsForTheEnd(backendMic):
    """`getRecording()` straight after `stop()` waits for the end of the
    recording to arrive from the device."""
    mic, device, feed = backendMic.mic, backendMic.device, backendMic.feed

    mic.record()
    feed(DEVICE_NOW)
    _setDeviceTime(device, 0.150)
    mic.stop()
    done = _deliverLater(backendMic, DEVICE_NOW + 0.1)
    try:
        assert _recordedTimes(mic) == _msRange(0, 150)
    finally:
        done()
    # it's all arrived, so the device has no more to give it
    assert mic not in device._clients


def test_getRecordingWhileRecordingDoesntWait(backendMic):
    """A recording can be looked at while it's going, including before a
    scheduled stop."""
    mic, device, feed = backendMic.mic, backendMic.device, backendMic.feed

    mic.record(stopTime=1.0)
    feed(DEVICE_NOW)

    tStart = time.monotonic()
    assert _recordedTimes(mic) == _msRange(0, 100)
    assert time.monotonic() - tStart < 0.25
    assert mic in device._clients


def test_stopTimeIsFromNow(backendMic):
    """`stop(stopTime=...)` stops that many seconds after it's called (it used
    to be ignored)."""
    mic, device, feed = backendMic.mic, backendMic.device, backendMic.feed

    mic.record()
    _setDeviceTime(device, 0.100)
    mic.stop(stopTime=0.050)
    feed(DEVICE_NOW, n=3)

    assert _recordedTimes(mic) == _msRange(0, 150)


def test_stopKeepsAnEarlierStop(backendMic):
    """Stopping after a stop already due, or already passed (Builder stops
    once in the frame loop and again at the end of the routine), doesn't
    extend the recording."""
    mic, device, feed = backendMic.mic, backendMic.device, backendMic.feed

    mic.record(stopTime=0.120)
    _setDeviceTime(device, 0.150)
    mic.stop()
    _setDeviceTime(device, 0.300)
    mic.stop()
    feed(DEVICE_NOW, n=4)

    assert _recordedTimes(mic) == _msRange(0, 120)


def test_stopWithoutRecordingDoesNothing(backendMic):
    mic, device = backendMic.mic, backendMic.device

    mic.stop()

    assert mic._tRecordingStopRequested is None
    assert mic not in device._clients


def test_recordBeforeTheLastRecordingIsCollected(backendMic):
    """Recording again before the end of the last recording was collected
    leaves that end out, and doesn't bind to the device twice."""
    mic, device, feed = backendMic.mic, backendMic.device, backendMic.feed

    mic.record()
    feed(DEVICE_NOW)
    _setDeviceTime(device, 0.150)
    mic.stop()
    _setDeviceTime(device, 0.400)
    mic.record()
    # the end of the first recording, then the second
    feed(DEVICE_NOW + 0.1, n=4)

    assert [c for c in device._clients if c is mic] == [mic]
    # (the buffer holds the first recording until it is banked or cleared)
    assert _recordedTimes(mic) == _msRange(0, 100) + _msRange(400, 500)


def test_clearCollectsTheEndOfAStoppedRecording(backendMic):
    """Clearing after `stop()` waits for the end of the recording, so it
    doesn't turn up in the cleared buffer afterwards."""
    mic, device, feed = backendMic.mic, backendMic.device, backendMic.feed

    mic.record()
    feed(DEVICE_NOW)
    _setDeviceTime(device, 0.150)
    mic.stop()
    done = _deliverLater(backendMic, DEVICE_NOW + 0.1)
    try:
        mic.clear()
    finally:
        done()
    feed(DEVICE_NOW + 0.2)

    assert mic._recordingBuffer == []
    assert mic not in device._clients


def test_closeUnbindsAStoppedRecording(backendMic):
    """Closing lets the device close, although the end of the recording
    wasn't collected."""
    mic, device, feed = backendMic.mic, backendMic.device, backendMic.feed
    device.close = lambda: None

    mic.record()
    feed(DEVICE_NOW)
    _setDeviceTime(device, 0.150)
    mic.stop()
    mic.close()

    assert mic not in device._clients


# --- Saving clips at the end of an experiment ---
#
# `saveClips()` banks any unfinished recording before saving. It used to bank
# even when there was none, so `getRecording()` warned "No audio data in
# recording buffer." at the end of every Builder experiment, which banks each
# recording itself and calls `saveClips()` twice on exit. The second call also
# logged saving 0 clips for every tag the first had saved.

def _collectLogged(monkeypatch, level):
    """List the messages logged at a level (e.g. "warning") from now on."""
    messages = []
    monkeypatch.setattr(
        micModule.logging, level, lambda msg, *args, **kwargs: messages.append(msg))

    return messages


def _bankLikeBuilder(backendMic, tag):
    """Record, stop and bank a recording, as a Builder experiment does."""
    mic, device, feed = backendMic.mic, backendMic.device, backendMic.feed
    mic.record(stopTime=0.150)
    feed(DEVICE_NOW, n=2)
    _setDeviceTime(device, 0.200)
    mic.stop()
    mic.bank(tag=tag)


def test_saveClipsWithNothingUnfinishedDoesntWarn(backendMic, monkeypatch, tmp_path):
    mic = backendMic.mic
    warnings = _collectLogged(monkeypatch, "warning")
    _bankLikeBuilder(backendMic, "trial")

    mic.saveClips()
    mic.saveClips()  # (on exit, as well as when the data were saved)

    assert warnings == []
    assert [p.name for p in tmp_path.glob("*.wav")] == [mic.getClipFilename("trial")]


def test_saveClipsAgainDoesntLogSavingNothing(backendMic, monkeypatch):
    """Saving again (on exit) used to log "Saving 0 audio clips" for each tag
    saved the first time."""
    mic = backendMic.mic
    infos = _collectLogged(monkeypatch, "info")
    _bankLikeBuilder(backendMic, "trial")

    mic.saveClips()
    mic.saveClips()

    assert [msg for msg in infos if msg.startswith("Saving ")] == [
        "Saving 1 audio clips with tag trial"]


def test_saveClipsSavesAnUnfinishedRecording(backendMic, tmp_path):
    """A recording still going (e.g. the experiment was ended in the middle of
    it) is saved."""
    mic, feed = backendMic.mic, backendMic.feed
    mic.record()
    feed(DEVICE_NOW, n=2)

    mic.saveClips()

    assert [p.name for p in tmp_path.glob("*.wav")] == [mic.getClipFilename("unfinished")]


def test_saveClipsSavesARecordingCollectedButNotBanked(backendMic, tmp_path):
    """A stopped recording looked at with `getRecording()`, but not banked, is
    saved."""
    mic, device, feed = backendMic.mic, backendMic.device, backendMic.feed
    mic.record(stopTime=0.150)
    feed(DEVICE_NOW, n=2)
    _setDeviceTime(device, 0.200)
    mic.getRecording()

    mic.saveClips()

    assert [p.name for p in tmp_path.glob("*.wav")] == [mic.getClipFilename("unfinished")]


# --- Waiting for the end of a recording ---
#
# Samples reach a client some time after they're captured, so when a recording
# stops the last of them are still on their way. `waitForSamples()` holds on
# until they've arrived. The Camera relies on this: it used to stop the device
# instead, which cut the tail off its audio (and, with Psychtoolbox, left the
# stream stopped, so the next recording got no audio at all).

def _queueBlocks(device, giveBlock, t0, n=1):
    """Leave `n` blocks from `t0` in a Psychtoolbox stand-in's stream, as
    captured but not yet polled."""
    for i in range(n):
        tBlock = t0 + i * BLOCK / SAMPLE_RATE
        giveBlock.queueBlock(_blockSamples(tBlock), tBlock)


def test_waitForSamplesWhenAlreadyDelivered(backendMic):
    mic, device, feed = backendMic.mic, backendMic.device, backendMic.feed

    mic.record(stopTime=0.150)
    feed(DEVICE_NOW, n=2)

    assert device.waitForSamples(mic._tRecordingStopRequested, timeout=0.0)
    assert _recordedTimes(mic) == _msRange(0, 150)


def test_waitForSamplesPollsPsychtoolboxTail():
    """The end of a recording still in the Psychtoolbox stream is polled out
    of it, rather than waiting on the polling thread."""
    device, giveBlock = _makePsychtoolboxDevice()
    device._sampleRateHz = SAMPLE_RATE
    device._clients = []
    client = _ClientStandIn(DEVICE_NOW, DEVICE_NOW + 0.150)
    device.bind(client)

    giveBlock(_blockSamples(DEVICE_NOW), DEVICE_NOW)
    _queueBlocks(device, giveBlock, DEVICE_NOW + 0.1)

    assert device.waitForSamples(client._tRecordingStopRequested, timeout=0.5)
    assert client.recordedTimes() == _msRange(0, 150)


def test_waitForSamplesWaitsForSoundDeviceCallback():
    """The end of a recording arrives from the sounddevice stream callback, on
    another thread, while waiting."""
    device, giveBlock = _makeSoundDeviceDevice()
    device._sampleRateHz = SAMPLE_RATE
    device._clients = []
    client = _ClientStandIn(DEVICE_NOW, DEVICE_NOW + 0.150)
    device.bind(client)

    giveBlock(_blockSamples(DEVICE_NOW), DEVICE_NOW)
    tLast = DEVICE_NOW + 0.1
    callback = threading.Timer(
        0.05, giveBlock, args=(_blockSamples(tLast), tLast))
    callback.start()
    try:
        assert device.waitForSamples(
            client._tRecordingStopRequested, timeout=2.0)
    finally:
        callback.join()

    assert client.recordedTimes() == _msRange(0, 150)


def test_waitForSamplesTimesOut(backendMic):
    """A stream which delivers nothing doesn't hold things up past the
    timeout."""
    device = backendMic.device

    tStart = time.monotonic()
    assert not device.waitForSamples(DEVICE_NOW - 1.0, timeout=0.05)
    assert time.monotonic() - tStart < 1.0


def test_waitForSamplesFromStoppedStream(backendMic):
    """A stream which isn't running won't deliver anything, so isn't waited
    on."""
    device = backendMic.device
    if backendMic.backend == "sounddevice":
        device._stream.active = False
    else:
        device._isStarted = False

    tStart = time.monotonic()
    assert not device.waitForSamples(DEVICE_NOW - 1.0, timeout=5.0)
    assert time.monotonic() - tStart < 1.0


class _ClientStandIn:
    """Stands in for a client bound to a device (e.g. a Camera), holding the
    attributes devices write recordings into."""

    def __init__(self, tStart, tStop):
        self._tRecordingStartRequested = tStart
        self._tRecordingStopRequested = tStop
        self._recordingBuffer = []
        self._nRecordedFrames = 0
        self._isRecording = False

    def recordedTimes(self):
        samples = np.concatenate(self._recordingBuffer)[:, 0]
        return (np.round(samples * TIME_SCALE) + TIME_OFFSET).astype(int).tolist()


# --- Restarting a stopped Psychtoolbox stream ---

def _makeStoppablePsychtoolboxDevice(active):
    """A Psychtoolbox device whose (open) stream is stopped, or running if
    `active`, counting the times it is started."""
    from psychopy.hardware.microphone.microphone_psychtoolbox import \
        PsychtoolboxMicrophoneDevice

    device = PsychtoolboxMicrophoneDevice.__new__(PsychtoolboxMicrophoneDevice)
    device._device = types.SimpleNamespace(deviceIndex=0)
    device._isStarted = False
    device._pollingInterval = None
    device._absRecStartTime = -1.0
    starts = []

    def start(**kwargs):
        starts.append(kwargs)
        return DEVICE_NOW

    _shareStream(device, types.SimpleNamespace(
        _closed=False, status={'Active': int(active)}, start=start), started=False)

    return device, starts


def test_startRestartsStoppedStream():
    """`start()` used to leave a stream `stop()` had stopped as it was, since
    it was still open, so nothing more was captured."""
    device, starts = _makeStoppablePsychtoolboxDevice(active=False)

    assert device.start() == DEVICE_NOW
    assert len(starts) == 1
    assert device.isStarted


def test_stopThenStartRestartsStream():
    """`stop()` then `start()` leaves the stream running. Psychtoolbox reports
    a stream it is stopping in the background as still active, so `stop()`
    has to wait for it to stop, or `start()` takes it for running."""
    device, giveBlock = _makePsychtoolboxDevice()
    device._sampleRateHz = SAMPLE_RATE
    device._clients = []
    device._device = types.SimpleNamespace(deviceIndex=0)
    stream = device._stream
    stream.status = {'Active': 1}

    def stop(block_until_stopped=1, **kwargs):
        # only a blocking stop is over by the time it returns
        stream.status = {'Active': 0 if block_until_stopped else 1}
        return 0.0, 0.0, 0, 0.0

    def start(**kwargs):
        stream.status = {'Active': 1}
        return DEVICE_NOW

    stream.stop, stream.start = stop, start

    device.stop()
    assert not device.isStarted
    device.start()
    assert device.isStarted


def test_startLeavesRunningStreamAlone():
    """A stream which is already running (started by another device object
    sharing it) isn't started again."""
    device, starts = _makeStoppablePsychtoolboxDevice(active=True)

    device.start()
    assert starts == []


# --- A Psychtoolbox stream failing to start, stop or be read ---
#
# Device objects sharing a stream are listed as getting its samples while
# they're started, and the last of them to stop stops it. One left listed when
# the stream failed to start for it kept the stream running for ever, as it
# wasn't started, so never stopped. One left started when the stream failed to
# stop for it never started again, so got no more samples.

class _PsychPortAudioError(Exception):
    """Stands in for an error from PsychPortAudio."""


class _FlakyStream:
    """Stands in for a Psychtoolbox stream, stopped until started, which fails
    to do whatever `fail` is set to: 'start', 'stop' or 'read'."""

    def __init__(self):
        self._closed = False
        self.status = {'Active': 0}
        self.fail = None
        self.starts = 0

    def _maybeFail(self, what):
        if self.fail == what:
            raise _PsychPortAudioError(f"Failed to {what} the stream")

    def start(self, **kwargs):
        self._maybeFail('start')
        self.starts += 1
        self.status = {'Active': 1}
        return DEVICE_NOW

    def stop(self, **kwargs):
        self._maybeFail('stop')
        self.status = {'Active': 0}
        return 0.0, 0.0, 0, 0.0

    def get_audio_data(self):
        self._maybeFail('read')
        return np.zeros((0, 1), dtype=np.float32), 0, 0, 0.0


def _devicesOnFlakyStream(n=1):
    """`n` Psychtoolbox device objects, not started, sharing a `_FlakyStream`
    (with no thread reading it), the stream, and what shares it."""
    from psychopy.hardware.microphone.microphone_psychtoolbox import \
        PsychtoolboxMicrophoneDevice

    stream = _FlakyStream()
    devices = []
    for _ in range(n):
        device = PsychtoolboxMicrophoneDevice.__new__(PsychtoolboxMicrophoneDevice)
        device._device = types.SimpleNamespace(deviceIndex=0)
        device._isStarted = False
        device._pollingInterval = None
        device._absRecStartTime = -1.0
        device._getTime = lambda: DEVICE_NOW
        devices.append(device)
    shared = _shareStream(devices[0], stream, started=False)
    for device in devices[1:]:
        shared.devices.append(device)
        device._sharedStream = shared

    return devices, stream, shared


def test_streamFailingToStartLeavesTheDeviceOut():
    (device,), stream, shared = _devicesOnFlakyStream()
    stream.fail = 'start'

    with pytest.raises(_PsychPortAudioError):
        device.start()

    assert not device.isStarted
    assert shared.started == []


def test_streamFailingToStartForOneDeviceStillStops():
    """The stream stops once those which did start have stopped."""
    (failed, other), stream, shared = _devicesOnFlakyStream(2)
    stream.fail = 'start'
    with pytest.raises(_PsychPortAudioError):
        failed.start()
    stream.fail = None

    other.start()
    other.stop()

    assert shared.started == []
    assert stream.status == {'Active': 0}


def test_streamFailingToStartCanBeStartedAgain():
    (device,), stream, shared = _devicesOnFlakyStream()
    stream.fail = 'start'
    with pytest.raises(_PsychPortAudioError):
        device.start()
    stream.fail = None

    device.start()

    assert device.isStarted
    assert stream.starts == 1


@pytest.mark.parametrize("fail", ['stop', 'read'])
def test_streamFailingToStopLeavesTheDeviceStopped(fail):
    (device,), stream, shared = _devicesOnFlakyStream()
    device.start()
    stream.fail = fail

    with pytest.raises(_PsychPortAudioError):
        device.stop()

    assert not device.isStarted
    assert shared.started == []


def test_streamFailingToStopCanBeStartedAgain():
    """A later `start()` starts the device object getting samples again (and
    the stream, if it did stop)."""
    (device,), stream, shared = _devicesOnFlakyStream()
    device.start()
    stream.fail = 'stop'
    with pytest.raises(_PsychPortAudioError):
        device.stop()
    stream.fail = None

    device.start()

    assert device.isStarted
    assert shared.started == [device]


# --- A closed Psychtoolbox device ---

def test_streamStatusOfAClosedDevice():
    """`streamStatus` is `None` once the device is closed, as documented,
    rather than raising since the stream is no longer kept."""
    (device,), stream, shared = _devicesOnFlakyStream()
    device._sharedStream = None  # as `close()` leaves it

    assert device.streamStatus is None


def test_latencyBiasOfAClosedDevice():
    from psychopy.sound.exceptions import AudioStreamError

    (device,), stream, shared = _devicesOnFlakyStream()
    device._sharedStream = None  # as `close()` leaves it

    assert device.latencyBias is None
    with pytest.raises(AudioStreamError):
        device.latencyBias = 0.01


# --- The Camera as a client of a microphone ---

def _makeCameraClient(mic, tStart, tStop):
    """A Camera with nothing opened, recording from `tStart` to `tStop` on
    `mic`, bound to it if it streams to its clients."""
    from psychopy.hardware.camera import Camera

    cam = Camera.__new__(Camera)
    cam.mic = mic
    cam._tRecordingStartRequested = tStart
    cam._tRecordingStopRequested = tStop
    cam._recordingBuffer = []
    cam._nRecordedFrames = 0
    cam._tFirstAudioSample = -1.0
    # no video: no frames have been recorded, and the video side has finished
    cam._recordingRequested = False
    cam._tRecordingStart = -1.0
    cam._tLastRecordedFrame = -1.0
    cam._capture = None
    cam._movieWriterLock = threading.RLock()
    cam._movieWriter = None
    if hasattr(mic, 'bind'):
        mic.bind(cam)

    return cam


def test_cameraAudioHasTheEndOfTheRecording():
    """The Camera's audio track runs to the stop time, although the last of
    it was still in the stream when the recording stopped."""
    device, giveBlock = _makePsychtoolboxDevice()
    device._sampleRateHz = SAMPLE_RATE
    device._clients = []
    cam = _makeCameraClient(device, DEVICE_NOW, DEVICE_NOW + 0.150)

    giveBlock(_blockSamples(DEVICE_NOW), DEVICE_NOW)
    _queueBlocks(device, giveBlock, DEVICE_NOW + 0.1)

    audio = cam._getRecordedAudio()
    times = (np.round(audio.samples[:, 0] * TIME_SCALE) + TIME_OFFSET)
    assert times.astype(int).tolist() == _msRange(0, 150)


@pytest.mark.parametrize("backend", ["sounddevice", "ptb"])
def test_cameraStopLeavesStreamingMicRunning(backend):
    """Stopping the Camera leaves a microphone which streams to its clients
    running: it stops adding to the Camera's buffer at the stop time anyway,
    and stopping it would cut off samples on their way, and other clients."""
    if backend == "sounddevice":
        device, _ = _makeSoundDeviceDevice()
    else:
        device, _ = _makePsychtoolboxDevice()
    device._clients = []
    stops = []
    device.stop = lambda *args, **kwargs: stops.append(kwargs)

    cam = _makeCameraClient(device, DEVICE_NOW, None)
    cam._getTime = lambda: DEVICE_NOW
    cam._whenToLocalTime = lambda when: DEVICE_NOW + 1.0

    cam.stop(when=CLOCK_NOW + 1.0)

    assert stops == []
    assert cam._tRecordingStopRequested == DEVICE_NOW + 1.0


def test_cameraStopStopsOtherMics():
    """A microphone which records device-side is still told when to stop."""
    stops = []
    mic = types.SimpleNamespace(
        stop=lambda *args, **kwargs: stops.append(kwargs))

    cam = _makeCameraClient(mic, DEVICE_NOW, None)
    cam._getTime = lambda: DEVICE_NOW
    cam._whenToLocalTime = lambda when: DEVICE_NOW + 1.0

    cam.stop(when=CLOCK_NOW + 1.0)

    assert stops == [{'stopTime': DEVICE_NOW + 1.0}]


# --- When the Camera's audio counts as started ---
#
# `Camera._isAudioRecording()` used to take the device saying it was started as
# the audio having started. A Psychtoolbox device says so whenever its stream
# runs, so the Camera counted its audio as started before anything for the
# recording had arrived (or, with a stopped stream, at all).

def _makeStreamingDevice(backend):
    """A device of a streaming backend, with nothing opened, and a function
    giving it a block as its stream would."""
    if backend == "sounddevice":
        device, giveBlock = _makeSoundDeviceDevice()
    else:
        device, giveBlock = _makePsychtoolboxDevice()
    device._sampleRateHz = SAMPLE_RATE
    device._clients = []

    return device, giveBlock


def _bufferTimes(buffer):
    """Get the times (ms) of the samples in a client's recording buffer."""
    samples = np.concatenate(buffer)[:, 0]

    return (np.round(samples * TIME_SCALE) + TIME_OFFSET).astype(int).tolist()


@pytest.mark.parametrize("backend", ["sounddevice", "ptb"])
def test_cameraAudioStartsWithItsSamples(backend):
    device, giveBlock = _makeStreamingDevice(backend)
    cam = _makeCameraClient(device, DEVICE_NOW, None)

    # (the Psychtoolbox stand-in says its stream is started throughout)
    assert not cam._isAudioRecording()
    giveBlock(_blockSamples(DEVICE_NOW), DEVICE_NOW)
    assert cam._isAudioRecording()


@pytest.mark.parametrize("backend", ["sounddevice", "ptb"])
def test_cameraAudioNotStartedBeforeTheRecording(backend):
    """Samples from before the requested start don't count."""
    device, giveBlock = _makeStreamingDevice(backend)
    cam = _makeCameraClient(device, DEVICE_NOW + 0.5, None)

    giveBlock(_blockSamples(DEVICE_NOW), DEVICE_NOW)
    assert not cam._isAudioRecording()


def test_cameraAudioStartPollsPsychtoolbox():
    """Samples waiting in the Psychtoolbox stream count, without waiting for
    its polling interval."""
    device, giveBlock = _makeStreamingDevice("ptb")
    cam = _makeCameraClient(device, DEVICE_NOW, None)

    giveBlock.queueBlock(_blockSamples(DEVICE_NOW), DEVICE_NOW)
    assert cam._isAudioRecording()


@pytest.mark.parametrize("isRecording, isStarted, expected", [
    (True, False, True),
    (False, True, True),
    (False, False, False),
])
def test_cameraAudioStartFromDeviceSideMic(isRecording, isStarted, expected):
    """A microphone which records device-side says whether it is recording."""
    mic = types.SimpleNamespace(isRecording=isRecording, isStarted=isStarted)
    cam = _makeCameraClient(mic, DEVICE_NOW, None)

    assert cam._isAudioRecording() == expected


@pytest.mark.parametrize("backend", ["sounddevice", "ptb"])
def test_cameraRecordLeavesOutAudioFromBetweenRecordings(backend):
    """The Camera stays bound to its microphone between recordings. While
    `record()` resets for the next one, the device kept writing to it with
    the last recording's start and no stop, so audio from between the
    recordings got into the new one (and counted as its audio starting)."""
    import collections
    from psychopy.hardware.camera import CAMERA_MODE_VIDEO

    device, giveBlock = _makeStreamingDevice(backend)
    device.record = lambda **kwargs: None
    # the last recording, stopped at 150 ms
    cam = _makeCameraClient(device, DEVICE_NOW, DEVICE_NOW + 0.150)
    cam._isStarted = True
    cam._isRecording = False
    cam._frameStore = collections.deque()
    cam._usageMode = CAMERA_MODE_VIDEO
    cam._getTime = lambda: DEVICE_NOW + 0.4
    cam._whenToLocalTime = lambda when: DEVICE_NOW + 0.4

    def openMovieFileWriter():
        # the microphone delivers a block from between the recordings while
        # `record()` is part way through
        giveBlock(_blockSamples(DEVICE_NOW + 0.2), DEVICE_NOW + 0.2)

    cam._openMovieFileWriter = openMovieFileWriter

    cam.record()
    assert not cam._isAudioRecording()
    giveBlock(_blockSamples(DEVICE_NOW + 0.4), DEVICE_NOW + 0.4)

    assert _bufferTimes(cam._recordingBuffer) == _msRange(400, 500)


# --- When a recording's audio began ---
#
# The Camera lines its audio track up with its video track. For that it has to
# know when the first sample of its recording was captured, which is the
# requested start if the stream was already running then, but later if not.

@pytest.mark.parametrize("backend", ["sounddevice", "ptb"])
def test_firstSampleTimeIsTheRequestedStart(backend):
    device, giveBlock = _makeStreamingDevice(backend)
    cam = _makeCameraClient(device, DEVICE_NOW + 0.030, None)

    giveBlock(_blockSamples(DEVICE_NOW), DEVICE_NOW)
    assert cam._tFirstAudioSample == pytest.approx(DEVICE_NOW + 0.030)

    # and later blocks leave it where it is
    giveBlock(_blockSamples(DEVICE_NOW + 0.1), DEVICE_NOW + 0.1)
    assert cam._tFirstAudioSample == pytest.approx(DEVICE_NOW + 0.030)


@pytest.mark.parametrize("backend", ["sounddevice", "ptb"])
def test_firstSampleTimeWhenStreamStartedLate(backend):
    """The stream's first block came after the requested start."""
    device, giveBlock = _makeStreamingDevice(backend)
    cam = _makeCameraClient(device, DEVICE_NOW, None)

    giveBlock(_blockSamples(DEVICE_NOW + 0.2), DEVICE_NOW + 0.2)
    assert cam._tFirstAudioSample == pytest.approx(DEVICE_NOW + 0.2)


@pytest.mark.parametrize("backend", ["sounddevice", "ptb"])
def test_firstSampleTimeNotSetBeforeTheRecording(backend):
    device, giveBlock = _makeStreamingDevice(backend)
    cam = _makeCameraClient(device, DEVICE_NOW + 0.5, None)

    giveBlock(_blockSamples(DEVICE_NOW), DEVICE_NOW)
    assert cam._tFirstAudioSample == -1.0


@pytest.mark.parametrize("backend", ["sounddevice", "ptb"])
def test_cameraAudioStartsAtTheFirstFrame(backend):
    """The audio track was saved from the requested start, and the video
    track from the first frame after it, so the sound led the picture."""
    device, giveBlock = _makeStreamingDevice(backend)
    cam = _makeCameraClient(device, DEVICE_NOW, None)
    cam._tRecordingStart = DEVICE_NOW + 0.025  # the first frame

    giveBlock(_blockSamples(DEVICE_NOW), DEVICE_NOW)
    giveBlock(_blockSamples(DEVICE_NOW + 0.1), DEVICE_NOW + 0.1)

    audio = cam._getRecordedAudio()
    times = (np.round(audio.samples[:, 0] * TIME_SCALE) + TIME_OFFSET)
    assert times.astype(int).tolist() == _msRange(25, 200)


# --- Psychtoolbox clock drift ---
#
# Psychtoolbox counts samples from when its stream started at the nominal
# sample rate, so its times drifted with the sound card's clock: 2.3 ms a
# minute, measured. The drift is measured by how late each read of the stream
# is, which goes up with it. Here the blocks are long (100 ms), so the drift is
# made larger to match.

def _readDriftingStream(nBlocks, drift, lostAt=None, lostSecs=0.0, seed=0):
    """Have a Psychtoolbox device read a stream whose clock runs `drift` slow,
    one block at a time, each read a random time (up to a block) after the
    block arrived. If `lostAt` is given, `lostSecs` of samples go missing
    before that block, without Psychtoolbox counting them.

    Returns
    -------
    tuple
        The device, and the times each block really ended and the device put
        its end at.
    """
    device, giveBlock = _makeStreamingDevice("ptb")
    device._stream.status = {'BufferSize': BLOCK}
    clock = [DEVICE_NOW]
    device._getTime = lambda: clock[0]
    rng = np.random.default_rng(seed)

    tTrueEnds, tDeviceEnds = [], []
    for k in range(nBlocks):
        tCounted = DEVICE_NOW + k * BLOCK_SECS  # where counting puts it
        lost = lostSecs if lostAt is not None and k >= lostAt else 0.0
        tTrue = DEVICE_NOW + (k * BLOCK_SECS + lost) * (1 + drift)
        tTrueEnd = tTrue + BLOCK_SECS * (1 + drift)
        clock[0] = tTrueEnd + rng.uniform(0, BLOCK_SECS)  # when it's read
        giveBlock(_blockSamples(tCounted), tCounted)
        tTrueEnds.append(tTrueEnd)
        tDeviceEnds.append(device._absLastBlockEndTime)

    return device, np.array(tTrueEnds), np.array(tDeviceEnds)


def test_psychtoolboxTimesFollowDrift():
    drift = 500e-6
    device, tTrue, tDevice = _readDriftingStream(2000, drift)

    # counting alone would be 100 ms out by the end (up to 9 ms seen, over
    # 30 random seeds)
    assert abs(tDevice[-1] - tTrue[-1]) < 0.020
    assert device._clockDrift == pytest.approx(drift, rel=0.2)


def test_psychtoolboxTimesWithoutDrift():
    """A stream which doesn't drift isn't made to."""
    device, tTrue, tDevice = _readDriftingStream(2000, 0.0)

    # (up to 5 ms seen, at any point, over 30 random seeds)
    assert np.max(np.abs(tDevice - tTrue)) < 0.010


def test_psychtoolboxDriftUncertainAtFirst():
    """Before there are enough reads to tell the drift from how late each read
    happened to be, the correction is held back, rather than making the times
    worse than leaving them."""
    drift = 500e-6
    device, tTrue, tDevice = _readDriftingStream(20, drift)

    # the drift has moved them by 1 ms so far
    assert np.max(np.abs(tDevice - tTrue)) < 0.003


def test_psychtoolboxSamplesGoingMissing():
    """Samples which go missing, without Psychtoolbox counting them, would put
    every block after them early, and would throw out the measure of the drift
    if taken into it."""
    drift = 500e-6
    device, tTrue, tDevice = _readDriftingStream(
        2000, drift, lostAt=1000, lostSecs=0.25)

    assert abs(tDevice[-1] - tTrue[-1]) < 0.020
    assert device._clockDrift == pytest.approx(drift, rel=0.2)


def _readBeatingStream(secs, seed, drift=33e-6):
    """Have a Psychtoolbox device read a stream as it really is read: 10 ms
    blocks, read every 100.2-100.6 ms, so how late each read is goes up and
    down by a block over a few seconds as the reads beat against the blocks
    (matched to logged reads: the same spread, and how it carries over from
    one read to the next). Gives the device, and the position of each read
    with the drift taken out and the stretches fitted as of then."""
    device, _ = _makeStreamingDevice("ptb")
    device._blockSecs = 0.01
    rng = np.random.default_rng(seed)
    period = 0.1002 + rng.uniform(0, 0.0004)
    t = DEVICE_NOW + rng.uniform(0.05, 0.15)
    log = []
    while t - DEVICE_NOW < secs:
        # samples are read up to the last block which had arrived by then
        delay = 0.002 + abs(rng.normal(0, 0.001))
        endPos = np.floor((t - DEVICE_NOW - delay) / (0.01 * (1 + drift))) * 0.01
        device._measureClockDrift(DEVICE_NOW, endPos, t)
        log.append((endPos, device._clockDrift, device._driftNSegments))
        t += period + rng.normal(0, 0.00015)

    return device, np.array(log)


@pytest.mark.parametrize("seed", [2, 19])
def test_psychtoolboxDriftNotTakenFromReadsBeating(seed):
    """A few seconds of reads beating against the blocks can't be told from a
    drift of hundreds of ppm, which was taken out (seen live, 274 ppm 6 s into
    a stream whose drift was 33), putting times further out than not taking
    any out would."""
    drift = 33e-6
    device, log = _readBeatingStream(60.0, seed, drift)
    pos, taken = log[:, 0], log[:, 1]

    # no worse than not taking any drift out, by more than 0.1 ms (it was by
    # 3 ms, 6 s in, for both seeds)
    assert np.max(np.abs(pos * (taken - drift)) - np.abs(pos * drift)) < 0.0001


@pytest.mark.parametrize("seed", [14, 61])
def test_psychtoolboxReadsBeatingAreNotSamplesGoingMissing(seed):
    """Reads off a fit whose slope was far out early on were taken to mean
    samples went missing, which split the stream, and the stretches' sawtooth
    of how late reads are was fitted as hundreds of ppm (split 3 and 4 times
    in the first 12 s, after which times were 4 and 12 ms out)."""
    device, log = _readBeatingStream(60.0, seed)

    assert device._driftNSegments == 1
    assert device._streamTimeOffset == 0.0


def test_psychtoolboxDriftMeasuredAfreshForNewStream():
    """A stream started again counts from its new start, so its drift is
    measured from there."""
    device, tTrue, tDevice = _readDriftingStream(500, 500e-6)
    assert device._clockDrift != 0.0

    device._measureClockDrift(DEVICE_NOW + 100.0, 0.1, DEVICE_NOW + 100.2)

    assert device._clockDrift == 0.0
    assert device._streamTimeOffset == 0.0


# The drift taken out at a position is the position times the drift, so a
# change in the measure of it moves every sample from there on, and a recording
# straddling one came out the wrong length (up to 0.5 ms for 0.5 s recordings,
# measured). While a client is recording, it keeps the times it started with,
# and only the rate they go on at follows the measure, slowly at first.

def _recordWhileDriftChanges(tChange, drift, tStart=6.0, tStop=7.0):
    """Have a Psychtoolbox device stream blocks to a client recording from
    `tStart` to `tStop` (6 to 7 s), with the measure of the drift going from
    none to `drift` from the block after `tChange` on. Gives the device and
    how many samples the client got."""
    device, giveBlock = _makeStreamingDevice("ptb")
    client = types.SimpleNamespace(
        _tRecordingStartRequested=tStart, _tRecordingStopRequested=tStop,
        _recordingBuffer=[], _nRecordedFrames=0)
    device.bind(client)

    def measure(captureStartTime, endPositionSecs, tRead):
        device._clockDrift = drift if endPositionSecs > tChange + BLOCK_SECS else 0.0
    device._measureClockDrift = measure

    for k in range(40):
        tBlock = DEVICE_NOW + k * BLOCK_SECS
        giveBlock(_blockSamples(tBlock), tBlock)

    return device, client._nRecordedFrames


def test_psychtoolboxRecordingKeepsToOneTimeline():
    """A change in the measure of the drift partway through a recording
    doesn't move its samples' times, so it has the samples it asked for."""
    # taken out at once, the change would move the blocks after it by 13 ms
    device, nRecorded = _recordWhileDriftChanges(6.5, 2000e-6)

    assert nRecorded == round(1.0 * SAMPLE_RATE)


def test_psychtoolboxTimesCatchUpOutsideRecordings():
    """Once nothing is recording, the times are put where the measure of the
    drift puts them straight away."""
    device, _ = _recordWhileDriftChanges(6.5, 2000e-6)
    pos = DEVICE_NOW + 40 * BLOCK_SECS

    # the last blocks came after the recording
    assert device._getStreamTime(0.0, pos) == pytest.approx(pos * (1 + 2000e-6), abs=1e-9)


@pytest.mark.parametrize("drift, tStart, tStop", [
    (2000e-6, 6.005, 7.0),  # moved 12 ms later: starts in the samples before
    (-2000e-6, 5.5, 5.995),  # moved 12 ms earlier: stops in the samples read
])
def test_psychtoolboxTimesNotMovedAtARecordingsEdge(drift, tStart, tStop):
    """The times aren't put where the drift puts them at a read whose first
    sample is outside a recording as the times are, but inside it as they'd
    be put. Moving them took the samples between from the recording (timed
    and left out before it started, as they were), or gave it the ones after
    its stop: 9 and 7 samples here, up to 5 live."""
    # the block from 6 s is the first read with the drift measured
    device, nRecorded = _recordWhileDriftChanges(5.95, drift, tStart, tStop)

    assert nRecorded == round((tStop - tStart) * SAMPLE_RATE)


def _correctWhileRecording(drift, tStart, tEnd, startPos=None):
    """Have a Psychtoolbox device take out the drift as measured at each
    position (`drift`, a function of it), read every 0.1 s up to `tEnd`, with
    a client recording from `tStart` on (from `startPos` in the stream, if
    given: before the stream, for a recording asked to start then). Gives the
    positions and the drift taken out at each."""
    device, _ = _makeStreamingDevice("ptb")
    positions = np.arange(0.1, tEnd + 0.05, 0.1)
    if startPos is None:
        startPos = tStart
    corrections = []
    for pos in positions:
        device._clockDrift = drift(pos)
        device._updateDriftCorrection(
            pos, recordingStart=(tStart, startPos) if pos > tStart else None)
        corrections.append(device._getStreamTime(0.0, pos) - pos)

    return positions, np.array(corrections)


def test_psychtoolboxLongRecordingTakesUpDrift():
    """A recording from the start of the stream takes up the drift once it's
    measured (35 s in, as it was live), where it was still 1.2 ms out a
    minute later, and took minutes to catch up."""
    drift = 33e-6
    positions, corrections = _correctWhileRecording(
        lambda pos: drift if pos >= 35.0 else 0.0, 0.5, 300.0)
    behind = corrections - (positions - 0.5) * drift
    assert behind[positions < 35.0].min() < -0.001  # 1.1 ms by then

    assert np.max(np.abs(behind[positions >= 60.0])) < 1e-6


@pytest.mark.parametrize("startPos", [
    -1e5,  # asked to start at 0, when the computer started (as `GetSecs` has it)
    -50.0,  # bound since before the stream was started again
])
def test_psychtoolboxRecordingStartedBeforeStreamDoesntRunAway(startPos):
    """A recording asked to start before the stream's samples began is taken
    to start where the device first gave it samples, as a recording from the
    start of the stream would. Taken to start when it was asked to, the
    difference between the drift and the rate the times go on at was
    multiplied by how long before that was, and the times ran away once the
    drift was measured (by 200 ms a second, live)."""
    drift = 33e-6

    def measured(pos):
        return drift if pos >= 55.0 else 0.0

    positions, corrections = _correctWhileRecording(
        measured, 0.3, 70.0, startPos=startPos)
    _, fromStream = _correctWhileRecording(measured, 0.3, 70.0, startPos=0.3)

    # as one from the start of the stream, to within what starting a read
    # (0.1 s) earlier makes (they were 3 s out by the end, for a start time
    # of 0)
    np.testing.assert_allclose(corrections, fromStream, rtol=0, atol=1e-5)
    assert np.max(np.abs(corrections)) < 0.003


def test_psychtoolboxRecordingKeepsItsStart():
    """A recording keeps the times it started with, and goes on at the drift
    measured since, rather than moving to where the drift puts them from the
    start of the stream: that would change its length by the difference (here
    by 1 ms, as much as it could catch up)."""
    positions, corrections = _correctWhileRecording(
        lambda pos: 30e-6 if pos < 101.0 else 40e-6, 100.0, 110.0)

    # 3 ms at its start, and 40 ppm of its 10 s since
    assert corrections[-1] == pytest.approx(0.003 + 10.0 * 40e-6, abs=1e-6)


# --- sounddevice stream latency ---
#
# With WASAPI, 'low' latency (a 22 ms buffer) dropped 8-20 ms of audio every
# few minutes without saying so; 0.05 s (60 ms) dropped none. The extra room
# doesn't hold samples up, so blocks are still timed by the latency a 'low'
# stream has: using the bigger stream's put them 38 ms early.

LOW_LATENCY = 0.022  # as PortAudio gave a 'low' WASAPI stream


def _openSoundDeviceDevice(monkeypatch, hostAPIName="Windows WASAPI", probeFails=False,
                           feed=None, **kwargs):
    """Make a sounddevice backend device on stand-in streams, and get the
    streams it opened. `feed`, if given, is called with a stream as it starts,
    to give its callback blocks (see `_feedBlocks`)."""
    import sounddevice
    from psychopy.hardware.microphone.microphone_soundevice import \
        SoundDeviceMicrophoneDevice
    from psychopy.sound.audiodevice import AudioDeviceInfo

    streams = []

    class _InputStream:
        def __init__(self, **settings):
            if probeFails and settings['latency'] == 'low' and 'callback' not in settings:
                raise RuntimeError("device busy")
            self.settings = settings
            # as WASAPI gave: the request plus a 10 ms period, 22 ms at least
            requested = settings['latency']
            self.latency = LOW_LATENCY if isinstance(requested, str) else \
                max(LOW_LATENCY, requested + 0.010)
            self.active = self.closed = False
            streams.append(self)

        def start(self):
            self.active = True
            if feed is not None:
                feed(self)

        def stop(self):
            self.active = False

        def close(self):
            self.closed = True

    monkeypatch.setattr(sounddevice, "InputStream", _InputStream)
    device = SoundDeviceMicrophoneDevice(
        index=AudioDeviceInfo(
            deviceIndex=3, deviceName="testMicrophone", hostAPIName=hostAPIName,
            inputChannels=1),
        **kwargs)

    return device, streams


@pytest.mark.parametrize("hostAPIName", ["Windows WASAPI", "Core Audio"])
def test_soundDeviceStreamLatencyDefaultWithRoom(monkeypatch, hostAPIName):
    """WASAPI and Core Audio drop samples when the callback is held up for
    longer than 'low' leaves room for (Core Audio: 7 ms, about 10 times a
    minute while a camera recorded), so get 0.05 s."""
    device, streams = _openSoundDeviceDevice(monkeypatch, hostAPIName=hostAPIName)
    probe, stream = streams

    assert stream.settings['latency'] == 0.05 and stream.active
    # a 'low' stream was opened (not started) just to ask its latency, before
    # the stream, which may have the device to itself
    assert probe.settings['latency'] == 'low'
    assert probe.closed and not probe.active
    assert device._inputLatency == LOW_LATENCY


@pytest.mark.parametrize("hostAPIName", [
    "MME", "Windows DirectSound", "Windows WDM-KS", "ALSA",
])
def test_soundDeviceStreamLatencyDefaultElsewhere(monkeypatch, hostAPIName):
    """With other host APIs a number gets a smaller buffer than 'low' (MME,
    DirectSound) or holds samples up (WDM-KS), or hasn't been measured, so
    they get 'low'."""
    device, streams = _openSoundDeviceDevice(monkeypatch, hostAPIName=hostAPIName)

    assert [s.settings['latency'] for s in streams] == ['low']
    assert device._inputLatency == LOW_LATENCY


@pytest.mark.parametrize("latency, expectedStreams", [
    ('low', ['low']),
    (0.1, ['low', 0.1]),
])
def test_soundDeviceStreamLatencySet(monkeypatch, latency, expectedStreams):
    device, streams = _openSoundDeviceDevice(monkeypatch, streamLatency=latency)

    assert [s.settings['latency'] for s in streams] == expectedStreams
    assert device._inputLatency == LOW_LATENCY


def test_soundDeviceInputLatencyWithoutProbe(monkeypatch):
    """If a 'low' stream can't be opened to ask, the stream's own latency is
    used."""
    device, streams = _openSoundDeviceDevice(monkeypatch, probeFails=True)

    assert [s.settings['latency'] for s in streams] == [0.05]
    assert device._inputLatency == pytest.approx(0.06)


def test_psychtoolboxAcceptsStreamLatency():
    """A device profile which sets `streamLatency` for the sounddevice backend
    works with the Psychtoolbox one too, which doesn't use it."""
    import inspect
    from psychopy.hardware.microphone.microphone_psychtoolbox import \
        PsychtoolboxMicrophoneDevice

    assert 'streamLatency' in inspect.signature(
        PsychtoolboxMicrophoneDevice.__init__).parameters


# --- Waiting for a sounddevice microphone to warm up ---
#
# A device starting up may give silence for a while: a webcam's microphone
# gave 0.96 s of samples of exactly 0, with its timestamps carrying on as
# usual, so a recording started then (by a camera recording straight after
# it's made, say) started silent. Opening waits for sound instead.
# (Psychtoolbox's is tested with its stream, in test_microphone_ptb_open.py.)

_SILENCE = np.zeros((10, 1), dtype=np.float32)
_SOUND = np.full((10, 1), 0.1, dtype=np.float32)


def _feedBlocks(blocks, interval=0.005):
    """For `_openSoundDeviceDevice`: have a started stream give its callback
    `blocks`, one every `interval` (s), from a thread of its own as
    PortAudio's would, until it's stopped."""
    def feed(stream):
        def run():
            for samples in blocks:
                if not stream.active:
                    return
                tNow = time.monotonic()
                stream.settings['callback'](
                    samples, len(samples),
                    types.SimpleNamespace(
                        currentTime=tNow, inputBufferAdcTime=tNow - INPUT_LATENCY),
                    None)
                time.sleep(interval)

        threading.Thread(target=run, daemon=True).start()

    return feed


def test_soundDeviceOpenWaitsForSound(monkeypatch):
    from psychopy.hardware.microphone._base import BaseMicrophoneDevice
    monkeypatch.setattr(BaseMicrophoneDevice, "_warmUpTimeout", 1.5)
    warnings = _collectLogged(monkeypatch, "warning")

    device, _ = _openSoundDeviceDevice(
        monkeypatch, feed=_feedBlocks([_SILENCE] * 20 + [_SOUND] * 1000))
    try:
        assert device._heardSound
        assert warnings == []
    finally:
        device.close()


def test_soundDeviceOpenWarnsAboutSilence(monkeypatch):
    """A device giving only silence (a muted microphone, or a virtual device
    with nothing playing into it) is waited for until the timeout, with a
    warning."""
    from psychopy.hardware.microphone._base import BaseMicrophoneDevice
    monkeypatch.setattr(BaseMicrophoneDevice, "_warmUpTimeout", 0.1)
    warnings = _collectLogged(monkeypatch, "warning")

    tStart = time.monotonic()
    device, _ = _openSoundDeviceDevice(
        monkeypatch, feed=_feedBlocks([_SILENCE] * 1000))
    try:
        assert time.monotonic() - tStart >= 0.1
        assert not device._heardSound
        assert len(warnings) == 1 and "only silence" in warnings[0]
    finally:
        device.close()


def test_soundDeviceOpenOnARunningDeviceDoesntWait(monkeypatch):
    """A device already running (opened by something else) gives sound from
    its first block, so isn't waited for."""
    from psychopy.hardware.microphone import _base
    monkeypatch.setattr(_base.BaseMicrophoneDevice, "_warmUpTimeout", 1.5)
    slept = []

    class _Time:
        def __getattr__(self, name):
            return getattr(time, name)

        def sleep(self, secs):
            slept.append(secs)
            time.sleep(secs)

    monkeypatch.setattr(_base, "time", _Time())

    def feedAtOnce(stream):
        tNow = time.monotonic()
        stream.settings['callback'](
            _SOUND, len(_SOUND),
            types.SimpleNamespace(
                currentTime=tNow, inputBufferAdcTime=tNow - INPUT_LATENCY),
            None)

    device, _ = _openSoundDeviceDevice(monkeypatch, feed=feedAtOnce)

    assert device._heardSound
    assert slept == []


def test_warmUpNotWaitedForWithNoTimeout(monkeypatch):
    """`_warmUpTimeout` of 0 opens a device without waiting, or warning."""
    warnings = _collectLogged(monkeypatch, "warning")

    device, _ = _openSoundDeviceDevice(monkeypatch)

    assert not device._heardSound
    assert warnings == []


# --- Choosing a sounddevice microphone on Linux ---
#
# PortAudio's PulseAudio host API timestamps blocks several ms out, where its
# ALSA host API (sound server devices included) is good to 0.04 ms, so
# PulseAudio devices are ranked last and opening one warns about it.

def _fakeSoundDevice(devices):
    """Stands in for `sounddevice`, listing `devices` as (name, host API)."""
    hostAPIs = sorted({api for _, api in devices}, key=lambda api: api != 'ALSA')

    return types.SimpleNamespace(
        query_hostapis=lambda: [{'name': api} for api in hostAPIs],
        query_devices=lambda: [
            {'index': i, 'name': name, 'hostapi': hostAPIs.index(api),
             'max_input_channels': 2, 'max_output_channels': 0,
             'default_low_input_latency': 0.01, 'default_high_input_latency': 0.1,
             'default_low_output_latency': 0.01, 'default_high_output_latency': 0.1,
             'default_samplerate': 48000.0}
            for i, (name, api) in enumerate(devices)])


@pytest.mark.parametrize("platform, expected", [
    ("linux", ["hw:1,0", "default", "Default Source", "alsa_input.analog"]),
    ("darwin", ["Default Source", "hw:1,0", "alsa_input.analog", "default"]),
])
def test_pulseAudioMicrophonesRankedLastOnLinux(monkeypatch, platform, expected):
    """On Linux, ALSA devices come before PulseAudio ones (so are chosen by
    default), in the order they're listed in otherwise."""
    from psychopy.hardware.microphone.microphone_soundevice import \
        SoundDeviceMicrophoneDevice

    monkeypatch.setattr("sys.platform", platform)
    monkeypatch.setitem(sys.modules, "sounddevice", _fakeSoundDevice([
        ("Default Source", "PulseAudio"),
        ("hw:1,0", "ALSA"),
        ("alsa_input.analog", "PulseAudio"),
        ("default", "ALSA"),
    ]))

    names = [dev['DeviceName'] for dev in SoundDeviceMicrophoneDevice.queryDevices()]

    assert names == expected


@pytest.mark.parametrize("hostAPIName, warns", [
    ("PulseAudio", True),
    ("ALSA", False),
    ("Windows WASAPI", False),
])
def test_pulseAudioMicrophoneWarnsAboutTiming(monkeypatch, hostAPIName, warns):
    """Opening a PulseAudio device warns that its timing is likely off."""
    import psychopy.hardware.microphone.microphone_soundevice as sdModule

    warnings = []
    monkeypatch.setattr(sdModule.logging, "warning", warnings.append)
    device = sdModule.SoundDeviceMicrophoneDevice.__new__(sdModule.SoundDeviceMicrophoneDevice)
    device._device = types.SimpleNamespace(
        deviceIndex=13, deviceName="Default Source", hostAPIName=hostAPIName)

    device._warnAboutTiming()

    assert len(warnings) == int(warns)
    if warns:
        assert "PulseAudio" in warnings[0] and "ALSA" in warnings[0]


# --- Polling from more than one thread ---
#
# The Psychtoolbox device's stream is read by a thread of its own, while
# Builder experiments call `Microphone.poll` every frame. Two reads at once can
# lose samples or mix them up, so only that thread reads the stream while it
# runs: `poll` does nothing then, and anything which needs the latest samples
# sooner wakes it.

class _ReadCountingStream:
    """Stands in for a Psychtoolbox stream, noting which thread reads it."""

    def __init__(self):
        self._closed = False
        self.status = {'Active': 0}
        self.readBy = []

    def get_audio_data(self, *args):
        self.readBy.append(threading.current_thread().name)
        return np.zeros((0, 1), dtype=np.float32), 4800, 0, 0.0

    def start(self, **kwargs):
        self.status['Active'] = 1
        return DEVICE_NOW

    def stop(self, **kwargs):
        self.status['Active'] = 0
        return DEVICE_NOW, 0.0, 0, DEVICE_NOW


def _readCountingDevice(pollingInterval):
    """A started Psychtoolbox device on a `_ReadCountingStream`, read every
    `pollingInterval` (by a thread of its own) or only when polled."""
    device, _ = _makePsychtoolboxDevice()
    device._sampleRateHz = SAMPLE_RATE
    device._clients = []
    device._device = types.SimpleNamespace(deviceIndex=0)
    device._pollingInterval = pollingInterval
    device._isStarted = False
    stream = _ReadCountingStream()
    _shareStream(device, stream, started=False)
    device.start()

    return device, stream


def _micOn(device):
    mic = _MicrophoneStandIn()
    mic.device = device
    return mic


def test_pollLeftToTheReader():
    """While the stream's reader runs, `Microphone.poll` doesn't read the
    stream, and gives what the reader's latest read did."""
    device, stream = _readCountingDevice(pollingInterval=60.0)
    try:
        device._sharedStream.lastRead = (2400, 0)
        assert _micOn(device).poll() == (2400, 0)
        assert threading.current_thread().name not in stream.readBy
    finally:
        device.stop()


def test_pollReadsWithoutAReader():
    """Without a polling interval there is no reader, and `Microphone.poll`
    reads the stream."""
    device, stream = _readCountingDevice(pollingInterval=None)

    assert _micOn(device).poll() == (4800, 0)
    assert stream.readBy == [threading.current_thread().name]


def test_readWakesTheReader():
    """Asking for the latest samples has the reader read them straight away,
    rather than at its next interval, and waits for it."""
    device, stream = _readCountingDevice(pollingInterval=60.0)
    try:
        tStart = time.monotonic()
        assert device._readStream() == (4800, 0)
        assert time.monotonic() - tStart < 5.0
        assert stream.readBy and threading.current_thread().name not in stream.readBy
    finally:
        device.stop()


def test_stopReadsTheTailThenStopsTheReader():
    """Stopping reads what's left in the stream (on the reader), then stops
    the reader, so that nothing reads the stream once it's stopped."""
    device, stream = _readCountingDevice(pollingInterval=60.0)
    reader = device._sharedStream._reader

    device.stop()

    assert stream.readBy  # the tail
    assert not reader.is_alive()
    assert stream.status['Active'] == 0
    nReads = len(stream.readBy)
    time.sleep(0.05)
    assert len(stream.readBy) == nReads


def test_pollWithoutAPollingThread():
    """A device which doesn't poll from a thread of its own (e.g. sounddevice,
    which is called back with samples) is polled when asked."""
    from psychopy.hardware.microphone.microphone_soundevice import \
        SoundDeviceMicrophoneDevice

    device = SoundDeviceMicrophoneDevice.__new__(SoundDeviceMicrophoneDevice)
    polls = []
    device.poll = lambda: polls.append("user")

    _micOn(device).poll()

    assert polls == ["user"]


# --- Volume ---
#
# `getCurrentVolume()` on Psychtoolbox used to give up whenever the device's own
# recording buffer was empty, which it always is since recordings go to the
# clients, so it always gave 0. On sounddevice it took no time frame (which the
# sound sensor passes), and gave plain RMS where Psychtoolbox gave RMS times
# 10. Both now take the latest samples kept, over the time frame asked for, as
# a block (or a read of the stream) may hold only a few ms of audio. Both give
# one value, of the loudest channel, as Psychtoolbox's array for a multichannel
# mic couldn't be compared to a threshold (`if vol > 0.5:` raises).

def _volumeDevice(backend, channels=1):
    """A started device of the given backend, and a function giving it a block
    of samples all at a level (one for each channel, or the same for all)."""
    device, giveBlock = _makeStreamingDevice(backend)

    def giveLevel(level, tBlock):
        samples = np.broadcast_to(
            np.asarray(level, dtype=np.float32), (BLOCK, channels)).copy()
        giveBlock(samples, tBlock)

    return device, giveLevel


@pytest.mark.parametrize("backend", ["sounddevice", "ptb"])
def test_volumeFromTheLatestSamples(backend):
    device, giveLevel = _volumeDevice(backend)
    giveLevel(0.5, DEVICE_NOW)
    giveLevel(0.1, DEVICE_NOW + 0.1)

    # (Psychtoolbox reads the stream again first, which gives nothing new; a
    # mono device's volume is a single value)
    assert device.getCurrentVolume(timeframe=0.1) == pytest.approx(1.0, abs=1e-3)
    assert device.getCurrentVolume(timeframe=0.2) == pytest.approx(
        np.sqrt((0.5 ** 2 + 0.1 ** 2) / 2) * 10, abs=1e-3)


@pytest.mark.parametrize("backend", ["sounddevice", "ptb"])
@pytest.mark.parametrize("levels", [[0.1, 0.05], [0.05, 0.1], [0.1, 0.0]])
def test_volumeOfTheLoudestChannel(backend, levels):
    device, giveLevel = _volumeDevice(backend, channels=2)
    giveLevel(levels, DEVICE_NOW)

    vol = device.getCurrentVolume(timeframe=0.1)

    assert isinstance(vol, float)
    assert vol == pytest.approx(1.0, abs=1e-3)


@pytest.mark.parametrize("backend", ["sounddevice", "ptb"])
def test_volumeThroughAMicrophone(backend, tmp_path):
    """The time frame is passed on from the Microphone (as the sound sensor
    passes it to the device)."""
    device, giveLevel = _volumeDevice(backend)
    giveLevel(0.5, DEVICE_NOW)
    giveLevel(0.1, DEVICE_NOW + 0.1)
    mic = _MicrophoneStandIn()
    mic.device = device

    assert mic.getCurrentVolume(timeframe=0.1) == pytest.approx(1.0, abs=1e-3)


@pytest.mark.parametrize("backend", ["sounddevice", "ptb"])
def test_volumeBeforeAnySamples(backend):
    device, _ = _volumeDevice(backend)

    assert device.getCurrentVolume() == 0.0


@pytest.mark.parametrize("backend", ["sounddevice", "ptb"])
def test_volumeWhenNotCapturing(backend):
    device, giveLevel = _volumeDevice(backend)
    giveLevel(0.5, DEVICE_NOW)
    if backend == "sounddevice":
        device._stream.active = False
    else:
        device._isStarted = False

    assert device.getCurrentVolume() == 0.0


def test_psychtoolboxVolumeAfterRestarting():
    """A restarted stream's volume isn't taken from before it was restarted."""
    device, giveLevel = _volumeDevice("ptb")
    giveLevel(0.5, DEVICE_NOW)

    device._onStreamRestarted(DEVICE_NOW)

    assert device.getCurrentVolume() == 0.0
