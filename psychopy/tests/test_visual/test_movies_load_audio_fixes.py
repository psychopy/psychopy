"""Headless unit tests for MovieStim audio loading and playback controls."""

import sys
import types
from types import SimpleNamespace

import numpy as np
import pytest

import psychopy.visual.movies as movies_mod
from psychopy.constants import NOT_STARTED, PAUSED
from psychopy.visual.movies import MovieStim
from psychopy.visual.movies.frame import FRAME_PIXEL_FORMAT
from psychopy.visual.movies.readers import vlc_reader as vlc_reader_mod
from psychopy.visual.movies.readers.ffpyplayer_reader import (
    FFPyPlayerMovieFileReader,
)
from psychopy.visual.movies.readers.vlc_reader import VLCMovieFileReader


class _FakeFFImage:
    """Minimal frame object matching ffpyplayer.pic.Image interface."""

    def get_pixel_format(self):
        return FRAME_PIXEL_FORMAT

    def get_size(self):
        return (4, 4)


class _FakeFFMediaPlayer:
    """Scripted stand-in for ffpyplayer.player.MediaPlayer."""

    def __init__(self, filename, ff_opts=None):
        self.filename = filename
        self.ff_opts = dict(ff_opts or {})
        self.calls = []
        self.muted = False
        self.paused = bool(self.ff_opts.get('paused', False))
        self.volume = float(self.ff_opts.get('volume', 0.0))

    def set_mute(self, val):
        self.muted = bool(val)
        self.calls.append(('set_mute', self.muted))

    def get_mute(self):
        return self.muted

    def set_pause(self, val):
        self.paused = bool(val)
        self.calls.append(('set_pause', self.paused))

    def get_metadata(self):
        return {
            'src_vid_size': (4, 4),
            'frame_rate': (30, 1),
            'duration': 2.0,
        }

    def get_frame(self):
        return (_FakeFFImage(), 0.0), ''

    def seek(self, pts, relative=False, accurate=False, seek_by_bytes=False):
        self.calls.append(('seek', pts))

    def get_pts(self):
        return 0.0

    def get_volume(self):
        return self.volume

    def set_volume(self, value):
        self.volume = float(value)
        self.calls.append(('set_volume', self.volume))

    def close_player(self):
        self.calls.append(('close_player', None))


class _FakeVLCMedia:
    def parse(self):
        pass

    def get_duration(self):
        return 2000

    def add_option(self, opt):
        pass

    def release(self):
        pass


class _FakeVLCEventManager:
    def event_attach(self, event_type, cb):
        pass

    def event_detach(self, event_type):
        pass


class _FakeVLCPlayer:
    """Scripted stand-in for vlc.MediaPlayer."""

    def __init__(self):
        self.calls = []
        self.muted = False
        self.paused = True
        self.volume = 100
        self._display_cb = None
        self._event_manager = _FakeVLCEventManager()

    def set_media(self, media):
        pass

    def video_get_size(self, idx):
        return (4, 4)

    def get_fps(self):
        return 30.0

    def video_set_format(self, chroma, width, height, pitch):
        pass

    def video_set_callbacks(self, lock_cb, unlock_cb, display_cb, opaque):
        self._display_cb = display_cb

    def event_manager(self):
        return self._event_manager

    def audio_set_mute(self, val):
        self.muted = bool(val)
        self.calls.append(('audio_set_mute', self.muted))

    def audio_get_mute(self):
        return int(self.muted)

    def audio_get_volume(self):
        return self.volume

    def audio_set_volume(self, val):
        self.volume = int(val)
        self.calls.append(('audio_set_volume', self.volume))

    def play(self):
        self.paused = False
        self.calls.append(('play', None))
        if self._display_cb is not None:
            self._display_cb(None, None)
        return 0

    def set_pause(self, val):
        self.paused = bool(val)
        self.calls.append(('set_pause', self.paused))
        if self.paused and self._display_cb is not None:
            self._display_cb(None, None)

    def set_time(self, ms):
        self.calls.append(('set_time', ms))

    def stop(self):
        self.calls.append(('stop', None))

    def release(self):
        self.calls.append(('release', None))


def _install_fake_ffpyplayer(monkeypatch):
    """Install a scoped fake ffpyplayer package via monkeypatch."""
    created = []

    def _make_player(filename, ff_opts=None):
        player = _FakeFFMediaPlayer(filename, ff_opts=ff_opts)
        created.append(player)
        return player

    pkg = types.ModuleType('ffpyplayer')
    player_mod = types.ModuleType('ffpyplayer.player')
    player_mod.MediaPlayer = _make_player
    pkg.player = player_mod
    monkeypatch.setitem(sys.modules, 'ffpyplayer', pkg)
    monkeypatch.setitem(sys.modules, 'ffpyplayer.player', player_mod)
    return created


