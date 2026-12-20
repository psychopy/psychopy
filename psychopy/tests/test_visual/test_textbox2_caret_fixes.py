"""Headless unit tests for TextBox2 Caret modern-GL drawing and row clamping."""

import gc
from types import SimpleNamespace

import numpy as np

from psychopy.visual.textbox2 import textbox2 as textbox2_mod
from psychopy.visual.textbox2.textbox2 import Caret


class _FakeTextBox:
    """Minimal weak-referenceable TextBox2 stand-in for headless Caret tests."""

    def __init__(self, win=None, text='', line_lens=None, line_ns=None):
        self.win = win
        self._text = text
        self.units = 'pix'
        self.hasFocus = True
        self._lineLenChars = list(line_lens) if line_lens is not None else []
        self._lineNs = list(line_ns) if line_ns is not None else []
        self._lineBottomsRel = [
            -20.0 * i for i in range(max(1, len(self._lineLenChars)))
        ]
        self.vertices = np.zeros((max(0, len(text)), 2), dtype=float)
        self._caretLayoutX = np.zeros((2, len(text) + 1), dtype=float)
        self.contentBox = SimpleNamespace(_size=SimpleNamespace(pix=(100.0, 40.0)))
        self.alignment = ('left', 'top')
        self.glFont = SimpleNamespace(size=16.0, ascender=12.0, descender=-4.0)

    def _ensureLayout(self):
        pass

    def _fromTextFrame(self, pts):
        return np.asarray(pts, dtype=float)


def _make_recording_gltools():
    """Return a fake gltools module recording modern-GL Caret draw calls."""
    calls = []
    fake_gt = SimpleNamespace(
        useProgram=lambda prog: calls.append(('useProgram', prog)),
        setLineWidth=lambda width: calls.append(('setLineWidth', width)),
        setUniformValue=lambda prog, name, val: calls.append(
            ('setUniformValue', prog, name, val)
        ),
        setUniformMatrix=lambda prog, name, mat, transpose=False: calls.append(
            ('setUniformMatrix', prog, name, mat, transpose)
        ),
        drawClientArrays=lambda arrays, mode: calls.append(
            ('drawClientArrays', list(arrays.keys()), mode)
        ),
    )
    return fake_gt, calls


def test_caret_draw_modern_gl_uses_textbox_win(monkeypatch):
    """Caret.draw in modern OpenGL reads shader and matrices from textbox.win."""
    proj = np.eye(4, dtype=float)
    mv = np.eye(4, dtype=float) * 2.0
    win = SimpleNamespace(
        _progSignedFrag='signed_frag_prog',
        projectionMatrix=proj,
        _getPixViewMatrix=lambda: mv,
    )
    tb = _FakeTextBox(win=win, text='hi', line_lens=[2], line_ns=[0, 0])
    caret = Caret(tb, color='white', width=2)

    fake_gt, calls = _make_recording_gltools()
    monkeypatch.setattr(textbox2_mod, 'USE_LEGACY_GL', False)
    monkeypatch.setattr(textbox2_mod, 'gt', fake_gt)

    caret.draw(override=True)

    assert ('useProgram', 'signed_frag_prog') in calls
    assert ('setLineWidth', 2) in calls
    assert ('setUniformMatrix', 'signed_frag_prog', b'uProjectionMatrix', proj, True) in calls
    assert ('setUniformMatrix', 'signed_frag_prog', b'uModelViewMatrix', mv, True) in calls
    assert ('drawClientArrays', ['gl_Vertex'], 'lines') in calls
    assert calls[-1] == ('useProgram', None)


def test_caret_draw_modern_gl_returns_early_when_win_or_textbox_missing(monkeypatch):
    """Caret.draw returns cleanly without GL calls when textbox or win is None."""
    fake_gt, calls = _make_recording_gltools()
    monkeypatch.setattr(textbox2_mod, 'USE_LEGACY_GL', False)
    monkeypatch.setattr(textbox2_mod, 'gt', fake_gt)

    tb_no_win = _FakeTextBox(win=None, text='a', line_lens=[1], line_ns=[0])
    caret = Caret(tb_no_win, color='white', width=2)
    caret.draw(override=True)
    assert calls == []

    # Also guard when the weakref to the owning textbox has expired
    tb_temp = _FakeTextBox(win=SimpleNamespace(), text='a', line_lens=[1], line_ns=[0])
    caret_orphan = Caret(tb_temp, color='white', width=2)
    del tb_temp
    gc.collect()
    assert caret_orphan.textbox is None
    caret_orphan.draw(override=True)
    assert calls == []


def test_caret_row_setter_clamps_past_last_row_without_double_counting():
    """Setting Caret.row >= nRows places index at len(text), not past the end."""
    # Multi-line text: "abc\ndefgh" -> line lengths [4, 5], total length 9
    tb = _FakeTextBox(
        text='abc\ndefgh',
        line_lens=[4, 5],
        line_ns=[0, 0, 0, 0, 1, 1, 1, 1, 1],
    )
    caret = Caret(tb, color='white', width=2)
    caret.index = 6  # row 1, char 2

    caret.row = 2
    assert caret.index == 9

    caret.row = 99
    assert caret.index == 9

    # Single-line text: "hello" -> line lengths [5], total length 5
    tb_single = _FakeTextBox(
        text='hello',
        line_lens=[5],
        line_ns=[0, 0, 0, 0, 0],
    )
    caret_single = Caret(tb_single, color='white', width=2)
    caret_single.index = 2
    caret_single.row = 1
    assert caret_single.index == 5


def test_caret_row_setter_handles_empty_lines_and_valid_row_moves():
    """Caret.row handles empty _lineLenChars and preserves normal row movement."""
    tb_empty = _FakeTextBox(text='', line_lens=[], line_ns=[])
    caret_empty = Caret(tb_empty, color='white', width=2)
    caret_empty.row = 0
    assert caret_empty.index == 0
    caret_empty.row = 2
    assert caret_empty.index == 0
    caret_empty.row = -1
    assert caret_empty.index == 0

    # Normal movement across rows and clamping below row 0
    tb = _FakeTextBox(
        text='abc\ndefgh',
        line_lens=[4, 5],
        line_ns=[0, 0, 0, 0, 1, 1, 1, 1, 1],
    )
    caret = Caret(tb, color='white', width=2)
    caret.index = 8  # row 1, char 4
    caret.row = 0
    assert caret.index == 3  # clamped before newline on row 0

    caret.index = 2  # row 0, char 2
    caret.row = 1
    assert caret.index == 6  # row 1, char 2

    caret.row = -1
    assert caret.index == 0
