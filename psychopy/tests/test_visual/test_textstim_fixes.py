"""Headless regression tests for TextStim fontFiles and auto-height handling."""

import types
import numpy as np
import pytest

from psychopy import layout
from psychopy.tools.attributetools import attributeSetter
from psychopy.visual.text import TextStim
from psychopy.visual.textbox2 import textbox2 as textbox2_mod


class _FakeGLFont:
    """Minimal stand-in for GLFont with only the attributes TextBox2 inspects."""

    def __init__(self, name, size, source="system"):
        self.name = name
        self.size = size
        self.source = source
        self.atlas = types.SimpleNamespace(format="alpha")


class _FakeFontManager:
    """In-memory font manager that tracks registration order and font lookups."""

    def __init__(self, file_to_family):
        self.file_to_family = dict(file_to_family)
        self.added_files = []
        self.lookup_history = []
        self.registered = {"Noto Sans": "bundled", "Arial": "system"}

    def addFontFiles(self, fontPaths, monospaceOnly=False):
        for fp in fontPaths:
            self.added_files.append(fp)
            if fp in self.file_to_family:
                family, tag = self.file_to_family[fp]
                self.registered[family] = tag
        return []

    def getFont(self, name, size=32, bold=False, italic=False, lineSpacing=1,
                monospace=False, rasterScale=1.0):
        self.lookup_history.append((name, list(self.added_files)))
        if name in self.registered:
            return _FakeGLFont(name, size=size, source=self.registered[name])
        return False


def _make_fake_window():
    return types.SimpleNamespace(
        units="pix",
        size=np.array([800, 600], dtype=float),
        clientSize=np.array([800, 600], dtype=float),
        pixScaleFactor=1.0,
        autoLog=False,
        blendMode="avg",
        useFBO=False,
        USE_LEGACY_GL=False,
        monitor=None,
        mouseVisible=True,
        winHandle=None,
        setMouseVisible=lambda visible: None,
        backend=types.SimpleNamespace(getMousePos=lambda: (0.0, 0.0)),
        _toDraw=[],
        _toDrawDepths=[],
        _textbox2Shaders={("alpha", False): object()},
        addEditable=lambda stim: None,
        removeEditable=lambda stim: None,
    )


def _fake_layout(self):
    """Deterministic headless layout using TextBox2._fitToText."""
    self._layingOut = True
    try:
        n_lines = max(1, self._text.count("\n") + 1)
        line_height = 20.0
        total_height = line_height * n_lines
        if any(self.__dict__.get("_sizeFits", (False, False))):
            self._fitToText((100.0, total_height))
        # Glyph ink bounds are slightly shorter than full line height,
        # matching real FreeType glyphs where ink height < ascender - descender.
        ink_half = max(1.0, total_height * 0.35)
        content_size = self.contentBox._size.pix
        half_y_rel = ink_half / content_size[1]
        verts = np.array([
            [-0.25, -half_y_rel],
            [0.25, -half_y_rel],
            [0.25, half_y_rel],
            [-0.25, half_y_rel],
        ], dtype=float)
        self._vertices = layout.Vertices(
            verts, obj=self.contentBox, flip=self.flip
        )
        self._layoutKey = self._getLayoutKey()
        self._needLayout = False
        self._needVertexUpdate = True
    finally:
        self._layingOut = False


@pytest.fixture
def headless_text_env(monkeypatch):
    """Patch TextBox2 font manager and layout for headless tests without leaks."""
    monkeypatch.setattr(textbox2_mod.TextBox2, "_layout", _fake_layout)

    def _setup(file_to_family=None):
        fake_mgr = _FakeFontManager(file_to_family or {})
        monkeypatch.setattr(textbox2_mod, "allFonts", fake_mgr)
        return fake_mgr

    return _setup


def test_init_registers_fontfiles_before_resolving_font(headless_text_env):
    fake_mgr = headless_text_env({"/fonts/CustomSans.ttf": ("CustomSans", "custom-file")})

    stim = TextStim(
        _make_fake_window(),
        text="Hello",
        font="CustomSans",
        fontFiles=["/fonts/CustomSans.ttf"],
    )

    assert stim.font == "CustomSans"
    assert stim.glFont.name == "CustomSans"
    assert stim.glFont.source == "custom-file"
    assert stim.fontFiles == ["/fonts/CustomSans.ttf"]
    assert fake_mgr.lookup_history[0] == ("CustomSans", ["/fonts/CustomSans.ttf"])


def test_fontfiles_default_returns_list_not_descriptor(headless_text_env):
    headless_text_env()

    stim = TextStim(_make_fake_window(), text="Hello", font="Arial")

    assert not isinstance(stim.fontFiles, attributeSetter)
    assert stim.fontFiles == []


def test_fontfiles_setter_registers_and_reloads_font(headless_text_env):
    fake_mgr = headless_text_env({"/fonts/ArialOverride.ttf": ("Arial", "override-file")})

    stim = TextStim(_make_fake_window(), text="Hello", font="Arial")
    assert stim.glFont.source == "system"

    stim.fontFiles = ["/fonts/ArialOverride.ttf"]

    assert stim.fontFiles == ["/fonts/ArialOverride.ttf"]
    assert "/fonts/ArialOverride.ttf" in fake_mgr.added_files
    assert stim.glFont.source == "override-file"


def test_update_vertices_preserves_auto_height_and_clean_flags(headless_text_env):
    headless_text_env()

    stim = TextStim(_make_fake_window(), text="One line", font="Arial", units="pix")

    assert stim._sizeFits == (False, True)
    stim._updateVertices()

    # After updating vertices, auto-height and clean layout/vertex flags must hold.
    assert stim._sizeFits == (False, True)
    assert stim._needLayout is False
    assert stim._needVertexUpdate is False
    single_line_height = float(stim.size[1])
    assert single_line_height == pytest.approx(20.0)

    # Expanding text to three lines must still auto-grow the height.
    stim.text = "Line 1\nLine 2\nLine 3"
    stim._updateVertices()

    assert stim._sizeFits == (False, True)
    assert stim._needLayout is False
    assert stim._needVertexUpdate is False
    assert float(stim.size[1]) == pytest.approx(60.0)
    assert float(stim.size[1]) > single_line_height


def test_wrapwidth_preserves_auto_height_flag(headless_text_env):
    headless_text_env()

    stim = TextStim(_make_fake_window(), text="Hello", font="Arial", units="pix")

    stim.wrapWidth = 300
    assert stim._sizeFits == (False, True)
    assert float(stim.size[0]) == pytest.approx(300.0)

    # Explicit fixed size disables auto-height and wrapWidth keeps that explicit height.
    stim.size = [250, 90]
    assert stim._sizeFits == (False, False)
    stim.wrapWidth = 180
    assert stim._sizeFits == (False, False)
    assert float(stim.size[0]) == pytest.approx(180.0)
    assert float(stim.size[1]) == pytest.approx(90.0)
