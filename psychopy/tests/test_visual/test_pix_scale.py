"""Tests for scaling 'pix' units to framebuffer pixels on high DPI (e.g.
Retina) displays.
"""
from psychopy import event, layout, monitors, visual
from psychopy.tools.monitorunittools import convertToPix
import numpy as np
import pytest


@pytest.fixture(scope='module')
def win():
    win = visual.Window((200, 150), allowGUI=False, autoLog=False)
    yield win
    win.close()


@pytest.fixture
def scaledWin(win):
    """Window with a content scale factor of 3.0, to check that nothing
    assumes Retina displays have a scale factor of 2.0."""
    contentScale, units = win._contentScaleFactor, win.units
    win._contentScaleFactor = 3.0
    yield win
    win._contentScaleFactor, win.units = contentScale, units


@pytest.fixture
def monitorWin(scaledWin):
    """`scaledWin` with a monitor whose dimensions are known, so that 'cm' and
    'deg' units can be converted."""
    monitor = scaledWin.monitor
    scaledWin.monitor = monitors.Monitor(
        'pixScaleTest', width=30.0, distance=57.0, autoLog=False)
    scaledWin.monitor.setSizePix([1440, 900])
    yield scaledWin
    scaledWin.monitor = monitor


# every unit the mouse classes convert between
mouseUnits = ['pix', 'norm', 'height', 'cm', 'deg']


def test_pixScaleFactor(win):
    assert win.pixScaleFactor == win.getContentScaleFactor()


def test_pixScaleFactor_follows_framebuffer(scaledWin):
    # the scale comes from the framebuffer the window got
    assert scaledWin.pixScaleFactor == 3.0


def test_useRetina_follows_framebuffer(scaledWin):
    # `useRetina` reports the framebuffer the window got, and can't be set
    assert scaledWin.useRetina is True
    scaledWin._contentScaleFactor = 1.0
    assert scaledWin.useRetina is False
    with pytest.raises(AttributeError):
        scaledWin.useRetina = True


def test_convertToPix(scaledWin):
    w, h = scaledWin.size  # framebuffer pixels
    pos = np.array([.5, -.25])
    assert np.allclose(
        convertToPix(np.zeros(2), pos, 'norm', scaledWin),
        pos * (w, h) / 2. / 3.)
    assert np.allclose(
        convertToPix(np.zeros(2), pos, 'height', scaledWin), pos * h / 3.)


def test_setScale(scaledWin):
    # 'pix' units are scaled up to framebuffer pixels
    w, h = scaledWin.size
    assert np.allclose(scaledWin.setScale('pix'), (2. / w * 3., 2. / h * 3.))


def test_windowUnitsToBufferPix(scaledWin):
    scaledWin.units = 'pix'
    assert np.allclose(scaledWin._windowUnitsToBufferPix((10, -5)), (30, -15))


def test_layout_vector(scaledWin):
    w, h = scaledWin.size
    vec = layout.Vector((30, -15), 'pix', scaledWin)
    assert np.allclose(vec.norm, (30 / (w / 3.) * 2, -15 / (h / 3.) * 2))
    assert np.allclose(vec.height, (30 / (h / 3.), -15 / (h / 3.)))

    vec.norm = (.5, -.25)
    assert np.allclose(vec.pix, (.5 * w / 3. / 2, -.25 * h / 3. / 2))
    vec.height = (.5, -.25)
    assert np.allclose(vec.pix, (.5 * h / 3., -.25 * h / 3.))


def test_event_mouse_units(scaledWin):
    scaledWin.units = 'pix'
    m = event.Mouse(win=scaledWin)
    assert np.allclose(m._windowUnits2pix(np.array([10., -5.])), (30, -15))
    assert np.allclose(m._pix2windowUnits(np.array([30., -15.])), (10, -5))


