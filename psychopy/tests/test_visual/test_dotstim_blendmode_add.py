"""Tests for DotStim shader selection under blendMode='add' (issue #830)."""

import ctypes
from types import SimpleNamespace

import numpy as np
import pytest

from psychopy import visual
from psychopy.visual import dot as dot_mod
from psychopy.visual.dot import DotStim


class _DummyWin:
    """Minimal headless window stub for DotStim shader unit tests."""

    def __init__(
        self,
        size=(256, 256),
        units='pix',
        use_legacy_gl=True,
        have_shaders=True,
        blend_mode='add',
        prog_signed_frag=202,
    ):
        self.size = np.array(size)
        self.units = units
        self.colorSpace = 'rgb'
        self.color = [0, 0, 0]
        self.autoLog = False
        self.pixScaleFactor = 1.0
        self.useRetina = False
        self.monitor = None
        self.viewScale = None
        self.viewPos = None
        self.viewOri = 0.0
        self._isMainCurrent = True
        self.winType = 'pyglet'
        self.USE_LEGACY_GL = use_legacy_gl
        self._haveShaders = have_shaders
        self.blendMode = blend_mode
        self._shaders = {
            'signedColor': 101,
            'signedColor_adding': 202,
        }
        if have_shaders:
            self._progSignedFrag = prog_signed_frag
        self._projectionMatrix = np.eye(4, dtype=np.float32)

    def setScale(self, units):
        pass

    def setOrthographicView(self):
        pass

    def _getPixViewMatrix(self):
        return np.eye(4, dtype=np.float32)


class _DummyElement:
    """Minimal element stub to exercise the DotStim element draw branch."""

    def __init__(self):
        self.depth = 0
        self.draw_count = 0

    def setPos(self, pos):
        pass

    def draw(self):
        self.draw_count += 1

    def setDepth(self, depth):
        self.depth = depth


def _make_recording_gl(fail_on_draw=False):
    """Build a fake GL module that records shader and draw calls."""
    calls = []

    def _draw_arrays(mode, first, count):
        calls.append(('glDrawArrays', mode, first, count))
        if fail_on_draw:
            raise RuntimeError('simulated GL draw failure')

    fake_gl = SimpleNamespace(
        GL_TEXTURE0=0x84C0,
        GL_TEXTURE1=0x84C1,
        GL_TEXTURE_2D=0x0DE1,
        GL_DOUBLE=0x140A,
        GL_VERTEX_ARRAY=0x8074,
        GL_POINTS=0x0000,
        glPushMatrix=lambda: calls.append(('glPushMatrix',)),
        glPopMatrix=lambda: calls.append(('glPopMatrix',)),
        glPointSize=lambda size: calls.append(('glPointSize', size)),
        glActiveTexture=lambda unit: calls.append(('glActiveTexture', unit)),
        glEnable=lambda cap: calls.append(('glEnable', cap)),
        glBindTexture=lambda target, tex: calls.append(('glBindTexture', target, tex)),
        glVertexPointer=lambda size, typ, stride, ptr: calls.append(('glVertexPointer', size)),
        glColor4f=lambda r, g, b, a: calls.append(('glColor4f', (r, g, b, a))),
        glEnableClientState=lambda arr: calls.append(('glEnableClientState', arr)),
        glDrawArrays=_draw_arrays,
        glDisableClientState=lambda arr: calls.append(('glDisableClientState', arr)),
        glUseProgram=lambda prog: calls.append(('glUseProgram', prog)),
    )
    return fake_gl, calls


def _make_recording_gt():
    """Build a fake gltools module that records modern-GL shader and draw calls."""
    calls = []
    fake_gt = SimpleNamespace(
        useProgram=lambda prog: calls.append(('useProgram', prog)),
        setUniformValue=lambda prog, name, val, **kw: calls.append(
            ('setUniformValue', prog, name, val)
        ),
        setUniformMatrix=lambda prog, name, mat, transpose=False: calls.append(
            ('setUniformMatrix', prog, name, transpose)
        ),
        drawClientArrays=lambda arrays, mode: calls.append(
            ('drawClientArrays', list(arrays.keys()), mode)
        ),
    )
    return fake_gt, calls


def _make_dots(win, element=None):
    stim = DotStim(
        win,
        units='pix',
        nDots=3,
        coherence=1.0,
        fieldPos=(0.0, 0.0),
        fieldSize=(100.0, 100.0),
        dotSize=10.0,
        dotLife=-1,
        speed=0.0,
        color=[0.09, -1.0, -1.0],
        colorSpace='rgb',
        element=element,
        autoLog=False,
    )
    return stim


