import importlib
import sys
import weakref
from copy import copy
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from psychopy import visual, colors, core
from psychopy.tests import skip_under_vm, utils
from psychopy.tests.test_visual.test_basevisual import _TestColorMixin
from psychopy.tools.stimulustools import serialize
from psychopy import colors

from psychopy.visual.window import OpenWinList


# Colours the captured triangle cycles through. Any two of them differ by at
# least half the range in some channel, so a frame which came back out of
# order, duplicated or missing is unmistakable even after a lossy codec.
CAPTURE_COLORS = ('red', 'green', 'blue', 'yellow', 'magenta', 'cyan')

# How far a decoded pixel may sit from the colour that was drawn. Encoding to
# H.264 moves a solid patch by a value or two, so this is loose enough for the
# codec while staying far tighter than the gap between any two of the colours
# above.
COLOR_TOL = 16


def _decodeMovieFrames(filename):
    """Decode every frame of a movie file.

    Read with PyAV directly rather than through `MovieStim`, so that what
    reached the file is established independently of the playback path which
    the same test goes on to exercise.

    Parameters
    ----------
    filename : str or Path
        Movie file to read.

    Returns
    -------
    list
        One 8-bit `(height, width, 3)` RGB array per frame, in the order they
        are played back in.

    """
    import av

    frames = []
    with av.open(str(filename)) as container:
        for frame in container.decode(video=0):
            frames.append(frame.to_ndarray(format='rgb24'))

    return frames


def _frameSize(win):
    """Size of the frames captured from a window, `(width, height)`.

    Frames are captured at the size of the window's framebuffer, which on a
    high-DPI (e.g. Retina) display is bigger than the window.

    """
    return tuple(int(s) for s in win.frameBufferSize)


def _assertCenterColor(frame, colorName, context):
    """Check the middle of a captured frame is the colour drawn there.

    The triangle is centred on the window and covers the middle pixel, so that
    pixel says which of `CAPTURE_COLORS` the frame was drawn in.

    Parameters
    ----------
    frame : numpy.ndarray
        Frame as an 8-bit `(height, width, 3)` RGB array.
    colorName : str
        Name of the colour the triangle was drawn in.
    context : str
        Included in the failure message to say which frame is at fault.

    """
    height, width = frame.shape[:2]
    center = frame[height // 2, width // 2].astype(int)
    expected = np.asarray(
        colors.Color(colorName, 'named').rgb255, dtype=int)

    assert np.abs(center - expected).max() <= COLOR_TOL, (
        "{}: expected a {} triangle (RGB {}) but the middle of the frame is "
        "RGB {}".format(
            context, colorName,
            tuple(int(val) for val in expected),
            tuple(int(val) for val in center)))


class _DummyWin:
    """Stand-in for a Window, so these tests need no GL context."""


class TestOpenWinList:
    def test_append(self):
        winList = OpenWinList()
        win = _DummyWin()
        winList.append(win)
        # the window is stored as a weak reference, not by value
        assert isinstance(winList[0], weakref.ref)
        assert winList[0]() is win

    def test_append_keeps_order(self):
        """Consumers treat `openWindows[0]` as the primary window."""
        winList = OpenWinList()
        wins = [_DummyWin() for _ in range(3)]
        for win in wins:
            winList.append(win)
        assert [ref() for ref in winList] == wins

    def test_append_does_not_keep_win_alive(self):
        """The whole point of the weak references: appending must not pin
        the window in memory.

        """
        winList = OpenWinList()
        win = _DummyWin()
        finalized = []
        weakref.finalize(win, finalized.append, True)
        winList.append(win)
        del win  # list holds the only remaining reference
        assert finalized == [True]
        assert winList[0]() is None

    def test_remove(self):
        winList = OpenWinList()
        first, second = _DummyWin(), _DummyWin()
        winList.append(first)
        winList.append(second)
        winList.remove(first)
        # only `first` should be gone
        assert [ref() for ref in winList] == [second]

    def test_remove_after_dead_ref(self):
        """A dead reference earlier in the list must not mask the removal."""
        winList = OpenWinList()
        dead, target = _DummyWin(), _DummyWin()
        winList.append(dead)
        winList.append(target)
        del dead  # first entry is now a dead weakref
        winList.remove(target)
        # the dead ref is purged and the target is deregistered
        assert list(winList) == []

    def test_remove_purges_dead_refs(self):
        winList = OpenWinList()
        deadFirst, deadSecond, keep = _DummyWin(), _DummyWin(), _DummyWin()
        for win in (deadFirst, deadSecond, keep):
            winList.append(win)
        del deadFirst, deadSecond
        # removing a window which was never added still purges dead refs
        winList.remove(_DummyWin())
        assert [ref() for ref in winList] == [keep]


class TestCloseOnInitError:
    """Tests for `closeOnInitError`, which closes a window whose `__init__`
    raises partway rather than leaving it open."""

    class _Opener:
        """Stand-in for a class which opens a native window in `__init__`."""
        def __init__(self, error=None, closeError=None):
            self.closed = False
            self._closeError = closeError
            if error is not None:
                raise error

        def _closeAfterFailedInit(self):
            if self._closeError is not None:
                raise self._closeError
            self.closed = True

    def _decorated(self):
        """Get a subclass of `_Opener` with its `__init__` decorated."""
        from psychopy.visual.backends._base import closeOnInitError

        class DecoratedOpener(self._Opener):
            @closeOnInitError
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)

        return DecoratedOpener

    def test_closesAndReraises(self):
        """The window is closed, and the error `__init__` raised still reaches
        the caller."""
        instances = []

        class Recording(self._decorated()):
            def __init__(self, *args, **kwargs):
                instances.append(self)
                super().__init__(*args, **kwargs)

        with pytest.raises(RuntimeError, match="failed partway"):
            Recording(error=RuntimeError("failed partway"))

        assert instances[0].closed

    def test_closeErrorDoesNotMaskInitError(self):
        """An error closing the window is logged rather than replacing the
        error `__init__` raised, which is what explains the failure."""
        with pytest.raises(RuntimeError, match="failed partway"):
            self._decorated()(
                error=RuntimeError("failed partway"),
                closeError=ValueError("could not close"))

    def test_noCloseWithoutError(self):
        """A window which initializes fine is left open."""
        assert not self._decorated()().closed

    def test_keepsSignature(self):
        """The decorated `__init__` reports the signature of the original, which
        serializing stimuli (amongst other things) relies on."""
        import inspect
        assert 'gammaErrorPolicy' in inspect.signature(visual.Window).parameters


