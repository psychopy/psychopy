"""Tests for how a `Camera` recording ends, and how its audio track is lined up
with its video track when it is saved.

These run without a camera. Frames are handed to the `Camera` as its capture
device would hand them over: each with the time it was captured, and some time
after that, when the device is next polled. The clock is a stand-in which moves
on only when the device is polled, so that the tests are exact.

"""
import collections
import threading
import types

import numpy as np
import pytest

import psychopy.hardware.camera as cameraModule
from psychopy.hardware.camera import Camera, CAMERA_MODE_VIDEO


T0 = 100.0  # stand-in clock when a test starts, in seconds
FRAME_MS = 50  # one frame every 50 ms
FRAME_RATE = 1000.0 / FRAME_MS
LATENCY_MS = 70  # frames arrive this long after they were captured
POLL_MS = 5  # the clock moves on this much each time the camera is polled


def _t(ms):
    """Time on the stand-in clock, `ms` milliseconds after `T0`.

    Every time in these tests is worked out from whole milliseconds the same
    way, so that times which ought to be equal are equal.
    """
    return T0 + ms / 1000.0


class _Clock:
    """Stand-in for the camera's clock, kept in whole milliseconds."""

    def __init__(self):
        self.ms = 0

    def __call__(self):
        return _t(self.ms)


class _MovieWriterStandIn:
    """Stands in for a movie writer, keeping what is written to it."""

    def __init__(self):
        self.times = []  # elapsed time of each frame written
        self.closed = False

    def write(self, frames):
        assert not self.closed, "Frames written to a closed movie writer."
        self.times.extend(elapsed for _, elapsed in frames)
        return 0

    def close(self):
        self.closed = True


class _CaptureStandIn:
    """Stands in for a capture device which captures a frame every
    `FRAME_MS` and hands each over to the camera `LATENCY_MS` later, when it is
    next polled."""

    def __init__(self, cam, clock):
        self.cam = cam
        self.clock = clock
        self.isOpen = True
        self.frameRate = FRAME_RATE
        self.capturing = True  # stops capturing frames when set `False`
        self.nextFrameMs = 0  # capture time of the next frame to capture
        self.pending = []  # capture times (ms) of frames not handed over yet

    def _poll(self):
        """Move the clock on, and hand over the frames which have arrived."""
        self.clock.ms += POLL_MS
        while self.capturing and self.nextFrameMs <= self.clock.ms:
            self.pending.append(self.nextFrameMs)
            self.nextFrameMs += FRAME_MS

        arrived = [ms for ms in self.pending
                   if ms + LATENCY_MS <= self.clock.ms]
        self.pending = [ms for ms in self.pending if ms not in arrived]
        if arrived:
            self.cam._onNewFrames([
                (np.zeros((2, 2, 3), dtype=np.uint8), ms // FRAME_MS, _t(ms),
                 _t(ms)) for ms in arrived])

    def unbind(self, client):
        pass

    def close(self):
        self.isOpen = False


def _makeCamera():
    """A `Camera` recording from `T0`, with stand-ins for its capture device,
    movie writer and clock, and no microphone."""
    clock = _Clock()

    cam = Camera.__new__(Camera)
    cam._mic = None
    cam._usageMode = CAMERA_MODE_VIDEO
    cam._isStarted = True
    cam._getTime = clock
    cam._whenToLocalTime = lambda when: clock() if when is None else when
    cam._pixelTransfer = lambda: None

    def openMovieFileWriter():
        # kept as `writer` too, which closing it doesn't clear
        cam._movieWriter = cam.writer = _MovieWriterStandIn()

    cam._openMovieFileWriter = openMovieFileWriter
    cam._movieWriterLock = threading.RLock()
    openMovieFileWriter()
    cam._capture = _CaptureStandIn(cam, clock)
    cam._cameraLib = 'standIn'
    cam._frameStore = collections.deque()
    cam._lastFrame = None
    cam._frameNeedsUpload = False
    cam._frameCount = 0
    cam._unsaved = True
    cam._stopTimeout = 0.5
    cam._recordingBuffer = []
    cam._nRecordedFrames = 0
    cam._tFirstAudioSample = -1.0
    # recording, from `T0`
    cam._recordingRequested = True
    cam._videoRecordingStarted = False
    cam._isRecording = False
    cam._audioReady = True
    cam._videoReady = False
    cam._tRecordingStartRequested = _t(0)
    cam._tRecordingStopRequested = None
    cam._tRecordingStart = -1.0
    cam._tLastRecordedFrame = -1.0

    return cam, clock


