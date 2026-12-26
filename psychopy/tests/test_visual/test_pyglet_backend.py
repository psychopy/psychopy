"""Tests for the pyglet window backend."""
import sys

from psychopy.tests import skip_under_vm
import numpy as np
import pytest


@pytest.fixture(scope='module')
def win():
    from psychopy import visual
    win = visual.Window((200, 150), winType='pyglet', allowGUI=False,
                        autoLog=False)
    yield win
    win.close()


@skip_under_vm(reason="Pyglet doesn't work on (macOS) virtual machine")
@pytest.mark.parametrize('dpiScaling', [None, 'stretch'])
def test_pyglet_mouse_pos(win, monkeypatch, dpiScaling):
    """Check mouse positions reported by pyglet are converted to framebuffer
    pixels relative to the center of the window, without being scaled twice on
    high DPI (e.g. Retina) displays."""
    import pyglet

    if dpiScaling is not None:
        if not hasattr(pyglet.options, 'dpi_scaling'):
            pytest.skip("pyglet < 2.1 has no `dpi_scaling` option")
        monkeypatch.setattr(pyglet.options, 'dpi_scaling', dpiScaling)

    # Since pyglet 2.1 the cursor position is reported in framebuffer pixels
    # (unless DPI scaling is 'stretch'), before that in window coordinates
    current = getattr(pyglet.options, 'dpi_scaling', None)
    if current is not None and current != 'stretch':
        bufferToReported = 1.0
    else:
        bufferToReported = 1.0 / win.getContentScaleFactor()

    w, h = win.size  # framebuffer pixels
    handle = win.winHandle
    for frac in [(.5, .5), (.75, .25), (0., 1.)]:
        x = frac[0] * w * bufferToReported
        y = frac[1] * h * bufferToReported
        expected = ((frac[0] - .5) * w, (frac[1] - .5) * h)

        assert np.allclose(win.backend._windowCoordsToPix((x, y)), expected)

        handle._mouse_x, handle._mouse_y = x, y
        assert np.allclose(win.backend.getMousePos(), expected), frac


def _glViewport(win):
    """Viewport set in the OpenGL context of `win`, as `(x, y, w, h)`."""
    import psychopy.tools.pygletgl as GL

    win.backend.setCurrent()
    viewport = (GL.GLint * 4)()
    GL.glGetIntegerv(GL.GL_VIEWPORT, viewport)
    return tuple(viewport)


@skip_under_vm(reason="Pyglet doesn't work on (macOS) virtual machine")
def test_pyglet_resize_two_windows():
    """A resize sets the viewport of the window resized, to the size of its
    own framebuffer, not that of whichever window was made last or is
    current."""
    import psychopy.tools.pygletgl as GL
    from psychopy import visual

    first = visual.Window((200, 150), winType='pyglet', allowGUI=False,
                          autoLog=False)
    second = visual.Window((300, 200), winType='pyglet', allowGUI=False,
                           autoLog=False, pos=(320, 0))
    try:
        # mark each window's viewport, so any change to either can be seen
        for win in (first, second):
            win.backend.setCurrent()
            GL.glViewport(0, 0, 10, 10)

        # resize the first window while the second is current
        second.backend.setCurrent()
        first.backend.onResize(*first.clientSize)

        firstW, firstH = first.frameBufferSize
        assert _glViewport(first) == (0, 0, firstW, firstH)
        assert _glViewport(second) == (0, 0, 10, 10)
    finally:
        second.close()
        first.close()


def test_pyglet_x_displays_shared(monkeypatch):
    """On Linux, windows of an X screen share one pyglet display (an X server
    connection, which pyglet never closes), and a missing X screen (e.g. with
    Xinerama) falls back to X screen 0's display without being tried again."""
    import types
    from psychopy.visual.backends import pygletbackend

    class NoSuchDisplayException(Exception):
        pass

    opened = []

    class FakeDisplay:
        def __init__(self, x_screen=0):
            opened.append(x_screen)
            if x_screen > 1:  # only X screens 0 and 1 exist
                raise NoSuchDisplayException(x_screen)
            self.x_screen = x_screen

    default = FakeDisplay(x_screen=0)
    opened.clear()
    fakeModule = types.SimpleNamespace(
        Display=FakeDisplay,
        xlib=types.SimpleNamespace(NoSuchDisplayException=NoSuchDisplayException))
    monkeypatch.setattr(pygletbackend, 'pyglet_display', fakeModule)
    monkeypatch.setattr(pygletbackend, '_default_display_', default)
    monkeypatch.setattr(pygletbackend, '_xDisplays', {})

    # X screen 0 is the default display's
    assert pygletbackend._getXDisplay(0) == (default, True)
    # another X screen gets its own display, once
    second, isOwn = pygletbackend._getXDisplay(1)
    assert isOwn and second.x_screen == 1
    assert pygletbackend._getXDisplay(1)[0] is second
    # a missing X screen uses X screen 0's display, tried once
    assert pygletbackend._getXDisplay(2) == (default, False)
    assert pygletbackend._getXDisplay(2) == (default, False)
    assert opened == [1, 2], "a display was opened more than needed"


@pytest.mark.skipif(not sys.platform.startswith('linux'),
                    reason="X displays are only used on Linux")