class TestWindowFailedInit:
    """A window which fails to initialize after its native window has opened
    should close that window, rather than leaving it open (a fullscreen one
    covering the screen) until the process exits."""

    @pytest.fixture
    def nativeWindows(self, monkeypatch):
        """Record the native (pyglet) windows the backend creates."""
        from psychopy.visual.backends import pygletbackend

        created = []
        origWindow = pygletbackend.pygletgl.Window

        def recordingWindow(*args, **kwargs):
            nativeWin = origWindow(*args, **kwargs)
            created.append(nativeWin)
            return nativeWin

        monkeypatch.setattr(pygletbackend.pygletgl, 'Window', recordingWindow)

        return created

    def test_closedIfWindowFails(self, monkeypatch, nativeWindows):
        """`Window.__init__` raising after the backend was created closes the
        backend's window."""
        def failSetupGL(self):
            raise RuntimeError("simulated failure setting up OpenGL")

        monkeypatch.setattr(visual.Window, '_setupGL', failSetupGL)

        # Hold on to the error while checking, as pytest does when reporting a
        # failure. Its traceback keeps the half-made `Window` alive, so its
        # `__del__` can't be what closes the native window.
        with pytest.raises(RuntimeError, match="simulated failure") as excinfo:
            visual.Window(winType='pyglet', autoLog=False)

        assert excinfo.traceback
        assert len(nativeWindows) == 1, "Expected one native window to be made."
        assert nativeWindows[0].context is None, (
            "Native window was left open after `Window.__init__` failed.")

    def test_closedIfBackendFails(self, monkeypatch, nativeWindows):
        """The backend raising after it created its native window closes that
        window, even though `Window` never got a reference to the backend."""
        from psychopy.visual.backends import pygletbackend

        def failGetRenderer():
            raise RuntimeError("simulated failure querying the renderer")

        monkeypatch.setattr(
            pygletbackend.GL.gl_info, 'get_renderer', failGetRenderer)

        # hold on to the error while checking, see `test_closedIfWindowFails`
        with pytest.raises(RuntimeError, match="simulated failure") as excinfo:
            visual.Window(winType='pyglet', autoLog=False)

        assert excinfo.traceback
        assert len(nativeWindows) == 1, "Expected one native window to be made."
        assert nativeWindows[0].context is None, (
            "Native window was left open after the backend failed.")