def _pumpUntil(cam, clock, ms):
    """Poll the camera, as `update()` does, until the clock reaches `ms`."""
    while clock.ms < ms:
        cam.update()


def _recordedMs(cam):
    """Capture times (ms after `T0`) of the frames written to the recording."""
    return [round((cam._tRecordingStart - T0 + elapsed) * 1000)
            for elapsed in cam.writer.times]


@pytest.fixture
def warnings(monkeypatch):
    """Warnings the camera logs during a test."""
    logged = []
    monkeypatch.setattr(
        cameraModule.logging, 'warning', lambda msg, *a, **k: logged.append(msg))

    return logged


# --- Stopping ---
#
# An immediate `stop()` used to close the recording there and then, which
# dropped the frames captured before the stop that were still on their way
# from the camera: up to two frames at the end of every recording.

def test_immediateStopKeepsFramesStillOnTheirWay():
    cam, clock = _makeCamera()
    _pumpUntil(cam, clock, 500)
    # frames captured from 450 ms (just over a frame's latency) on are still
    # on their way
    assert _recordedMs(cam)[-1] < 450

    cam.stop()

    assert not cam.isRecording
    assert cam.isStopping  # until the last frames are in

    _pumpUntil(cam, clock, 700)

    assert _recordedMs(cam) == list(range(0, 500, FRAME_MS))
    assert not cam.isStopping
    assert cam._movieWriter is None  # closed off


def test_immediateStopLeavesOutFramesFromAfterIt():
    cam, clock = _makeCamera()
    _pumpUntil(cam, clock, 520)
    cam.stop()
    _pumpUntil(cam, clock, 1000)

    assert max(_recordedMs(cam)) < 520
    assert cam.frameCount == len(range(0, 520, FRAME_MS))


def test_firstFrameAfterImmediateStopDoesNotRestartRecording():
    """A recording stopped before its first frame arrived still gets that
    frame, but does not report recording again when it comes."""
    cam, clock = _makeCamera()
    _pumpUntil(cam, clock, 20)  # the first frame (0 ms) has yet to arrive
    cam.stop()
    _pumpUntil(cam, clock, 70)  # it arrives

    assert _recordedMs(cam) == [0]
    assert not cam.isRecording


def test_stopBeforeADeferredStartClosesOnTheNextFrame():
    """A recording stopped before it was due to start has no frames to wait
    for, so the first frame after the stop closes it off, rather than the
    clock some time later."""
    cam, clock = _makeCamera()
    cam._tRecordingStartRequested = _t(1000)
    _pumpUntil(cam, clock, 100)
    cam.stop()
    _pumpUntil(cam, clock, 100 + LATENCY_MS)  # the frame at 100 ms arrives

    assert not cam.isStopping
    assert cam.writer.times == []


def test_saveWaitsForFramesStillOnTheirWay(warnings):
    cam, clock = _makeCamera()
    _pumpUntil(cam, clock, 500)
    cam.stop()
    cam._unsaved = False  # so `save()` returns once the recording is closed off
    cam.save('unused.mp4')

    assert _recordedMs(cam) == list(range(0, 500, FRAME_MS))
    assert not cam.isStopping
    assert warnings == []  # the recording had been stopped


def test_saveWhileRecordingStopsAndWarns(warnings):
    cam, clock = _makeCamera()
    _pumpUntil(cam, clock, 500)
    cam._unsaved = False
    cam.save('unused.mp4')

    assert len(warnings) == 1 and 'while recording' in warnings[0]
    # stopped as `save()` was called, with the frames from before then
    assert _recordedMs(cam) == list(range(0, 500, FRAME_MS))