def test_draw_legacy_gl_binds_and_unbinds_prog_signed_frag(monkeypatch):
    """Legacy GL point drawing must bind win._progSignedFrag and reset to 0."""
    win = _DummyWin(use_legacy_gl=True, have_shaders=True, blend_mode='add', prog_signed_frag=202)
    stim = _make_dots(win)
    fake_gl, calls = _make_recording_gl()
    monkeypatch.setattr(dot_mod, 'GL', fake_gl)
    monkeypatch.setattr(stim, '_selectWindow', lambda w: None)

    stim.draw()

    use_calls = [(idx, call) for idx, call in enumerate(calls) if call[0] == 'glUseProgram']
    draw_idx = next(idx for idx, call in enumerate(calls) if call[0] == 'glDrawArrays')

    assert len(use_calls) == 2
    assert use_calls[0][1] == ('glUseProgram', 202)
    assert use_calls[1][1] == ('glUseProgram', 0)
    assert use_calls[0][0] < draw_idx < use_calls[1][0]

    # Switching to another window binds that window's _progSignedFrag.
    calls.clear()
    other_win = _DummyWin(
        use_legacy_gl=True, have_shaders=True, blend_mode='avg', prog_signed_frag=303
    )
    stim.draw(win=other_win)

    other_use_calls = [call for call in calls if call[0] == 'glUseProgram']
    assert other_use_calls == [('glUseProgram', 303), ('glUseProgram', 0)]


def test_draw_legacy_gl_skips_gl_use_program_without_shaders(monkeypatch):
    """Legacy GL path must not invoke glUseProgram when win._haveShaders is False."""
    win = _DummyWin(use_legacy_gl=True, have_shaders=False)
    stim = _make_dots(win)
    fake_gl, calls = _make_recording_gl()
    monkeypatch.setattr(dot_mod, 'GL', fake_gl)
    monkeypatch.setattr(stim, '_selectWindow', lambda w: None)

    stim.draw()

    assert [call for call in calls if call[0] == 'glUseProgram'] == []
    assert any(call[0] == 'glDrawArrays' for call in calls)


def test_draw_legacy_gl_unbinds_shader_on_draw_error(monkeypatch):
    """Legacy GL path must reset glUseProgram(0) even if drawing raises."""
    win = _DummyWin(use_legacy_gl=True, have_shaders=True, blend_mode='add', prog_signed_frag=202)
    stim = _make_dots(win)
    fake_gl, calls = _make_recording_gl(fail_on_draw=True)
    monkeypatch.setattr(dot_mod, 'GL', fake_gl)
    monkeypatch.setattr(stim, '_selectWindow', lambda w: None)

    with pytest.raises(RuntimeError, match='simulated GL draw failure'):
        stim.draw()

    use_calls = [call for call in calls if call[0] == 'glUseProgram']
    assert use_calls == [('glUseProgram', 202), ('glUseProgram', 0)]


def test_draw_legacy_gl_with_element_does_not_bind_signed_frag(monkeypatch):
    """Custom element stimuli manage their own shaders and should not bind _progSignedFrag."""
    win = _DummyWin(use_legacy_gl=True, have_shaders=True, blend_mode='add', prog_signed_frag=202)
    elem = _DummyElement()
    stim = _make_dots(win, element=elem)
    fake_gl, calls = _make_recording_gl()
    monkeypatch.setattr(dot_mod, 'GL', fake_gl)
    monkeypatch.setattr(stim, '_selectWindow', lambda w: None)

    stim.draw()

    assert elem.draw_count == 3
    assert [call for call in calls if call[0] == 'glUseProgram'] == []


def test_draw_modern_gl_uses_prog_signed_frag_for_blendmode_add(monkeypatch):
    """Modern GL draw must bind win._progSignedFrag rather than hardcoded signedColor."""
    win = _DummyWin(use_legacy_gl=False, have_shaders=True, blend_mode='add', prog_signed_frag=202)
    stim = _make_dots(win)
    fake_gl, _ = _make_recording_gl()
    fake_gt, gt_calls = _make_recording_gt()
    monkeypatch.setattr(dot_mod, 'GL', fake_gl)
    monkeypatch.setattr(dot_mod, 'gt', fake_gt)
    monkeypatch.setattr(stim, '_selectWindow', lambda w: None)

    stim.draw()

    use_calls = [(idx, call) for idx, call in enumerate(gt_calls) if call[0] == 'useProgram']
    draw_idx = next(idx for idx, call in enumerate(gt_calls) if call[0] == 'drawClientArrays')

    assert len(use_calls) == 2
    assert use_calls[0][1] == ('useProgram', 202)
    assert use_calls[1][1] == ('useProgram', None)
    assert use_calls[0][0] < draw_idx < use_calls[1][0]

    # Uniforms must also target win._progSignedFrag (202), not signedColor (101).
    uniform_progs = {
        call[1] for call in gt_calls if call[0] in ('setUniformValue', 'setUniformMatrix')
    }
    assert uniform_progs == {202}