def _getCoreGraphics():
    """Load the CoreGraphics functions used to check display capture."""
    import ctypes
    import ctypes.util

    cg = ctypes.cdll.LoadLibrary(ctypes.util.find_library('CoreGraphics'))
    cg.CGDisplayIsCaptured.restype = ctypes.c_bool
    cg.CGDisplayIsCaptured.argtypes = [ctypes.c_uint32]
    cg.CGDisplayRelease.argtypes = [ctypes.c_uint32]
    cg.CGMainDisplayID.restype = ctypes.c_uint32

    return cg


@skip_under_vm
@pytest.mark.skipif(
    sys.platform != 'darwin', reason="display capture is specific to macOS")
class TestFullscreenDisplayCapture:
    """A fullscreen pyglet window captures its display on macOS, which shows
    black over everything else. Closing the window has to release it again,
    otherwise the display stays black until the process exits."""

    @pytest.fixture
    def cg(self):
        """CoreGraphics, releasing the main display afterwards so a failure
        here doesn't leave the rest of the session running behind a black
        screen."""
        cg = _getCoreGraphics()
        yield cg
        cg.CGDisplayRelease(cg.CGMainDisplayID())

    @staticmethod
    def _openFullscreen():
        win = visual.Window(fullscr=True, screen=0, autoLog=False)
        win.flip()

        return win, win.backend.winHandle.screen._cg_display_id

    def test_releasedOnClose(self, cg):
        """Closing a fullscreen window releases its display."""
        win, displayID = self._openFullscreen()
        try:
            assert cg.CGDisplayIsCaptured(displayID), (
                "Display wasn't captured for the fullscreen window, so this "
                "test can't check it is released.")
        finally:
            win.close()

        assert not cg.CGDisplayIsCaptured(displayID), (
            "Display is still captured after its fullscreen window closed.")

    def test_keptForOtherFullscreenWindow(self, cg):
        """The display stays captured while another fullscreen window is still
        open on it, and is released once that one closes too."""
        firstWin, displayID = self._openFullscreen()
        secondWin, _ = self._openFullscreen()
        try:
            firstWin.close()
            assert cg.CGDisplayIsCaptured(displayID), (
                "Display was released while a fullscreen window was still "
                "open on it.")
        finally:
            firstWin.close()
            secondWin.close()

        assert not cg.CGDisplayIsCaptured(displayID), (
            "Display is still captured after both fullscreen windows closed.")