def _stopAfterLastFrame(cam, clock):
    """Stop at 500 ms, having had the camera stop capturing frames at 495 ms,
    so that no frame crosses the stop."""
    _pumpUntil(cam, clock, 495)
    cam._capture.capturing = False
    _pumpUntil(cam, clock, 500)
    cam.stop()


def test_tailWaitGivesUpWhenFramesStopComing():
    cam, clock = _makeCamera()
    _stopAfterLastFrame(cam, clock)
    cam._waitForVideoTail()

    assert not cam.isStopping
    assert cam._movieWriter is None
    assert clock() >= _t(500) + cam._stopTimeout
    # the frames captured before the stop still made it in
    assert _recordedMs(cam) == list(range(0, 500, FRAME_MS))


def test_updateClosesOffOnTheClockAfterTimeout():
    """A stop no frame crosses is closed off by `update()`, but only once the
    frames from before it have had time to arrive."""
    cam, clock = _makeCamera()
    _stopAfterLastFrame(cam, clock)

    _pumpUntil(cam, clock, 900)
    assert cam.isStopping

    _pumpUntil(cam, clock, 1000)
    assert not cam.isStopping
    # the frames captured before the stop still made it in
    assert _recordedMs(cam) == list(range(0, 500, FRAME_MS))


def test_scheduledStopEndsOnTheFrameCrossingIt():
    cam, clock = _makeCamera()
    _pumpUntil(cam, clock, 100)
    cam.stop(when=_t(300))

    assert cam.isRecording and cam.isStopping

    _pumpUntil(cam, clock, 600)

    assert _recordedMs(cam) == list(range(0, 300, FRAME_MS))
    assert not cam.isRecording and not cam.isStopping


def test_secondStopKeepsTheFirstStopTime():
    """Stopping a stopped recording again doesn't let in what was captured
    between the two."""
    cam, clock = _makeCamera()
    _pumpUntil(cam, clock, 500)
    cam.stop()
    _pumpUntil(cam, clock, 530)
    cam.stop()

    assert cam._tRecordingStopRequested == _t(500)

    _pumpUntil(cam, clock, 800)
    cam.stop()  # and once it is closed off

    assert cam._tRecordingStopRequested == _t(500)
    assert _recordedMs(cam) == list(range(0, 500, FRAME_MS))


def test_stopCanBringAScheduledStopForward():
    cam, clock = _makeCamera()
    _pumpUntil(cam, clock, 100)
    cam.stop(when=_t(1000))
    _pumpUntil(cam, clock, 300)
    cam.stop()

    assert cam._tRecordingStopRequested == _t(300)


def test_recordAfterStopDoesNotWarn(warnings):
    cam, clock = _makeCamera()
    _pumpUntil(cam, clock, 500)
    cam.stop()
    oldWriter = cam._movieWriter
    cam.record()

    assert warnings == []
    assert oldWriter.closed  # the last recording was closed off
    assert cam._movieWriter is not None and cam._movieWriter is not oldWriter
    assert cam._tRecordingStopRequested is None


def test_recordWhileRecordingWarns(warnings):
    cam, clock = _makeCamera()
    _pumpUntil(cam, clock, 500)
    cam.record()

    assert len(warnings) == 1 and 'already recording' in warnings[0]


# --- Lining the audio track up with the video track ---
#
# The audio track began at the requested start, the video track on the first
# frame after it, up to a frame later, and the two were merged as they were, so
# the sound led the picture by up to a frame.

SAMPLE_RATE = 1000  # Hz, so one sample is one ms


def _makeAligningCamera(firstFrameMs, lastFrameMs, audioStartMs):
    cam, _ = _makeCamera()
    cam._mic = types.SimpleNamespace(sampleRateHz=SAMPLE_RATE)
    cam._tRecordingStart = _t(firstFrameMs)
    cam._tLastRecordedFrame = _t(lastFrameMs)
    cam._tFirstAudioSample = _t(audioStartMs)

    return cam