def _install_fake_vlc(monkeypatch):
    """Install a scoped fake vlc module via monkeypatch."""
    created = []

    class _FakeInstance:
        def __init__(self, args):
            self.args = list(args)

        def media_player_new(self):
            player = _FakeVLCPlayer()
            created.append(player)
            return player

        def media_new(self, filename):
            return _FakeVLCMedia()

        def release(self):
            pass

    vlc_mod = types.ModuleType('vlc')
    vlc_mod.Instance = _FakeInstance
    vlc_mod.CallbackDecorators = SimpleNamespace(
        VideoLockCb=lambda fn: fn,
        VideoUnlockCb=lambda fn: fn,
        VideoDisplayCb=lambda fn: fn,
    )
    vlc_mod.EventType = SimpleNamespace(MediaPlayerEndReached=1)
    vlc_mod.State = SimpleNamespace(Ended=6, Playing=3)
    monkeypatch.setitem(sys.modules, 'vlc', vlc_mod)
    monkeypatch.setattr(vlc_reader_mod, 'VLC_PAUSE_SETTLE_MIN', 0.0)
    monkeypatch.setattr(vlc_reader_mod, 'VLC_PAUSE_SETTLE_TIMEOUT', 0.05)
    return created


def _make_bare_moviestim(decoder_plays_audio=True, no_audio=False, volume=1.0):
    """Create a headless MovieStim shell without requiring an OpenGL window."""
    mov = object.__new__(MovieStim)
    mov._audioLib = 'sdl2' if decoder_plays_audio else None
    mov._movieLib = 'ffpyplayer' if decoder_plays_audio else 'pyav'
    mov._noAudio = no_audio
    mov._volume = volume
    mov._player = None
    mov._audioTrack = None
    mov._audioLoader = None
    mov._audioTrackSource = None
    mov._isLoaded = False
    mov._filename = 'dummy.mp4'
    mov._movieTime = 0.0
    mov._playbackStatus = NOT_STARTED
    mov._wasPaused = False
    mov._startPlayerAt = None
    mov._decodeAheadPending = False
    mov._decoderOpts = {}
    mov._loop = False
    mov._loopCount = 0
    mov._hardwareDecoding = False
    mov._requestedSize = (64, 64)
    mov._outputFrameFormat = None
    mov._pts = 0.0
    mov._gpuColorConversion = False
    mov._downscaleFrames = False
    return mov


class _RecordingReader:
    """Minimal MovieFileReader stand-in recording mute, pause, and volume."""

    def __init__(self, filename, decoderLib=None, decoderOpts=None):
        self.filename = filename
        self.decoderLib = decoderLib
        self.decoderOpts = dict(decoderOpts or {})
        self.calls = []
        self._muted = False
        self._volume = 0.0

    def setOutputPixelFormat(self, fmt):
        pass

    def open(self):
        self.calls.append(('open', None))

    def close(self):
        self.calls.append(('close', None))

    def mute(self, state=True):
        self._muted = bool(state)
        self.calls.append(('mute', self._muted))

    @property
    def muted(self):
        return self._muted

    @property
    def volume(self):
        return self._volume

    def setVolume(self, value):
        self._volume = min(1.0, max(0.0, float(value)))
        self.calls.append(('setVolume', self._volume))

    def pause(self, state=True):
        self.calls.append(('pause', bool(state)))

    def _getFrameFromStore(self, pts):
        return None


def test_ffpyplayer_open_stays_muted_through_seek_and_pause(monkeypatch):
    """Issue #7297: FFPyPlayer._open must not unmute before playback starts."""
    created = _install_fake_ffpyplayer(monkeypatch)
    reader = FFPyPlayerMovieFileReader('dummy.mp4')
    try:
        reader._open()
        player = created[-1]
        assert player.muted is True
        assert ('set_mute', False) not in player.calls
    finally:
        reader._player = None


def test_ffpyplayer_pause_mutes_on_pause_and_restores_on_unpause():
    """FFPyPlayer.pause mutes before pausing and restores mute state on unpause."""
    player = _FakeFFMediaPlayer('dummy.mp4', ff_opts={'an': False})
    reader = FFPyPlayerMovieFileReader('dummy.mp4', decoderOpts={'an': False})
    reader._player = player
    try:
        reader.pause(True)
        assert player.calls == [('set_mute', True), ('set_pause', True)]

        player.calls.clear()
        reader.pause(False)
        assert player.calls == [('set_mute', False), ('set_pause', False)]

        # Explicit mute must stay muted on unpause
        reader.mute(True)
        player.calls.clear()
        reader.pause(False)
        assert player.calls == [('set_mute', True), ('set_pause', False)]

        # Decoder 'an': True must stay muted even if _muted is False
        reader.mute(False)
        reader._decoderOpts['an'] = True
        player.calls.clear()
        reader.pause(False)
        assert player.calls == [('set_mute', True), ('set_pause', False)]
    finally:
        reader._player = None