@pytest.mark.parametrize('units', mouseUnits)
def test_event_mouse_matches_stimuli(monitorWin, units):
    # the mouse keeps its position in framebuffer pixels, so a position in the
    # window's units must land where a stimulus at that position is drawn
    monitorWin.units = units
    m = event.Mouse(win=monitorWin)
    pos = np.array([.5, -.25])
    bufferPix = convertToPix(np.zeros(2), pos, units, monitorWin) * 3.
    assert np.allclose(m._windowUnits2pix(pos.copy()), bufferPix)
    assert np.allclose(m._pix2windowUnits(bufferPix.copy()), pos)


def test_hardware_mouse_units(scaledWin):
    from psychopy.hardware import mouse

    scaledWin.units = 'pix'
    # `Mouse` is a singleton, so convert without creating an instance
    m = object.__new__(mouse.Mouse)
    m.win = scaledWin
    assert np.allclose(m._windowUnitsToPix((10., -5.)), (30, -15))
    assert np.allclose(m._pixToWindowUnits((30., -15.)), (10, -5))


@pytest.mark.parametrize('units', mouseUnits)
def test_hardware_mouse_matches_stimuli(monitorWin, units):
    from psychopy.hardware import mouse

    # the mouse keeps its position in framebuffer pixels, so a position in the
    # window's units must land where a stimulus at that position is drawn
    monitorWin.units = units
    # `Mouse` is a singleton, so convert without creating an instance
    m = object.__new__(mouse.Mouse)
    m.win = monitorWin
    pos = np.array([.5, -.25])
    bufferPix = convertToPix(np.zeros(2), pos, units, monitorWin) * 3.
    assert np.allclose(m._windowUnitsToPix(pos), bufferPix)
    assert np.allclose(m._pixToWindowUnits(bufferPix), pos)


def test_pixRectToBufferRect(scaledWin):
    # a region centred on (10, -5) 'pix' and 4x2 'pix' in size is 12x6
    # framebuffer pixels, centred 30 pixels right of and 15 below the middle
    w, h = scaledWin.size
    assert scaledWin._pixRectToBufferRect((10, -5), (4, 2)) == \
        (int(w / 2 + 30 - 6), int(h / 2 - 15 - 3), 12, 6)


@pytest.fixture
def patchWin(win, monkeypatch):
    """`win` with a white patch on black, centred on (40, 20) 'pix', in its
    back buffer.

    The screen buffer sensors read the front buffer, which reads as black on
    virtual machines (e.g. CI runners), so they're made to read the back buffer
    instead. What's being tested is where in the window they read.
    """
    units = win.units
    win.units = 'pix'
    win.color = 'black'
    win.flip()  # the back buffer is cleared to the new color by a flip
    patch = visual.Rect(win, pos=(40, 20), size=(10, 10), units='pix',
                        fillColor='white', lineWidth=0, autoLog=False)
    patch.draw()

    getPixels = win._getPixels
    monkeypatch.setattr(
        win, '_getPixels',
        lambda *args, buffer='front', **kwargs: getPixels(
            *args, buffer='back', **kwargs))
    yield win
    win.units = units
    win.color = (0, 0, 0)
    win.flip()


def test_photometer_reads_patch(patchWin):
    from psychopy.hardware.photometer import ScreenBufferPhotometerDevice

    # the photometer must look where the patch is drawn
    onPatch = ScreenBufferPhotometerDevice(
        patchWin, pos=(40, 20), size=(4, 4), units='pix')
    offPatch = ScreenBufferPhotometerDevice(
        patchWin, pos=(-40, -20), size=(4, 4), units='pix')
    assert onPatch.getLum() == pytest.approx(1.0, abs=.02)
    assert offPatch.getLum() == pytest.approx(0.0, abs=.02)


def test_lightSensor_reads_patch(patchWin):
    from psychopy.hardware.lightsensor import ScreenBufferSampler

    # the light sensor must look where the patch is drawn
    onPatch = ScreenBufferSampler(
        patchWin, pos=(40, 20), size=(4, 4), units='pix')
    onPatch.dispatchMessages()
    assert onPatch.responses and onPatch.responses[-1].value


