"""Tests for OpenGL state set by `psychopy.tools.gltools` and the window.
"""
import ctypes

import pytest

from psychopy import visual
import psychopy.tools.gltools as gt
import psychopy.tools.opengl as GL


@pytest.fixture(scope='module')
def win():
    win = visual.Window((128, 128), allowGUI=False, autoLog=False)
    yield win
    win.close()


def _getInteger(name):
    value = GL.GLint()
    GL.glGetIntegerv(name, ctypes.byref(value))
    return value.value


def _boundVAO():
    # same value as `GL_VERTEX_ARRAY_BINDING_APPLE`
    return _getInteger(GL.GL_VERTEX_ARRAY_BINDING)


@pytest.fixture
def vao(win):
    vertices = gt.createVBO([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
    vao = gt.createVAO({GL.GL_VERTEX_ARRAY: vertices}, legacy=True)
    yield vao
    gt.deleteVAO(vao)
    gt.deleteVBO(vertices)


def test_useProgram(win):
    prog = win._shaders['stim3d_phong'][(0, False)]
    gt.useProgram(prog)
    assert _getInteger(GL.GL_CURRENT_PROGRAM) == prog
    gt.useProgram(None)
    assert _getInteger(GL.GL_CURRENT_PROGRAM) == 0


def test_drawVAO_unbind(win, vao):
    gt.drawVAO(vao, GL.GL_TRIANGLES)
    assert _boundVAO() == 0

    # left bound for drawing another VAO
    gt.drawVAO(vao, GL.GL_TRIANGLES, unbind=False)
    assert _boundVAO() == vao.name
    gt.drawVAO(vao, GL.GL_TRIANGLES)
    assert _boundVAO() == 0


@pytest.mark.parametrize('name, value', [
    ('never', GL.GL_NEVER), ('less', GL.GL_LESS), ('equal', GL.GL_EQUAL),
    ('lequal', GL.GL_LEQUAL), ('greater', GL.GL_GREATER),
    ('notequal', GL.GL_NOTEQUAL), ('gequal', GL.GL_GEQUAL),
    ('always', GL.GL_ALWAYS),
])
def test_depthFunc(win, name, value):
    old = win.depthFunc
    try:
        win.depthFunc = name
        assert win.depthFunc == name
        assert _getInteger(GL.GL_DEPTH_FUNC) == value
    finally:
        win.depthFunc = old


def test_depthFunc_invalid(win):
    with pytest.raises(KeyError):
        win.depthFunc = 'sometimes'


@pytest.fixture
def samplerProgram(win):
    """A program with one uniform, `texture` (a sampler), in use."""
    from psychopy.visual import shaders
    prog = shaders.Shader(shaders.vertSimple, shaders.fragTextBox2alpha).handle
    gt.useProgram(prog)
    yield prog
    gt.useProgram(None)
    GL.glDeleteProgram(prog)


def _getUniformInt(prog, name):
    value = GL.GLint()
    GL.glGetUniformiv(
        prog, GL.glGetUniformLocation(prog, name), ctypes.byref(value))
    return value.value


def test_setUniform_by_name_or_location(samplerProgram):
    prog = samplerProgram
    loc = GL.glGetUniformLocation(prog, b'texture')
    for name in (b'texture', 'texture', loc):
        for unit in (1, 2):
            gt.setUniformValue(prog, name, unit, unifType='int')
            assert _getUniformInt(prog, b'texture') == unit
            gt.setUniformSampler2D(prog, name, unit + 2)
            assert _getUniformInt(prog, b'texture') == unit + 2


def test_setUniform_by_location_asks_nothing(samplerProgram, monkeypatch):
    """Given a uniform's location, the setters shouldn't ask the driver
    anything, as a question waits for every command given before it."""
    prog = samplerProgram
    loc = GL.glGetUniformLocation(prog, b'texture')

    def asked(*args):
        raise AssertionError("the driver was asked something")
    monkeypatch.setattr(GL, 'glIsProgram', asked)
    monkeypatch.setattr(GL, 'glGetUniformLocation', asked)

    gt.setUniformValue(prog, loc, 3, unifType='int')
    gt.setUniformSampler2D(prog, loc, 4)
    monkeypatch.undo()
    assert _getUniformInt(prog, b'texture') == 4


def test_setUniform_not_found(samplerProgram):
    prog = samplerProgram
    for setter, value in ((gt.setUniformValue, 1.0),
                          (gt.setUniformSampler2D, 0),
                          (gt.setUniformMatrix, [[1., 0.], [0., 1.]])):
        # a uniform the program hasn't got
        with pytest.raises(ValueError, match="not found"):
            setter(prog, b'uMissing', value)
        setter(prog, b'uMissing', value, ignoreNotDefined=True)
        # something which isn't a program
        with pytest.raises(ValueError, match="not a program object"):
            setter(prog + 1000, b'texture', value)
        while GL.glGetError() != GL.GL_NO_ERROR:
            pass  # (the failed look-up leaves an error)


def test_window_uniform_locations_cached(win, samplerProgram, monkeypatch):
    prog = samplerProgram
    lookups = []
    glGetUniformLocation = GL.glGetUniformLocation
    def countLookups(*args):
        lookups.append(args)
        return glGetUniformLocation(*args)
    monkeypatch.setattr(GL, 'glGetUniformLocation', countLookups)

    try:
        for _ in range(3):
            assert win._getUniformLocation(prog, b'texture') == \
                glGetUniformLocation(prog, b'texture')
            assert win._getUniformLocation(prog, b'uMissing') == -1
        assert len(lookups) == 2  # once for each uniform
    finally:
        # (the program is deleted after this test, and its handle reused)
        win._uniformLocations.pop((prog, b'texture'), None)
        win._uniformLocations.pop((prog, b'uMissing'), None)