def _read_fbo_blitted_to_back(win):
    """Blit the current FBO through fragFBOtoFrame onto the back buffer and read RGB."""
    import psychopy.tools.opengl as GL

    w, h = (int(dim) for dim in win.frameBufferSize)
    pixels = np.empty((h, w, 4), dtype=np.uint8)
    win._resolveFrameBuffer()
    GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, 0)
    GL.glDisable(GL.GL_BLEND)
    depth_was_enabled = bool(GL.glIsEnabled(GL.GL_DEPTH_TEST))
    GL.glDisable(GL.GL_DEPTH_TEST)
    prev_matrix_mode = None
    matrices_pushed = False
    try:
        if win.USE_LEGACY_GL:
            mode_val = GL.GLint()
            GL.glGetIntegerv(GL.GL_MATRIX_MODE, ctypes.byref(mode_val))
            prev_matrix_mode = mode_val.value
            GL.glMatrixMode(GL.GL_PROJECTION)
            GL.glPushMatrix()
            GL.glLoadIdentity()
            GL.glOrtho(-1, 1, -1, 1, -1, 1)
            GL.glMatrixMode(GL.GL_MODELVIEW)
            GL.glPushMatrix()
            GL.glLoadIdentity()
            matrices_pushed = True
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
            pixels.ctypes.data_as(ctypes.POINTER(GL.GLubyte)),
        )
    finally:
        if matrices_pushed:
            GL.glMatrixMode(GL.GL_MODELVIEW)
            GL.glPopMatrix()
            GL.glMatrixMode(GL.GL_PROJECTION)
            GL.glPopMatrix()
            GL.glMatrixMode(prev_matrix_mode)
        if depth_was_enabled:
            GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glEnable(GL.GL_BLEND)
        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, win.frameBuffer)
        GL.glReadBuffer(GL.GL_COLOR_ATTACHMENT0)

    return pixels[..., :3]


def _read_fbo_float(win):
    """Read raw float32 RGB pixels from the resolved framebuffer texture."""
    import psychopy.tools.opengl as GL

    w, h = (int(dim) for dim in win.frameBufferSize)
    pixels = np.empty((h, w, 4), dtype=np.float32)
    win._resolveFrameBuffer()
    read_fbo = win._frameBufferResolve if win._frameBufferResolve is not None else win.frameBuffer
    GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, read_fbo)
    GL.glReadBuffer(GL.GL_COLOR_ATTACHMENT0)
    try:
        GL.glReadPixels(
            0, 0, w, h, GL.GL_RGBA, GL.GL_FLOAT,
            pixels.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
        )
    finally:
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, win.frameBuffer)
        GL.glReadBuffer(GL.GL_COLOR_ATTACHMENT0)
    return pixels[..., :3]