class TestWindow:
    def test_serialization(self):
        # make window
        win = visual.Window()
        try:
            # serialize window
            params = serialize(win, includeClass=True)
            # get class
            mod = importlib.import_module(params.pop('__module__'))
            cls = getattr(mod, params.pop('__class__'))
            # check class is Window
            assert isinstance(win, cls)
            # recreate win from params
            dupe = cls(**params)
            # delete duplicate
            dupe.close()
        finally:
            win.close()

    def test_background_image_fit(self):
        _baseCases = [
            # no fitting
            {"fit": None, "image": "default.png",
             "sizes": {'wide': 256, 'tall': 256, 'large': 256, 'small': 256}},
            # cover
            {"fit": "cover", "image": "default.png",
             "sizes": {'wide': 500, 'tall': 500, 'large': 500, 'small': 200}},
            # contain
            {"fit": "contain", "image": "default.png",
             "sizes": {'wide': 200, 'tall': 200, 'large': 500, 'small': 200}},
            # fill
            {"fit": "fill", "image": "default.png",
             "sizes": {'wide': "fill", 'tall': "fill", 'large': 500, 'small': 200}},
            # scaleDown
            {"fit": "scaleDown", "image": "default.png",
             "sizes": {'wide': 200, 'tall': 200, 'large': 256, 'small': 200}},

        ]
        cases = []
        # Create version of each case with different units
        for units in ["pix", "height", "norm"]:
            theseCases = copy(_baseCases)
            for case in theseCases:
                case['units'] = units
                cases.append(case)
        # Additional level of variation: window sizes
        sizes = {
            "wide": (500, 200),
            "tall": (200, 500),
            "large": (500, 500),
            "small": (200, 200),
        }

        for sizeTag, size in sizes.items():
            win = visual.Window(size=size)
            try:
                for case in cases:
                    # Set image and fit
                    win.backgroundFit = case['fit']
                    win.backgroundImage = case['image']
                    win.flip()
                    # Compare
                    imgName = Path(case['image']).stem
                    filename = f"test_win_bg_{sizeTag}_{case['sizes'][sizeTag]}_{imgName}.png"
                    # win.getMovieFrame(buffer='back').save(Path(utils.TESTS_DATA_PATH) / filename)
                    try:
                        utils.compareScreenshot(Path(utils.TESTS_DATA_PATH) / filename, win, crit=7)
                    except AssertionError as err:
                        raise AssertionError(f"Window did not look as expected when:\n"
                                             f"backgroundImage={case['image']},\n"
                                             f"backgroundFit={case['fit']},\n"
                                             f"size={sizeTag},\n"
                                             f"units={case['units']}\n"
                                             f"\n"
                                             f"Original error:"
                                             f"{err}")
            finally:
                # Close
                win.close()

    def test_win_color_with_image(self):
        """
        Test that the window color is still visible under the background image
        """
        cases = [
            "red",
            "blue",
            "green",
        ]

        win = visual.Window(size=(200, 200), backgroundImage="default.png", backgroundFit="contain")
        try:
            for case in cases:
                # Set window color
                win.color = case
                # Draw with background
                win.flip()
                # Check
                filename = f"test_win_bgcolor_{case}.png"
                # win.getMovieFrame(buffer='back').save(Path(utils.TESTS_DATA_PATH) / filename)
                utils.compareScreenshot(Path(utils.TESTS_DATA_PATH) / filename, win, crit=10)
        finally:
            win.close()

    def test_window_colors(self):
        win = visual.Window(size=(200, 200))

        try:
            for case in _TestColorMixin.colorTykes + _TestColorMixin.colorExemplars:
                # Go through all TestColorMixin cases
                for colorSpace, color in case.items():
                    # Make color to compare against
                    target = colors.Color(color, colorSpace)
                    # Set each colorspace/color combo
                    win.colorSpace = colorSpace
                    win.color = color
                    win.flip()
                    # Check that the middle pixel is this color
                    utils.comparePixelColor(
                        win, target,
                        coord=(0, 0),
                        context=f"win_{color}_{colorSpace}")
        finally:
            win.close()


