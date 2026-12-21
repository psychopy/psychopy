"""Tests for FFPyPlayerMovieFileReader cleanup on _open() failures and teardown."""

import sys
import types

import pytest

from psychopy.visual.movies.frame import FRAME_PIXEL_FORMAT
from psychopy.visual.movies.readers import ffpyplayer_reader as reader_mod
from psychopy.visual.movies.readers.ffpyplayer_reader import FFPyPlayerMovieFileReader


class _FakeImage:
    """Minimal ffpyplayer.pic.Image stand-in."""

    def get_pixel_format(self):
        return FRAME_PIXEL_FORMAT

    def get_size(self):
        return (16, 16)


class _StubMediaPlayer:
    """Configurable stand-in for ffpyplayer.player.MediaPlayer."""

    def __init__(
        self,
        metadata_seq=None,
        frame_seq=None,
        pts=0.0,
        mute_exc=None,
        pause_exc=None,
        close_exc=None,
        open_pause_exc=None,
    ):
        self._metadata_seq = list(metadata_seq) if metadata_seq is not None else [
            {'src_vid_size': (16, 16), 'frame_rate': (30, 1), 'duration': 1.0}
        ]
        self._frame_seq = list(frame_seq) if frame_seq is not None else [
            ((_FakeImage(), 0.0), '')
        ]
        self._pts = pts
        self._mute_exc = mute_exc
        self._pause_exc = pause_exc
        self._close_exc = close_exc
        self._open_pause_exc = open_pause_exc
        self.calls = []
        self.closed = False

    def set_mute(self, val):
        self.calls.append(('set_mute', bool(val)))
        if self._mute_exc is not None:
            raise self._mute_exc

    def set_pause(self, val):
        self.calls.append(('set_pause', bool(val)))
        if not val and self._open_pause_exc is not None:
            raise self._open_pause_exc
        if val and self._pause_exc is not None:
            raise self._pause_exc

    def get_metadata(self):
        self.calls.append(('get_metadata',))
        if len(self._metadata_seq) > 1:
            return self._metadata_seq.pop(0)
        return self._metadata_seq[0]

    def get_frame(self):
        self.calls.append(('get_frame',))
        if len(self._frame_seq) > 1:
            return self._frame_seq.pop(0)
        return self._frame_seq[0]

    def seek(self, pts, relative=False, accurate=False, seek_by_bytes=False):
        self.calls.append(('seek', pts))

    def get_pts(self):
        return self._pts

    def close_player(self):
        self.calls.append(('close_player',))
        self.closed = True
        if self._close_exc is not None:
            raise self._close_exc


def _install_fake_ffpyplayer(monkeypatch, player_factory, timeout=0.02):
    """Install a temporary fake ffpyplayer.player module via monkeypatch."""
    pkg = types.ModuleType('ffpyplayer')
    player_mod = types.ModuleType('ffpyplayer.player')
    player_mod.MediaPlayer = player_factory
    pkg.player = player_mod
    monkeypatch.setitem(sys.modules, 'ffpyplayer', pkg)
    monkeypatch.setitem(sys.modules, 'ffpyplayer.player', player_mod)
    monkeypatch.setattr(reader_mod, 'defaultTimeout', timeout)


def test_open_metadata_timeout_closes_player(monkeypatch):
    """Metadata timeout during _open() must close the player and clear _player."""
    created = []

    def _factory(filename, ff_opts=None):
        player = _StubMediaPlayer(metadata_seq=[{'src_vid_size': (0, 0)}])
        created.append(player)
        return player

    _install_fake_ffpyplayer(monkeypatch, _factory)
    reader = FFPyPlayerMovieFileReader('timeout_meta.mp4')

    with pytest.raises(RuntimeError, match='extract metadata'):
        reader._open()

    assert len(created) == 1
    assert created[0].closed is True
    assert reader._player is None


def test_open_handles_transient_missing_metadata_and_times_out_cleanly(monkeypatch):
    """None or incomplete probe metadata must not crash before defaultTimeout."""
    created = []

    def _transient_factory(filename, ff_opts=None):
        player = _StubMediaPlayer(
            metadata_seq=[
                None,
                {},
                {'src_vid_size': None},
                {'src_vid_size': (0, 0)},
                {'src_vid_size': (16, 16), 'frame_rate': (30, 1), 'duration': 2.0},
            ]
        )
        created.append(player)
        return player

    with monkeypatch.context() as mp:
        _install_fake_ffpyplayer(mp, _transient_factory, timeout=1.0)
        mp.setattr(reader_mod.time, 'sleep', lambda _: None)
        reader = FFPyPlayerMovieFileReader('transient_meta.mp4')
        try:
            reader._open()
            assert reader._player is created[0]
            assert reader.frameSize == (16, 16)
            assert reader.frameRate == pytest.approx(30.0)
        finally:
            reader.close()

    # Sustained None metadata should time out with RuntimeError and close player.
    none_players = []

    def _always_none_factory(filename, ff_opts=None):
        player = _StubMediaPlayer(metadata_seq=[None])
        none_players.append(player)
        return player

    _install_fake_ffpyplayer(monkeypatch, _always_none_factory, timeout=0.02)
    reader2 = FFPyPlayerMovieFileReader('none_meta.mp4')
    with pytest.raises(RuntimeError, match='extract metadata'):
        reader2._open()

    assert len(none_players) == 1
    assert none_players[0].closed is True
    assert reader2._player is None


