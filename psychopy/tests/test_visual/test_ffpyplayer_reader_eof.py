"""Tests for NaN presentation timestamps in FFPyPlayerMovieFileReader (issue #7097)."""

from types import SimpleNamespace

import numpy as np

from psychopy.visual.movies.readers.ffpyplayer_reader import FFPyPlayerMovieFileReader


class _MockSequencePlayer:
    """Mock ffpyplayer MediaPlayer yielding a scripted sequence of (frame, status) tuples."""

    def __init__(self, items, max_calls=20):
        self.items = list(items)
        self.calls = 0
        self.max_calls = max_calls

    def get_frame(self):
        self.calls += 1
        if self.calls > self.max_calls:
            raise RuntimeError("Infinite decode loop on NaN PTS")
        if self.items:
            return self.items.pop(0)
        return ("dummy_img", float("nan")), ""

    def seek(self, pts, *args, **kwargs):
        pass

    def set_mute(self, val):
        pass

    def set_pause(self, val):
        pass

    def close_player(self):
        pass


def _make_reader(player):
    """Construct an initialized FFPyPlayerMovieFileReader bound to a mock player."""
    reader = FFPyPlayerMovieFileReader("dummy.avi")
    reader._player = player
    reader._isOpen = True
    reader._metadata = SimpleNamespace(duration=1.0, frameInterval=1.0 / 30.0)
    reader._maxGetFrameAttempts = 3
    reader._pendingSeekPTS = None
    reader._seeking = False
    reader._convertFrameToRGB = lambda img: np.zeros((4, 4, 3), dtype=np.uint8)
    eof_events = []
    reader._streamEOFCallback = lambda: eof_events.append(True)
    return reader, eof_events


def test_get_frame_skips_transient_nan_pts_mid_playback():
    """Transient NaN timestamps mid-stream must retry and return the next valid frame without firing EOF."""
    player = _MockSequencePlayer(
        [
            (("img0", float("nan")), ""),
            (("img1", 0.5), ""),
        ]
    )
    reader, eof_events = _make_reader(player)
    try:
        result = reader._getFrame(reqPTS=0.5, blocking=True)
        assert result is not None
        assert result[1] == 0.5
        assert player.calls == 2
        assert eof_events == []
    finally:
        reader._player = None


def test_get_frame_bounds_retries_on_sustained_nan_pts():
    """Sustained NaN timestamps without EOF status must stop after _maxGetFrameAttempts without looping."""
    player = _MockSequencePlayer([], max_calls=10)
    reader, eof_events = _make_reader(player)
    try:
        result = reader._getFrame(reqPTS=0.9, blocking=True)
        assert result is None
        assert player.calls == reader._maxGetFrameAttempts + 1
        assert eof_events == []
    finally:
        reader._player = None


def test_buffer_frames_skips_transient_nan_and_stops_on_sustained_nan():
    """_bufferFrames skips transient NaN frames while bounding retries when NaN persists."""
    player = _MockSequencePlayer(
        [
            (("img_nan", float("nan")), ""),
            (("img_ok", 0.0), ""),
        ],
        max_calls=25,
    )
    reader, _ = _make_reader(player)
    try:
        reader._bufferFrames(start=0.0, end=0.5, maxFrames=20)
        assert len(reader._frameStore) == 1
        assert reader._frameStore[0][1] == 0.0
    finally:
        reader._player = None