class TestWindowMovieFrames:
    """Grabbing frames from a window and writing them to disk.

    A triangle is redrawn in a different colour on every frame, so that the
    frames which reach the file can be told apart and put in order. That is
    what makes it possible to say whether every captured frame was written,
    rather than only whether the file has some frames in it.

    """
    WIN_SIZE = (128, 128)
    N_FRAMES = 12
    FPS = 30

    @pytest.fixture(scope='class')
    @classmethod
    def captureWin(cls):
        """Window the image tests capture from.

        Shared rather than opened per test, both because opening a window is
        slow and because the tests which use it only need somewhere to draw;
        each clears the captured frames as it starts, so they stay independent
        of one another. The movie test opens its own, since it has to close the
        window it captured from.

        """
        win = visual.Window(
            size=cls.WIN_SIZE, allowGUI=False, autoLog=False, color='black')
        yield win
        win.close()

    def _captureColorCycle(self, win, nFrames):
        """Draw a triangle in a new colour each frame, capturing every one.

        Parameters
        ----------
        win : psychopy.visual.Window
            Window to draw into and capture from.
        nFrames : int
            Number of frames to draw and capture.

        Returns
        -------
        list
            Name of the colour drawn on each frame, in the order drawn.

        """
        triangle = visual.Polygon(win, edges=3, radius=0.7, autoLog=False)

        win.movieFrames = []  # anything a previous test left behind

        drawn = []
        for n in range(nFrames):
            color = CAPTURE_COLORS[n % len(CAPTURE_COLORS)]
            triangle.fillColor = color
            triangle.draw()
            # Captured before the flip, which is where the frame just drawn
            # still is. Flipping first would leave the back buffer cleared and
            # every captured frame identical.
            win.getMovieFrame(buffer='back')
            drawn.append(color)
            win.flip()

        return drawn

    def test_saveSingleFrameAsImage(self, captureWin, tmp_path):
        """A single captured frame is written as one image file.

        `saveMovieFrames()` only writes one file when one frame was captured;
        with more on the stack it numbers them instead, which
        `test_saveFramesAsImageSequence` covers.

        """
        imageFile = tmp_path / 'frame.png'

        drawn = self._captureColorCycle(captureWin, 1)
        assert len(captureWin.movieFrames) == 1

        captureWin.saveMovieFrames(str(imageFile))

        # the stack is emptied once the frames have been written
        assert captureWin.movieFrames == []

        assert imageFile.is_file(), "no image was written to {}".format(
            imageFile)

        with Image.open(imageFile) as image:
            assert image.size == _frameSize(captureWin)
            frame = np.asarray(image.convert('RGB'))

        _assertCenterColor(frame, drawn[0], 'the saved image')

    def test_saveFramesAsImageSequence(self, captureWin, tmp_path):
        """Several captured frames are written as numbered image files."""
        drawn = self._captureColorCycle(captureWin, self.N_FRAMES)
        captureWin.saveMovieFrames(str(tmp_path / 'frame.png'))

        written = sorted(tmp_path.glob('frame*.png'))
        assert len(written) == self.N_FRAMES, (
            "captured {} frames but {} image(s) were written".format(
                self.N_FRAMES, len(written)))

        # the numbering runs in the order the frames were captured
        for frameN, (imageFile, color) in enumerate(zip(written, drawn)):
            with Image.open(imageFile) as image:
                assert image.size == _frameSize(captureWin)
                frame = np.asarray(image.convert('RGB'))

            _assertCenterColor(frame, color, 'image {}'.format(imageFile.name))

    def test_saveFramesAsMovieAndPlayBack(self, tmp_path):
        """Captured frames are written as a movie which plays back from disk.

        Every frame captured must reach the file: a writer which dropped or
        repeated frames would still produce a playable movie, so the frames are
        counted and their colours checked against the order they were drawn in.
        The movie is then played back with a `MovieStim`, with the window which
        recorded it closed, so that what is on screen can only have come off
        the disk.

        """
        movieFile = tmp_path / 'movie.mp4'

        # The playback window is opened first so that the capture window can be
        # closed before playback begins. Only the capture window has to be gone
        # for the movie to be coming off the disk, and opening a window once
        # every window has been closed tears down and rebuilds the GL context,
        # which is fragile across backends.
        playbackWin = visual.Window(
            size=self.WIN_SIZE, allowGUI=False, autoLog=False)
        try:
            captureWin = visual.Window(
                size=self.WIN_SIZE, allowGUI=False, autoLog=False,
                color='black')
            try:
                drawn = self._captureColorCycle(captureWin, self.N_FRAMES)
                assert len(captureWin.movieFrames) == self.N_FRAMES
                frameSize = _frameSize(captureWin)

                captureWin.saveMovieFrames(str(movieFile), fps=self.FPS)
            finally:
                captureWin.close()

            assert movieFile.is_file(), "no movie was written to {}".format(
                movieFile)

            # --- what actually reached the file ---
            frames = _decodeMovieFrames(movieFile)

            assert len(frames) == self.N_FRAMES, (
                "captured {} frames but the movie holds {}".format(
                    self.N_FRAMES, len(frames)))

            for frameN, (frame, color) in enumerate(zip(frames, drawn)):
                assert frame.shape[:2] == frameSize[::-1], (
                    "frame {} is {} rather than the window's framebuffer "
                    "{}".format(frameN, frame.shape[:2], frameSize[::-1]))
                _assertCenterColor(
                    frame, color, 'frame {} of the movie'.format(frameN))

            # --- playing it back ---
            movie = visual.MovieStim(
                playbackWin, str(movieFile), noAudio=True, autoStart=False,
                loop=False, size=self.WIN_SIZE, autoLog=False)
            try:
                assert tuple(movie.frameSize) == frameSize
                assert movie.duration == pytest.approx(
                    self.N_FRAMES / self.FPS, abs=1.0 / self.FPS)

                movie.play()

                # Drawn until the movie runs out rather than a fixed number of
                # times. Playback advances with wall-clock time, not with
                # flips, and without vsync (e.g. under Xvfb) flips return
                # immediately, so any fixed number of them can be over before
                # the movie is. The loop is bounded by time instead, with some
                # slack for the decoder starting up on a slow machine.
                deadline = core.getTime() + movie.duration + 5.0
                while not movie.isFinished and core.getTime() < deadline:
                    movie.draw()
                    playbackWin.flip()

                assert movie.isFinished, (
                    "the movie did not play through to the end")
            finally:
                movie.unload()
        finally:
            playbackWin.close()