def test_open_warmup_decode_timeout_closes_player(monkeypatch):
    """Warmup frame timeout during _open() must close the player and clear _player."""
    created = []

    def _factory(filename, ff_opts=None):
        player = _StubMediaPlayer(frame_seq=[(None, '')])
        created.append(player)
        return player

    _install_fake_ffpyplayer(monkeypatch, _factory)
    reader = FFPyPlayerMovieFileReader('timeout_warmup.mp4')

    with pytest.raises(RuntimeError, match='start decoding'):
        reader._open()

    assert len(created) == 1
    assert created[0].closed is True
    assert reader._player is None


@pytest.mark.parametrize(
    'metadata',
    [
        {'src_vid_size': (16, 16), 'frame_rate': (0, 0), 'duration': 1.0},
        {'src_vid_size': (16, 16), 'frame_rate': None, 'duration': 1.0},
        {'src_vid_size': (16, 16), 'duration': 1.0},
    ],
)
def test_open_invalid_frame_rate_closes_player(monkeypatch, metadata):
    """Invalid or missing frame_rate in _open() must raise RuntimeError and close player."""
    created = []

    def _factory(filename, ff_opts=None):
        player = _StubMediaPlayer(metadata_seq=[metadata])
        created.append(player)
        return player

    _install_fake_ffpyplayer(monkeypatch, _factory)
    reader = FFPyPlayerMovieFileReader('bad_fps.mp4')

    with pytest.raises(RuntimeError, match='frame rate'):
        reader._open()

    assert len(created) == 1
    assert created[0].closed is True
    assert reader._player is None


@pytest.mark.parametrize(
    'metadata',
    [
        {'src_vid_size': (16, 16), 'frame_rate': (30, 1), 'duration': 0.0},
        {'src_vid_size': (16, 16), 'frame_rate': (30, 1), 'duration': None},
        {'src_vid_size': (16, 16), 'frame_rate': (30, 1)},
    ],
)
def test_open_invalid_duration_closes_player(monkeypatch, metadata):
    """Invalid or missing duration in _open() must raise RuntimeError and close player."""
    created = []

    def _factory(filename, ff_opts=None):
        player = _StubMediaPlayer(metadata_seq=[metadata])
        created.append(player)
        return player

    _install_fake_ffpyplayer(monkeypatch, _factory)
    reader = FFPyPlayerMovieFileReader('bad_duration.mp4')

    with pytest.raises(RuntimeError, match='duration'):
        reader._open()

    assert len(created) == 1
    assert created[0].closed is True
    assert reader._player is None


def test_open_unexpected_exception_closes_player_without_masking(monkeypatch):
    """Unexpected _open() errors close the player without masking the original error."""
    created = []

    def _factory(filename, ff_opts=None):
        player = _StubMediaPlayer(
            open_pause_exc=OSError('decoder open failure'),
            close_exc=RuntimeError('secondary close error'),
        )
        created.append(player)
        return player

    _install_fake_ffpyplayer(monkeypatch, _factory)
    reader = FFPyPlayerMovieFileReader('open_error.mp4')

    with pytest.raises(OSError, match='decoder open failure'):
        reader._open()

    assert len(created) == 1
    assert created[0].closed is True
    assert reader._player is None


def test_open_seek_none_pts_warns_and_completes(monkeypatch):
    """None returned by get_pts() during seek-to-zero must warn and still finish _open()."""
    created = []
    warnings = []

    def _factory(filename, ff_opts=None):
        player = _StubMediaPlayer(pts=None)
        created.append(player)
        return player

    _install_fake_ffpyplayer(monkeypatch, _factory, timeout=0.02)
    monkeypatch.setattr(reader_mod.logging, 'warning', lambda msg: warnings.append(msg))
    reader = FFPyPlayerMovieFileReader('seek_none_pts.mp4')
    try:
        reader._open()
        assert reader._player is created[0]
        assert reader.frameSize == (16, 16)
        assert reader.frameRate == pytest.approx(30.0)
        assert any('seeking back to the start' in msg for msg in warnings)
    finally:
        reader.close()


def test_open_keyboard_interrupt_closes_player_and_reraises(monkeypatch):
    """BaseException such as KeyboardInterrupt during _open() must close player and reraise."""
    created = []

    def _factory(filename, ff_opts=None):
        player = _StubMediaPlayer(open_pause_exc=KeyboardInterrupt('interrupted'))
        created.append(player)
        return player

    _install_fake_ffpyplayer(monkeypatch, _factory)
    reader = FFPyPlayerMovieFileReader('interrupted.mp4')

    with pytest.raises(KeyboardInterrupt, match='interrupted'):
        reader._open()

    assert len(created) == 1
    assert created[0].closed is True
    assert reader._player is None


def test_free_player_closes_and_clears_state_when_set_mute_or_pause_raises():
    """_freePlayer() must always call close_player() and clear internal state."""
    for exc_kwargs in (
        {'mute_exc': RuntimeError('mute failed')},
        {'pause_exc': RuntimeError('pause failed')},
        {'close_exc': RuntimeError('close failed')},
    ):
        player = _StubMediaPlayer(**exc_kwargs)
        reader = FFPyPlayerMovieFileReader('teardown.mp4')
        reader._player = player
        reader._pendingSeekPTS = 1.25
        reader._swsContext = object()
        reader._swsContextKey = ('rgb24', 16, 16)

        reader._freePlayer()

        assert player.closed is True
        assert ('close_player',) in player.calls
        assert reader._player is None
        assert reader._pendingSeekPTS is None
        assert reader._swsContext is None
        assert reader._swsContextKey is None