def test_dotSize(scaledWin):
    # `dotSize` is in 'pix' units, and reads back as it was set
    dots = visual.DotStim(scaledWin, nDots=1, dotSize=4, autoLog=False)
    assert dots.dotSize == 4
    dots.dotSize = 6
    assert dots.dotSize == 6


def test_dotSize_drawn(win):
    # a single white dot, in the middle of the window on a black background
    units = win.units
    win.units = 'pix'
    win.color = 'black'
    win.flip()  # the back buffer is cleared to the new color by a flip
    dots = visual.DotStim(
        win, nDots=1, fieldSize=(.01, .01), dotSize=10, speed=0,
        color='white', units='pix', autoLog=False)

    def drawnWidth():
        """Width of the dot as drawn, in 'pix'."""
        win.clearBuffer()
        dots.draw()
        lum = win._getPixels(buffer='back', makeLum=True)
        cols = np.nonzero((lum > 127).any(axis=0))[0]
        return (cols.max() - cols.min() + 1) / win.pixScaleFactor

    try:
        assert drawnWidth() == pytest.approx(10, abs=1)
        # setting the size after the dots are made gives the same size
        dots.dotSize = 10
        assert drawnWidth() == pytest.approx(10, abs=1)
    finally:
        win.units = units
        win.color = (0, 0, 0)
        win.flip()


@pytest.mark.parametrize('units, viewPos', [
    ('pix', (30, -15)), ('height', (.2, -.1)), ('norm', (.3, -.2))])
def test_viewPos(scaledWin, units, viewPos):
    # the view is translated in normalised units, so by the position in 'norm'
    scaledWin.units = units
    try:
        scaledWin.viewPos = viewPos
        assert np.allclose(
            scaledWin._viewPosNorm,
            layout.Position(viewPos, units, scaledWin).norm)
    finally:
        scaledWin.viewPos = None


def test_viewPos_drawn(win):
    # a white square in the middle of the window, on a black background
    units = win.units
    win.units = 'pix'
    win.color = 'black'
    win.flip()  # the back buffer is cleared to the new color by a flip
    square = visual.Rect(win, size=(10, 10), fillColor='white', lineWidth=0,
                         units='pix', autoLog=False)

    def drawnX():
        """Horizontal position of the center of the square as drawn, in
        'pix'."""
        win.clearBuffer()
        square.draw()
        lum = win._getPixels(buffer='back', makeLum=True)
        cols = np.nonzero((lum > 127).any(axis=0))[0]
        center = (cols.min() + cols.max() + 1) / 2. - win.size[0] / 2.
        return center / win.pixScaleFactor

    try:
        assert drawnX() == pytest.approx(0, abs=1)
        win.viewPos = (30, 0)
        win.setOrthographicView()  # the view matrix is updated by this
        assert abs(drawnX()) == pytest.approx(30, abs=1)
    finally:
        win.viewPos = None
        win._viewMatrixNeedsUpdate = True
        win.setOrthographicView()
        win.units = units
        win.color = (0, 0, 0)
        win.flip()


@pytest.mark.parametrize('viewPos', [
    (30, -15), [30, -15], np.array([30, -15]), (v for v in (30, -15))])
def test_viewPos_stored(win, viewPos):
    # `viewPos` is kept as an array, whatever it was given as (a generator
    # would otherwise be stored after being used up)
    units = win.units
    win.units = 'pix'
    try:
        win.viewPos = viewPos
        assert isinstance(win.viewPos, np.ndarray)
        assert np.allclose(win.viewPos, (30, -15))
    finally:
        win.viewPos = None
        win.units = units


@pytest.mark.parametrize('units, viewPos', [('pix', (30, -15)),
                                            ('norm', (.3, -.2))])
def test_viewPos_on_init(units, viewPos):
    # `viewPos` given when the window is made is converted like any other
    win = visual.Window((200, 150), units=units, viewPos=viewPos,
                        allowGUI=False, autoLog=False)
    try:
        assert np.allclose(
            win._viewPosNorm, layout.Position(viewPos, units, win).norm)
    finally:
        win.close()