def test_pyglet_windows_open_no_x_displays():
    """Windows don't each open a pyglet display (an X server connection, which
    pyglet never closes, so would be leaked until the X server refuses more
    connections), but share that of their X screen."""
    from psychopy import visual
    from psychopy.visual.backends import pygletbackend

    displays = pygletbackend.pyglet_display._displays
    first = visual.Window((200, 150), winType='pyglet', allowGUI=False,
                          autoLog=False)
    before = len(displays)
    try:
        for i in range(3):
            visual.Window((200, 150), winType='pyglet', allowGUI=False,
                          autoLog=False).close()
        second = visual.Window((200, 150), winType='pyglet', allowGUI=False,
                               autoLog=False)
        try:
            assert second.winHandle.display is first.winHandle.display
        finally:
            second.close()
        assert len(displays) == before, "windows opened pyglet displays"
    finally:
        first.close()


@skip_under_vm(reason="Pyglet doesn't work on (macOS) virtual machine")
def test_pyglet_resize_after_close():
    """A window's resize is not affected by another having been closed."""
    from psychopy import visual

    first = visual.Window((200, 150), winType='pyglet', allowGUI=False,
                          autoLog=False)
    second = visual.Window((300, 200), winType='pyglet', allowGUI=False,
                           autoLog=False, pos=(320, 0))
    second.close()
    try:
        first.backend.onResize(*first.clientSize)
        firstW, firstH = first.frameBufferSize
        assert _glViewport(first) == (0, 0, firstW, firstH)
    finally:
        first.close()


@skip_under_vm(reason="Pyglet doesn't work on (macOS) virtual machine")
def test_pyglet_set_size_two_windows():
    """Resizing a window through pyglet sets its own viewport and leaves
    another window's alone, even with the other window's context current
    (pyglet 2+ sets the viewport of the current context when resizing)."""
    from psychopy import core, visual

    first = visual.Window((200, 150), winType='pyglet', autoLog=False)
    second = visual.Window((300, 200), winType='pyglet', autoLog=False,
                           pos=(320, 0))
    try:
        secondViewport = _glViewport(second)  # also makes `second` current
        first.winHandle.set_size(260, 180)
        for _ in range(10):  # let pyglet dispatch the resize
            first.backend.dispatchEvents()
            core.wait(.02)

        scale = first.getContentScaleFactor()
        assert _glViewport(first) == \
            (0, 0, int(260 * scale), int(180 * scale))
        assert _glViewport(second) == secondViewport
    finally:
        second.close()
        first.close()


@skip_under_vm(reason="Pyglet doesn't work on (macOS) virtual machine")
def test_pyglet_resize_updates_sizes():
    """After a resize the window knows its new size, the size of its
    framebuffer, and draws to all of it."""
    from psychopy import core, visual

    win = visual.Window((200, 150), winType='pyglet', autoLog=False)
    try:
        scale = win.getContentScaleFactor()
        win.winHandle.set_size(260, 180)  # in window coordinates
        for _ in range(10):  # let pyglet dispatch the resize
            win.backend.dispatchEvents()
            core.wait(.02)

        bufferSize = (int(260 * scale), int(180 * scale))
        assert tuple(win.clientSize) == (260, 180)
        assert tuple(win.frameBufferSize) == bufferSize
        assert tuple(win.viewport) == (0, 0) + bufferSize
        assert win.getContentScaleFactor() == scale
        assert _glViewport(win) == (0, 0) + bufferSize
    finally:
        win.close()


@skip_under_vm(reason="Pyglet doesn't work on (macOS) virtual machine")
def test_pyglet_display_change(monkeypatch):
    """When the framebuffer changes size without the window doing so (as on
    moving to a display with a different pixel density), the scale factor is
    worked out again."""
    from psychopy import visual

    win = visual.Window((200, 150), winType='pyglet', autoLog=False)
    try:
        # as if the window had moved to a display with 3 times the density
        monkeypatch.setattr(
            win.backend, '_getWindowSizes',
            lambda: ((200, 150), (600, 450)))
        win.backend.onResize(200, 150)
        assert tuple(win.frameBufferSize) == (600, 450)
        assert tuple(win.viewport) == (0, 0, 600, 450)
        assert win.getContentScaleFactor() == 3.
    finally:
        monkeypatch.undo()
        win.backend.onResize(200, 150)
        win.close()


@skip_under_vm(reason="Pyglet doesn't work on (macOS) virtual machine")
def test_pyglet_get_refresh_rate(win, monkeypatch):
    """`PygletBackend.getRefreshRate` returns valid OS refresh rates and
    `None` when unavailable or invalid."""
    from types import SimpleNamespace

    rate = win.backend.getRefreshRate()
    assert rate is None or (isinstance(rate, float) and rate > 1)

    screen = win.winHandle.screen
    monkeypatch.setattr(screen, 'get_mode', lambda: SimpleNamespace(rate=119.88))
    assert win.backend.getRefreshRate() == pytest.approx(119.88)

    for badRate in (0, 1, None, float('nan')):
        monkeypatch.setattr(
            screen, 'get_mode', lambda r=badRate: SimpleNamespace(rate=r))
        assert win.backend.getRefreshRate() is None

    monkeypatch.setattr(screen, 'get_mode', lambda: None)
    assert win.backend.getRefreshRate() is None