def _audioFrom(startMs, stopMs):
    """Audio samples captured from `startMs` to `stopMs`, each one's value
    being its capture time in ms."""
    return np.arange(startMs, stopMs, dtype=np.float32)[:, np.newaxis]


def test_audioStartsAtTheFirstFrame():
    cam = _makeAligningCamera(
        firstFrameMs=30, lastFrameMs=480, audioStartMs=0)
    samples = cam._alignAudioToVideo(_audioFrom(0, 500))

    assert samples[0, 0] == 30
    assert samples[-1, 0] == 499  # the video runs to 530 ms, past the audio


def test_audioBeginningAfterTheFirstFrameStartsWithSilence():
    cam = _makeAligningCamera(
        firstFrameMs=30, lastFrameMs=480, audioStartMs=100)
    samples = cam._alignAudioToVideo(_audioFrom(100, 500))

    assert len(samples) == 470
    assert np.all(samples[:70] == 0)
    assert samples[70, 0] == 100


def test_audioIsCutAtTheEndOfTheVideo():
    """The video track ends a frame interval after its last frame."""
    cam = _makeAligningCamera(
        firstFrameMs=30, lastFrameMs=280, audioStartMs=0)
    samples = cam._alignAudioToVideo(_audioFrom(0, 500))

    assert samples[0, 0] == 30
    assert samples[-1, 0] == 280 + FRAME_MS - 1


def test_audioLeftAsItIsWithoutVideo():
    cam = _makeAligningCamera(
        firstFrameMs=30, lastFrameMs=480, audioStartMs=0)
    cam._tRecordingStart = -1.0  # no frames were recorded
    audio = _audioFrom(0, 500)

    assert cam._alignAudioToVideo(audio) is audio


def test_audioLeftAsItIsWhenItsStartIsUnknown():
    cam = _makeAligningCamera(
        firstFrameMs=30, lastFrameMs=480, audioStartMs=0)
    cam._tFirstAudioSample = -1.0
    audio = _audioFrom(0, 500)

    assert cam._alignAudioToVideo(audio) is audio


# --- Merging the tracks ---
#
# The merge stopped at the end of the shorter track, which dropped whole AAC
# blocks from the end of the audio: 50-89 ms of a 16 kHz track, measured.

@pytest.fixture
def mergeOpts(monkeypatch):
    """Options the camera gives FFMPEG to merge its tracks."""
    given = {}

    def addAudioToMovie(outputFile, videoFile, audioFile, useThreads=True,
                        removeFiles=False, writerOpts=None):
        given.update(writerOpts)

    monkeypatch.setattr(cameraModule.mt, 'addAudioToMovie', addAudioToMovie)

    return given


def _merge(tmp_path, **kwargs):
    cam, _ = _makeCamera()
    return cam._mergeAudioVideoTracks(
        'video.mp4', 'audio.wav', str(tmp_path / 'merged.mp4'), **kwargs)


def test_mergeKeepsAllTheAudio(tmp_path, mergeOpts):
    _merge(tmp_path, audioSampleRateHz=48000)

    assert mergeOpts['shortest'] is False
    assert 'ar' not in mergeOpts


@pytest.mark.parametrize("sampleRateHz", [16000, 44100])
def test_mergeEncodesLowSampleRatesAt48k(tmp_path, mergeOpts, sampleRateHz):
    _merge(tmp_path, audioSampleRateHz=sampleRateHz)

    assert mergeOpts['ar'] == 48000


def test_mergeAtOwnRateIfUnknown(tmp_path, mergeOpts):
    _merge(tmp_path)

    assert 'ar' not in mergeOpts


def test_mergeOptionsCanBeOverridden(tmp_path, mergeOpts):
    _merge(tmp_path, audioSampleRateHz=16000,
           writerOpts={'shortest': True, 'ar': 16000})

    assert mergeOpts['shortest'] is True
    assert mergeOpts['ar'] == 16000