def test_viewPos_units_change(scaledWin):
    # changing the window's units leaves the view where it is, and gives
    # `viewPos` in the new units
    scaledWin.units = 'pix'
    try:
        scaledWin.viewPos = (30, -15)
        viewPosNorm = scaledWin._viewPosNorm.copy()
        scaledWin.units = 'norm'
        assert np.allclose(scaledWin._viewPosNorm, viewPosNorm)
        assert np.allclose(scaledWin.viewPos, viewPosNorm)
        scaledWin.units = 'height'
        assert np.allclose(
            scaledWin.viewPos,
            layout.Position((30, -15), 'pix', scaledWin).height)
        scaledWin.units = 'pix'
        assert np.allclose(scaledWin.viewPos, (30, -15))
        assert np.allclose(scaledWin._viewPosNorm, viewPosNorm)
    finally:
        scaledWin.viewPos = None


def test_viewPos_units_change_unconvertible(scaledWin, monkeypatch):
    from psychopy import logging

    # `scaledWin` has no monitor dimensions, so nothing can be given in 'deg'
    warnings = []
    monkeypatch.setattr(logging, 'warning', warnings.append)
    scaledWin.units = 'pix'
    try:
        scaledWin.viewPos = (30, -15)
        viewPosNorm = scaledWin._viewPosNorm.copy()
        scaledWin.units = 'deg'
        # the view is left where it is, and the user told why `viewPos` is not
        # in the new units
        assert np.allclose(scaledWin._viewPosNorm, viewPosNorm)
        assert np.allclose(scaledWin.viewPos, (30, -15))
        assert any('viewPos' in msg for msg in warnings)
    finally:
        scaledWin.viewPos = None
        scaledWin.units = 'pix'