class TestOutOfGamut:
    """How `outOfGamut` shows pixels outside the displayable range.

    Additive blending into a window with an FBO lets colours go out of range;
    the left half of the window is driven too high and the right half too low.
    The FBO is only copied to the back buffer (through the shader which clips
    or adds noise) by `flip()`, and reading the front buffer afterwards is
    unreliable (it reads as black on virtual machines), so the copy is done
    here as `flip()` does it, minus the swap, and the back buffer read.

    """
    WIN_SIZE = (64, 64)

    @pytest.fixture(scope='class')
    @classmethod
    def fboWin(cls):
        win = visual.Window(
            size=cls.WIN_SIZE, allowGUI=False, autoLog=False,
            color=(0, 0, 0), useFBO=True, blendMode='add')
        if not win.useFBO:
            win.close()
            pytest.skip("framebuffer objects are not supported here")
        yield win
        win.close()

    @staticmethod
    def _renderOutOfGamut(win):
        """Draw out of range colours, copy the FBO to the back buffer and read
        it back as an array of RGB pixels, rows from the bottom up."""
        import ctypes
        import psychopy.tools.pygletgl as GL

        # each adds 0.5 to the 0.5 the background is stored as in the FBO, so
        # the left half reaches 1.5 and the right half -0.5
        for color in ((1, 1, 1), (-1, -1, -1)):
            x = -0.5 if color[0] > 0 else 0.5
            rect = visual.Rect(
                win, pos=(x, 0), size=(1, 2), units='norm', lineWidth=0,
                fillColor=color, colorSpace='rgb', autoLog=False)
            rect.draw()
            rect.draw()

        w, h = (int(dim) for dim in win.frameBufferSize)
        pixels = np.empty((h, w, 4), dtype=np.uint8)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, 0)
        GL.glDisable(GL.GL_BLEND)
        try:
            win._prepareFBOrender()
            GL.glActiveTexture(GL.GL_TEXTURE0)
            if win.USE_LEGACY_GL:
                GL.glEnable(GL.GL_TEXTURE_2D)
                GL.glColor3f(1.0, 1.0, 1.0)
            GL.glBindTexture(GL.GL_TEXTURE_2D, win.frameTexture)
            win._renderFBO()
            win._finishFBOrender()

            GL.glReadBuffer(GL.GL_BACK)
            GL.glReadPixels(
                0, 0, w, h, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE,
                pixels.ctypes.data_as(ctypes.POINTER(GL.GLubyte)))
        finally:
            GL.glEnable(GL.GL_BLEND)
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, win.frameBuffer)
            GL.glReadBuffer(GL.GL_COLOR_ATTACHMENT0)
            GL.glClear(GL.GL_COLOR_BUFFER_BIT)

        # away from the edges of the rects
        quarter = w // 4
        tooHigh = pixels[4:-4, 4:quarter * 2 - 4, :3]
        tooLow = pixels[4:-4, quarter * 2 + 4:-4, :3]
        return tooHigh, tooLow

    def test_clip(self, fboWin):
        fboWin.outOfGamut = 'clip'
        tooHigh, tooLow = self._renderOutOfGamut(fboWin)
        assert (tooHigh == 255).all(), "colors above range were not clipped"
        assert (tooLow == 0).all(), "colors below range were not clipped"

    def test_noise(self, fboWin):
        fboWin.outOfGamut = 'noise'
        tooHigh, tooLow = self._renderOutOfGamut(fboWin)
        # red noise for too high, blue noise for too low
        assert (tooHigh[..., 1:] == 0).all()
        assert tooHigh[..., 0].std() > 0
        assert (tooLow[..., :2] == 0).all()
        assert tooLow[..., 2].std() > 0

    def test_invalidValue(self, fboWin):
        with pytest.raises(ValueError):
            fboWin.outOfGamut = 'wrap'
        with pytest.raises(ValueError):
            visual.Window(
                size=self.WIN_SIZE, autoLog=False, outOfGamut='wrap')