def test_dotstim_blendmode_add_fbo_renders_in_gamut_color():
    """DotStim with blendMode='add' and FBO renders signed color without clipping or noise."""
    try:
        win = visual.Window(
            size=(128, 128),
            color=(0, 0, 0),
            colorSpace='rgb',
            blendMode='add',
            useFBO=True,
            allowGUI=False,
            autoLog=False,
            checkTiming=False,
        )
    except Exception as exc:
        pytest.skip(f"OpenGL window unavailable: {exc}")

    try:
        if not win.useFBO:
            pytest.skip("framebuffer objects are not supported here")

        import psychopy.tools.opengl as GL

        # Mesa's llvmpipe draw_pipe_aapoint stage multiplies GL_POINT_SMOOTH
        # fragment alpha by unclamped (R^2 - r^2) / (2R - 1) > 1 on GL_RGBA32F
        # FBOs, scaling additive blend deltas by ~dotSize/4. Disable point
        # smoothing on software renderers so this test checks DotStim's shader
        # rather than the driver's aapoint bug.
        renderer = GL.gl_info.get_renderer()
        disable_point_smooth = (
            win.USE_LEGACY_GL
            and any(name in renderer.lower() for name in ('software', 'llvmpipe'))
        )
        point_smooth_was_enabled = False
        if disable_point_smooth:
            point_smooth_was_enabled = bool(GL.glIsEnabled(GL.GL_POINT_SMOOTH))
            GL.glDisable(GL.GL_POINT_SMOOTH)

        try:
            w, h = (int(dim) for dim in win.frameBufferSize)
            cy, cx = h // 2, w // 2

            # Use an interior positive-red color (R=+0.09 -> 0.545 in [0, 1], G=B=-0.8 -> 0.10)
            # so unsigned addition overflows R=1.045>1.0 while signed addition stays strictly
            # inside (0, 1) away from zero-boundary rounding differences across GL drivers.
            interior_color = [0.09, -0.8, -0.8]
            expected_float = np.array([0.545, 0.1, 0.1], dtype=np.float32)
            expected_rgb = np.array([round(c * 255) for c in expected_float], dtype=np.int16)

            dots = visual.DotStim(
                win,
                units='pix',
                nDots=1,
                fieldPos=(0.0, 0.0),
                fieldSize=(100.0, 100.0),
                dotSize=24.0,
                dotLife=-1,
                speed=0.0,
                color=interior_color,
                colorSpace='rgb',
                autoLog=False,
            )
            dots._verticesBase[:] = [[0.0, 0.0]]
            dots.draw()

            fbo_float = _read_fbo_float(win)
            fbo_patch = fbo_float[cy - 4:cy + 4, cx - 4:cx + 4]
            assert np.allclose(fbo_patch, expected_float, atol=0.01), (
                f"Expected FBO float color near {expected_float.tolist()}, "
                f"got mean={fbo_patch.mean(axis=(0, 1)).tolist()} "
                f"(bg={fbo_float[0, 0].tolist()})"
            )

            for mode in ('noise', 'clip'):
                win.outOfGamut = mode
                rgb = _read_fbo_blitted_to_back(win)
                patch = rgb[cy - 4:cy + 4, cx - 4:cx + 4]

                # Background remains mid-grey (0.5 -> 127 or 128).
                assert np.all(np.abs(rgb[0, 0].astype(np.int16) - 128) <= 2)
                # Dot renders uniformly at expected signed-added red without noise or clipping.
                assert patch[..., 0].std() < 1.0, (
                    f"Expected uniform red dot under outOfGamut={mode!r}, got std="
                    f"{patch[..., 0].std():.2f} (patch sample={patch[0, :4]}, "
                    f"fbo_mean={fbo_patch.mean(axis=(0, 1)).tolist()})"
                )
                assert np.all(np.abs(patch.astype(np.int16) - expected_rgb) <= 2), (
                    f"Expected dot color near {expected_rgb.tolist()} under outOfGamut={mode!r}, "
                    f"got mean={patch.mean(axis=(0, 1)).tolist()} "
                    f"(fbo_mean={fbo_patch.mean(axis=(0, 1)).tolist()})"
                )

            # Also check issue #830's exact boundary color [0.09, -1.0, -1.0] in FBO floats
            # and under outOfGamut='clip' (pre-fix unsigned addition clipped R to 255 and
            # G/B to 128).
            win.clearBuffer()
            dots.color = [0.09, -1.0, -1.0]
            dots.draw()
            boundary_float = _read_fbo_float(win)[cy - 4:cy + 4, cx - 4:cx + 4]
            expected_boundary_float = np.array([0.545, 0.0, 0.0], dtype=np.float32)
            assert np.allclose(boundary_float, expected_boundary_float, atol=0.01), (
                f"Expected issue #830 FBO float near {expected_boundary_float.tolist()}, "
                f"got mean={boundary_float.mean(axis=(0, 1)).tolist()}"
            )
            win.outOfGamut = 'clip'
            boundary_patch = _read_fbo_blitted_to_back(win)[cy - 4:cy + 4, cx - 4:cx + 4]
            expected_boundary_rgb = np.array([round(0.545 * 255), 0, 0], dtype=np.int16)
            assert np.all(np.abs(boundary_patch.astype(np.int16) - expected_boundary_rgb) <= 2), (
                f"Expected issue #830 clipped RGB near {expected_boundary_rgb.tolist()}, "
                f"got mean={boundary_patch.mean(axis=(0, 1)).tolist()}"
            )

            # Verify default blendMode='avg' still renders the same in-gamut color.
            win.blendMode = 'avg'
            win.clearBuffer()
            dots.color = interior_color
            dots.draw()
            rgb_avg = _read_fbo_blitted_to_back(win)
            patch_avg = rgb_avg[cy - 4:cy + 4, cx - 4:cx + 4]
            assert np.all(np.abs(patch_avg.astype(np.int16) - expected_rgb) <= 2), (
                f"Expected dot color near {expected_rgb.tolist()} under blendMode='avg', "
                f"got mean={patch_avg.mean(axis=(0, 1)).tolist()}"
            )
        finally:
            if point_smooth_was_enabled:
                GL.glEnable(GL.GL_POINT_SMOOTH)
    finally:
        win.close()