def test_vlc_open_stays_muted_until_unpaused(monkeypatch):
    """Issue #7297: VLCMovieFileReader._open leaves player muted while paused."""
    created = _install_fake_vlc(monkeypatch)
    reader = VLCMovieFileReader('dummy.mp4', decoderOpts={'an': False})
    try:
        reader._open()
        player = created[-1]
        assert player.muted is True
        assert ('audio_set_mute', False) not in player.calls

        player.calls.clear()
        reader.pause(False)
        assert player.calls == [('audio_set_mute', False), ('set_pause', False)]

        player.calls.clear()
        reader.pause(True)
        assert player.calls == [('audio_set_mute', True), ('set_pause', True)]

        # Respect 'an': True on unpause
        reader._decoderOpts['an'] = True
        player.calls.clear()
        reader.pause(False)
        assert player.calls == [('audio_set_mute', True), ('set_pause', False)]
    finally:
        reader._vlcPlayer = None
        reader._vlcMedia = None
        reader._vlcInstance = None
        reader._vlcEventManager = None


def test_open_movie_mutes_self_playing_decoder_until_start_player(
    monkeypatch, tmp_path
):
    """_openMovie keeps self-playing decoders muted until _startPlayer runs."""
    dummy_file = tmp_path / 'clip.mp4'
    dummy_file.write_bytes(b'')

    readers = []

    def _fake_reader(filename, decoderLib=None, decoderOpts=None):
        reader = _RecordingReader(filename, decoderLib, decoderOpts)
        readers.append(reader)
        return reader

    monkeypatch.setattr(movies_mod, 'MovieFileReader', _fake_reader)

    mov = _make_bare_moviestim(
        decoder_plays_audio=True, no_audio=False, volume=0.6
    )
    mov._getRequestedSizePix = lambda: None
    mov._useGPUColorConversion = lambda: False
    mov._freeTextureBuffers = lambda: None
    mov._setupTextureBuffers = lambda: None
    mov._updateOutputFrameSize = lambda *a, **kw: None
    mov.win = SimpleNamespace(
        size=np.array([128, 128]), units='pix', useRetina=False, monitor=None
    )
    mov.units = 'pix'
    mov.autoLog = False

    try:
        mov._openMovie(str(dummy_file))
        player = readers[-1]
        assert mov.isNotStarted
        assert player.muted is True

        # Starting playback unmutes and applies the stored volume
        mov._startPlayer()
        assert player.muted is False
        assert player.volume == pytest.approx(0.6)
        assert ('pause', False) in player.calls
    finally:
        mov._isLoaded = False


def test_moviestim_load_calls_set_movie_positionally():
    """MovieStim.load forwards filename positionally to setMovie."""
    mov = _make_bare_moviestim()
    loaded = []
    mov.loadMovie = lambda value: loaded.append(value)
    mov.load('sample.mp4')
    assert loaded == ['sample.mp4']


def test_moviestim_volume_persists_before_play_for_decoder_audio():
    """Setting volume before play is preserved by _startPlayer."""
    mov = _make_bare_moviestim(
        decoder_plays_audio=True, no_audio=False, volume=1.0
    )
    player = _RecordingReader('dummy.mp4')
    mov._player = player

    mov.volume = 0.35
    assert mov._volume == pytest.approx(0.35)
    assert player.volume == pytest.approx(0.35)

    mov._startPlayer()
    assert player.volume == pytest.approx(0.35)

    mov.volumeUp(0.2)
    assert mov._volume == pytest.approx(0.55)
    assert player.volume == pytest.approx(0.55)

    mov.volumeDown(0.15)
    assert mov._volume == pytest.approx(0.40)
    assert player.volume == pytest.approx(0.40)


def test_moviestim_volume_up_down_updates_stored_volume_for_audio_track():
    """volumeUp and volumeDown keep self._volume synced with audio track."""
    mov = _make_bare_moviestim(
        decoder_plays_audio=False, no_audio=False, volume=0.5
    )
    track = SimpleNamespace(volume=0.5)
    mov._audioTrack = track

    mov.volumeUp(0.25)
    assert track.volume == pytest.approx(0.75)
    assert mov._volume == pytest.approx(0.75)

    mov.volumeDown(0.3)
    assert track.volume == pytest.approx(0.45)
    assert mov._volume == pytest.approx(0.45)

    mov.muted = True
    assert track.volume == pytest.approx(0.0)
    mov.muted = False
    assert track.volume == pytest.approx(0.45)


def test_moviestim_controls_guard_missing_player():
    """Audio and pause controls must not raise when _player is None."""
    mov = _make_bare_moviestim(
        decoder_plays_audio=True, no_audio=False, volume=0.5
    )
    mov._player = None

    assert mov.muted is False
    mov.muted = True
    assert mov.volume == pytest.approx(0.5)

    mov.volume = 0.4
    assert mov._volume == pytest.approx(0.4)
    mov.volumeUp(0.1)
    assert mov._volume == pytest.approx(0.5)
    mov.volumeDown(0.2)
    assert mov._volume == pytest.approx(0.3)

    mov.pause(log=False)
    assert mov._playbackStatus != PAUSED


def test_moviestim_unload_handles_partially_initialized_instance():
    """unload must not raise AttributeError when _isLoaded was never set."""
    mov = object.__new__(MovieStim)
    mov.unload()