class TestMultisampleFBO:
    """Anti-aliasing with `multiSample` when drawing to an FBO.

    Edges of a shape are anti-aliased if pixels along them come out part way
    between the colors of the shape and the background. `ShapeStim` turns
    multisampling on or off with `interpolate`, so drawing it without should
    give only the two colors.

    """
    WIN_SIZE = (64, 64)

    @pytest.fixture(scope='class')
    @classmethod
    def msaaWin(cls):
        try:
            win = visual.Window(
                size=cls.WIN_SIZE, allowGUI=False, autoLog=False,
                color='black', useFBO=True, multiSample=True, numSamples=4,
                allowStencil=True)
        except RuntimeError as err:
            # the display can't make a window in the configuration needed
            pytest.skip("could not open a window: {}".format(err))
        if not (win.useFBO and win._frameBufferResolve is not None):
            win.close()
            pytest.skip("multisampled framebuffer objects are not supported")
        yield win
        win.close()

    @staticmethod
    def _countEdgePixels(win, interpolate):
        """Draw a white triangle and count the pixels in the back buffer that
        are neither black nor white."""
        triangle = visual.Polygon(
            win, edges=3, radius=0.7, fillColor='white', lineWidth=0,
            interpolate=interpolate, autoLog=False)
        triangle.draw()
        pixels = win._getPixels(buffer='back', includeAlpha=False)
        win.flip()
        return int(((pixels > 0) & (pixels < 255)).any(axis=-1).sum())

    def test_antialiased(self, msaaWin):
        assert self._countEdgePixels(msaaWin, interpolate=True) > 0, (
            "edges were not anti-aliased")

    def test_notAntialiasedWithoutInterpolate(self, msaaWin):
        from psychopy.tools.pygletgl import gl_info

        # Software renderers (e.g. on CI machines without a GPU) don't follow
        # the OpenGL spec when multisampling is turned off while drawing to a
        # multisampled framebuffer. Apple's still anti-aliases the shape, and
        # Mesa's llvmpipe writes depth and stencil to only one sample.
        renderer = gl_info.get_renderer()
        if any(name in renderer.lower() for name in ('software', 'llvmpipe')):
            pytest.skip(
                "renderer {!r} ignores GL_MULTISAMPLE being disabled".format(
                    renderer))
        assert self._countEdgePixels(msaaWin, interpolate=False) == 0, (
            "edges were anti-aliased with renderer {!r}".format(renderer))

    def test_backBufferNotMultisampled(self, msaaWin):
        """The FBO is multisampled rather than the back buffer it's copied to,
        so that displays without multisampled back buffers can be used."""
        import ctypes
        import psychopy.tools.pygletgl as GL

        samples = GL.GLint()
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, 0)
        try:
            GL.glGetIntegerv(GL.GL_SAMPLE_BUFFERS, ctypes.byref(samples))
        finally:
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, msaaWin.frameBuffer)
        assert samples.value == 0

    def test_withoutMultiSample(self):
        """Without `multiSample` the FBO is made as before."""
        win = visual.Window(
            size=self.WIN_SIZE, allowGUI=False, autoLog=False, color='black',
            useFBO=True)
        try:
            if not win.useFBO:
                pytest.skip("framebuffer objects are not supported here")
            assert win._frameBufferResolve is None
            assert self._countEdgePixels(win, interpolate=True) == 0
        finally:
            win.close()

    def test_flipWithoutGLErrors(self, msaaWin):
        """Resolving and copying the frame to the back buffer works."""
        import psychopy.tools.pygletgl as GL

        while GL.glGetError() != GL.GL_NO_ERROR:  # left by anything earlier
            pass
        triangle = visual.Polygon(
            msaaWin, edges=3, radius=0.7, fillColor='white', autoLog=False)
        triangle.draw()
        msaaWin.getMovieFrame(buffer='back')
        msaaWin.movieFrames = []
        msaaWin.flip()
        assert GL.glGetError() == GL.GL_NO_ERROR

    def test_stencil(self, msaaWin):
        """The multisampled FBO has a stencil buffer, which apertures use."""
        aperture = visual.Aperture(msaaWin, size=0.5, units='norm')
        aperture.enabled = True
        try:
            visual.Rect(
                msaaWin, size=(2, 2), units='norm', fillColor='white',
                lineWidth=0, autoLog=False).draw()
            pixels = msaaWin._getPixels(buffer='back', includeAlpha=False)
        finally:
            aperture.enabled = False
            msaaWin.flip()
        h, w = pixels.shape[:2]
        assert (pixels[h // 2, w // 2] == 255).all(), "center not drawn"
        assert (pixels[1, 1] == 0).all(), "aperture did not mask the corner"


class TestWindowFramePeriod:
    """`monitorFramePeriod` and `refreshThreshold` initialization and updates."""

    WIN_SIZE = (64, 64)

    @pytest.mark.parametrize('osRate,expectedRate', [
        (120.0, 120.0),
        (None, 60.0),
    ])
    def test_checkTiming_false_uses_os_refresh_rate_or_60hz(
            self, monkeypatch, osRate, expectedRate):
        from psychopy.visual.backends.pygletbackend import PygletBackend

        monkeypatch.setattr(PygletBackend, 'getRefreshRate', lambda self: osRate)
        win = visual.Window(
            size=self.WIN_SIZE, winType='pyglet', checkTiming=False,
            allowGUI=False, autoLog=False)
        try:
            assert win._monitorFrameRate is None
            assert win.monitorFramePeriod == pytest.approx(1.0 / expectedRate)
            assert win.refreshThreshold == pytest.approx(
                (1.0 / expectedRate) * 1.2)
        finally:
            win.close()

    def test_getActualFrameRate_updates_period_and_threshold(self, monkeypatch):
        from psychopy.visual.backends.pygletbackend import PygletBackend

        monkeypatch.setattr(PygletBackend, 'getRefreshRate', lambda self: 60.0)
        win = visual.Window(
            size=self.WIN_SIZE, winType='pyglet', checkTiming=False,
            allowGUI=False, autoLog=False)
        try:
            assert win._monitorFrameRate is None
            assert win.monitorFramePeriod == pytest.approx(1.0 / 60.0)

            def fakeFlip():
                if win.recordFrameIntervals:
                    win.frameIntervals.append(1.0 / 144.0)

            monkeypatch.setattr(win, 'flip', fakeFlip)
            rate = win.getActualFrameRate(
                nIdentical=5, nMaxFrames=20, nWarmUpFrames=2)

            assert rate == pytest.approx(144.0)
            assert win._monitorFrameRate == pytest.approx(144.0)
            assert win.monitorFramePeriod == pytest.approx(1.0 / 144.0)
            assert win.refreshThreshold == pytest.approx((1.0 / 144.0) * 1.2)
        finally:
            win.close()

    def test_getActualFrameRate_failure_preserves_existing_period(
            self, monkeypatch):
        from psychopy.visual.backends.pygletbackend import PygletBackend

        monkeypatch.setattr(PygletBackend, 'getRefreshRate', lambda self: 120.0)
        win = visual.Window(
            size=self.WIN_SIZE, winType='pyglet', checkTiming=False,
            allowGUI=False, autoLog=False)
        try:
            intervals = [0.005, 0.025, 0.004, 0.030, 0.003, 0.040]

            def unstableFlip():
                if win.recordFrameIntervals:
                    win.frameIntervals.append(intervals.pop(0))

            monkeypatch.setattr(win, 'flip', unstableFlip)
            rate = win.getActualFrameRate(
                nIdentical=5, nMaxFrames=len(intervals), nWarmUpFrames=0,
                threshold=0.1)

            assert rate is None
            assert win._monitorFrameRate is None
            assert win.monitorFramePeriod == pytest.approx(1.0 / 120.0)
            assert win.refreshThreshold == pytest.approx((1.0 / 120.0) * 1.2)
        finally:
            win.close()