def test_viewPos_resize(scaledWin):
    # `viewPos` keeps its meaning when the size of the window changes, so
    # (10, -5) 'pix' is still 10 'pix' across in a window half as wide. (Small
    # enough to be in the window, which is only 33 'pix' wide when halved on a
    # display with a scale factor of 1, since `scaledWin` pretends it's 3.
    # The view isn't moved further than the edge of the window.)
    scaledWin.units = 'pix'
    viewport = scaledWin.viewport.copy()
    try:
        scaledWin.viewPos = (10, -5)
        x, y, w, h = viewport
        scaledWin.viewport = (x, y, w // 2, h)
        assert np.allclose(
            scaledWin._viewPosNorm,
            layout.Position((10, -5), 'pix', scaledWin).norm)
        assert np.allclose(scaledWin.viewPos, (10, -5))
    finally:
        scaledWin.viewport = viewport
        scaledWin.viewPos = None


@pytest.fixture
def screenWin(scaledWin):
    """`scaledWin` (not fullscreen) on a 30 cm wide, 1440 'pix' wide screen,
    viewed from 57 cm."""
    saved = (scaledWin.scrWidthCM, scaledWin.scrDistCM, scaledWin.scrWidthPIX)
    scaledWin.scrWidthCM, scaledWin.scrDistCM, scaledWin.scrWidthPIX = \
        30., 57., 1440
    yield scaledWin
    scaledWin.scrWidthCM, scaledWin.scrDistCM, scaledWin.scrWidthPIX = saved
    scaledWin.setDefaultView()


viewMethods = ['setPerspectiveView', 'setOffAxisView', 'setToeInView']


@pytest.mark.parametrize('method', viewMethods)
def test_frustum_width(screenWin, method):
    # The window covers as much of the screen as its width in 'pix' is of the
    # screen's, so that is how much of the 30 cm the frustum is across. The
    # projection's horizontal scale is then twice the distance over that.
    getattr(screenWin, method)(applyTransform=False)
    widthPix = screenWin.size[0] / 3.
    widthM = widthPix / 1440 * .30
    assert screenWin.projectionMatrix[0, 0] == pytest.approx(2 * .57 / widthM)


@pytest.mark.parametrize('method', viewMethods)
def test_frustum_width_unknown_resolution(screenWin, method):
    # without the screen's resolution the window is taken to fill the screen
    screenWin.scrWidthPIX = None
    getattr(screenWin, method)(applyTransform=False)
    assert screenWin.projectionMatrix[0, 0] == pytest.approx(2 * .57 / .30)


def test_iohub_windowInfoDict(scaledWin):
    from psychopy.iohub.client import windowInfoDict

    # the ioHub server needs the scale factor to know how big the window is in
    # 'pix' units, which is what the desktop is measured in
    info = windowInfoDict(scaledWin)
    assert info['pixScaleFactor'] == 3.0
    assert isinstance(info['pixScaleFactor'], float)


def _fontPath():
    """Path of a font which can be rendered on this machine."""
    from psychopy.tools.fontmanager import FontManager

    return FontManager().getFontsMatching('Arial', fallback=True)[0].path


def test_glFont_rasterScale():
    # glyphs are rendered at a higher resolution, but measured in the same
    # units, so text is laid out the same but drawn more sharply
    from psychopy.tools.fontmanager import GLFont

    path = _fontPath()
    plain = GLFont(path, 30)
    sharp = GLFont(path, 30, rasterScale=2.)
    # what text is laid out by is exactly the same
    for attr in ('size', 'ascender', 'descender', 'height'):
        assert getattr(sharp, attr) == getattr(plain, attr), attr

    # (glyphs are rendered for LCD subpixels, so are 3 texels wide to each
    # pixel, which is corrected for when they're drawn)
    drawnSize = lambda glyph: (glyph.size[0] / 3., glyph.size[1])
    for char in 'Ag.':
        plainGlyph, sharpGlyph = plain[char], sharp[char]
        # sizes can differ by a pixel, since glyphs are hinted to whole pixels
        # of the resolution they're rendered at, and half as much again across,
        # since LCD rendering pads glyphs by a pixel of that resolution each side
        assert np.allclose(
            drawnSize(sharpGlyph), drawnSize(plainGlyph), atol=1.5), char
        assert np.allclose(sharpGlyph.offset, plainGlyph.offset, atol=1), char
        assert sharpGlyph.advance == plainGlyph.advance, char
        # twice as many texels across the glyph in the texture
        u0, v0, u1, v1 = sharpGlyph.texcoords
        texels = ((u1 - u0) * sharp.atlas.width, (v1 - v0) * sharp.atlas.height)
        assert np.allclose(texels, np.asarray(sharpGlyph.size) * 2, atol=1), \
            char


def test_glFont_rasterScale_atlas():
    # the texture fits as many glyphs as it would without scaling, without
    # growing for fonts small enough to fit plenty anyway
    from psychopy.tools.fontmanager import GLFont

    path = _fontPath()
    assert GLFont(path, 30, rasterScale=2.).atlas.width == 2048
    assert GLFont(path, 200).atlas.width == 2048
    assert GLFont(path, 200, rasterScale=2.).atlas.width == 4096


@pytest.mark.parametrize('size, wholeSize, rasterScale', [
    (12.5, 12, 1.), (19.8, 19, 1.), (25.7, 25, 1.),
    # rendered at 39.6 texels, whole size below is 39 (19.5 * 2)
    (19.8, 19.5, 2.), (12.7, 12.5, 2.),
])
def test_glFont_fractional_size(size, wholeSize, rasterScale):
    # sizes in other units rarely come out to whole pixels, and glyphs are
    # rendered at the size given, not the whole number of pixels below it
    import freetype as ft
    import string
    from psychopy.tools.fontmanager import GLFont

    path = _fontPath()
    chars = string.ascii_letters
    font = GLFont(path, size, rasterScale=rasterScale)
    smaller = GLFont(path, wholeSize, rasterScale=rasterScale)

    def advance(font):
        return sum(font[c].advance[0] for c in chars)

    def texels(font):
        return sum((font[c].texcoords[2] - font[c].texcoords[0])
                   * font.atlas.width for c in chars)

    # glyphs are hinted to whole pixels, so are compared over many glyphs
    assert texels(font) > texels(smaller)
    if rasterScale == 1:
        # (advances are measured at `size` whatever the resolution)
        assert advance(font) > advance(smaller)
    # text is as wide as the font's design says
    face = ft.Face(str(path))
    design = 0
    for c in chars:
        face.load_char(c, ft.FT_LOAD_NO_SCALE)
        design += face.glyph.advance.x / face.units_per_EM
    assert advance(font) == pytest.approx(design * size, rel=0.015)


@pytest.mark.parametrize('size', [12.8, 30, 100])
def test_glFont_capheight(size):
    # capheight is how high the font's capitals reach, as designed, not the
    # em size less the descender
    import freetype as ft
    from psychopy.tools.fontmanager import GLFont

    path = _fontPath()
    font = GLFont(path, size)
    face = ft.Face(str(path))
    face.load_char('H', ft.FT_LOAD_NO_SCALE)
    design = face.glyph.outline.get_bbox().yMax / face.units_per_EM * size
    assert font.capheight == pytest.approx(design)
    # where the 'H' is drawn up to (hinted to whole pixels)
    assert font['H'].offset[1] == pytest.approx(font.capheight, abs=1.5)
    # measuring it doesn't change the glyphs fetched after
    assert font['o'].size == GLFont(path, size)['o'].size
    # setting it sets the size capitals are that tall at
    font.capheight = design * 2
    assert font.size == pytest.approx(size * 2)
    assert font.capheight == pytest.approx(design * 2)


def test_fontManager_rasterScale():
    # fonts rendered at different resolutions are kept separately
    from psychopy.tools.fontmanager import FontManager

    fm = FontManager()
    plain = fm.getFont('Arial', size=30)
    sharp = fm.getFont('Arial', size=30, rasterScale=2.)
    assert plain is not sharp
    assert sharp is fm.getFont('Arial', size=30, rasterScale=2.)
    assert (plain.rasterScale, sharp.rasterScale) == (1., 2.)


def test_textBox2_rasterScale(scaledWin):
    # text is rendered at the resolution of the framebuffer
    textBox = visual.TextBox2(scaledWin, 'Hello', letterHeight=20,
                              units='pix', autoLog=False)
    assert textBox.glFont.rasterScale == 3.


def test_cursorToRay(scaledWin):
    # As in the example in the docstring of `cursorToRay`, a position in 'pix'
    # is converted to framebuffer pixels, so a ray through the right edge of
    # the window runs along the right edge of the view (where x / -z is 1 over
    # the horizontal scale of the projection), as does one from `coordToRay`.
    from psychopy.tools import viewtools

    scaledWin.units = 'pix'
    scaledWin.setPerspectiveView(applyTransform=False)
    try:
        rightEdge = np.array([scaledWin.size[0] / 3. / 2., 0.])
        ray = viewtools.cursorToRay(
            *(rightEdge * scaledWin.pixScaleFactor), scaledWin.size,
            scaledWin.viewport, scaledWin.projectionMatrix)
        assert ray[0] / -ray[2] == pytest.approx(
            1. / scaledWin.projectionMatrix[0, 0])
        assert np.allclose(ray, scaledWin.coordToRay(rightEdge))
    finally:
        scaledWin.setDefaultView()


def _atlasBitmap(font, glyph):
    """The texels of a glyph in its font's texture."""
    u0, v0, u1, v1 = glyph.texcoords
    width, height = font.atlas.width, font.atlas.height
    return font.atlas.data[round(v0 * height):round(v1 * height),
                           round(u0 * width):round(u1 * width)]


@pytest.mark.parametrize('rasterScale', [1., 2.])
def test_glFont_glyphByIndex(rasterScale):
    # glyphs got by their index in the font (as text shaping gives them) are
    # the same glyphs as those got by character, rendered the same way (so
    # shaped text looks as other text does), but are kept apart from them
    from psychopy.tools.fontmanager import GLFont

    font = GLFont(_fontPath(), 30, rasterScale=rasterScale)
    for char in 'Ag.-\u00b7':
        index = font.hbFont.get_nominal_glyph(ord(char))
        glyph = font.glyphByIndex(index)
        # fetched once, then kept
        assert font.glyphByIndex(index) is glyph
        assert index not in font.glyphs
        assert glyph.charcode == index
        # in the texture
        u0, v0, u1, v1 = glyph.texcoords
        assert 0 <= u0 < u1 <= 1 and 0 <= v0 < v1 <= 1, char
        # rendered as the glyph got by character is
        byChar = font[char]
        assert glyph.size == byChar.size, char
        assert glyph.offset == byChar.offset, char
        assert glyph.advance == byChar.advance, char
        assert np.array_equal(
            _atlasBitmap(font, glyph), _atlasBitmap(font, byChar)), char
        # and got by character for shaped text by its index
        assert font.glyphForChar(char) is glyph


def test_glFont_glyphByIndex_light_hinting():
    # glyphs got by index are hinted lightly: fitted to the pixel grid
    # vertically, so a flat top or bottom (here, of an 'H') is sharp, but
    # not horizontally, so they're as wide as designed and where shaping
    # puts them (e.g. a mark over a letter) is right
    import freetype as ft
    from psychopy.tools.fontmanager import GLFont

    path = _fontPath()
    size = 30
    font = GLFont(path, size)
    face = ft.Face(str(path))
    face.set_char_size(int(size * 64))
    face.load_char('H', ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_HINTING |
                   ft.FT_LOAD_TARGET_LCD)
    unhinted = np.array(face.glyph.bitmap.buffer, dtype=float).reshape(
        face.glyph.bitmap.rows, face.glyph.bitmap.pitch)
    unhintedWidth = face.glyph.bitmap.width
    glyph = font.glyphForChar('H')
    bitmap = _atlasBitmap(font, glyph).astype(float)
    # as wide as unhinted, in the same place
    assert glyph.size[0] == unhintedWidth
    assert glyph.offset[0] == face.glyph.bitmap_left
    # its stems are solid in its top row (an unhinted 'H' at this size has
    # its top edge part way through a pixel, so its top row is partly
    # covered)
    assert unhinted[0].max() < 255
    assert bitmap[0].max() == 255


def test_glFont_hbFont():
    # shaping with the font's HarfBuzz font gives positions in 1/64ths of a
    # pixel at the font's size (as FreeType's are), whatever it's set to
    import freetype as ft
    import uharfbuzz as hb
    from psychopy.tools.fontmanager import GLFont

    path = _fontPath()
    face = ft.Face(str(path))
    text = 'Hello'
    design = 0
    for char in text:
        face.load_char(char, ft.FT_LOAD_NO_SCALE)
        design += face.glyph.advance.x / face.units_per_EM

    font = GLFont(path, 30)
    for size in (30, 12.8):
        font.size = size
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        # (no kerning, to compare with the advances of each glyph)
        hb.shape(font.hbFont, buf, {'kern': False})
        advance = sum(pos.x_advance for pos in buf.glyph_positions) / 64
        assert advance == pytest.approx(design * size, abs=len(text) / 64)
    # (the same HarfBuzz font, rescaled)
    assert font.hbFont is font.hbFont


def test_glFont_glyphByIndex_ligature():
    # shaping Arabic gives glyphs which have no character of their own (here
    # the lam-alef ligature), which are got by index
    import uharfbuzz as hb
    from psychopy.tools.fontmanager import GLFont

    font = GLFont(_fontPath(), 30)
    if not font.hbFont.get_nominal_glyph(ord('\u0644')):
        pytest.skip("font has no Arabic glyphs")
    buf = hb.Buffer()
    buf.add_str('\u0644\u0627')  # lam, alef
    buf.guess_segment_properties()
    hb.shape(font.hbFont, buf)
    assert len(buf.glyph_infos) == 1
    index = buf.glyph_infos[0].codepoint
    assert index not in (font.hbFont.get_nominal_glyph(ord('\u0644')),
                         font.hbFont.get_nominal_glyph(ord('\u0627')))
    glyph = font.glyphByIndex(index)
    assert glyph.size[0] > 0 and glyph.size[1] > 0
