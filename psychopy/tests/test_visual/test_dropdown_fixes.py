"""Headless regression tests for DropDownCtrl initialization, rating indexing, and value sync."""

import types
import numpy as np
import pytest

from psychopy.visual import dropdown as dropdown_mod
from psychopy.visual.button import ButtonStim
from psychopy.visual.dropdown import DropDownCtrl
from psychopy.visual.shape import ShapeStim
from psychopy.visual.textbox2 import textbox2 as textbox2_mod


class _FakeGLFont:
    """Minimal stand-in for GLFont during headless DropDownCtrl construction."""

    def __init__(self, name, size):
        self.name = name
        self.size = size
        self.atlas = types.SimpleNamespace(format="alpha")


class _FakeFontManager:
    """In-memory font manager returning fake fonts without FreeType."""

    def getFont(self, name, size=32, bold=False, italic=False, lineSpacing=1,
                monospace=False, rasterScale=1.0):
        return _FakeGLFont(name, size=size)


class _HeadlessSlider:
    """Minimal Slider stand-in exposing the attributes DropDownCtrl uses."""

    def __init__(self, win, startValue=None, labels=(), ticks=(), **kwargs):
        self.win = win
        self.labels = list(labels)
        self.ticks = list(ticks)
        self.rating = startValue
        self.markerPos = startValue
        self.active = False
        self._size = np.array([0.4, 0.2], dtype=float)
        self.pos = np.array([0.0, 0.0], dtype=float)
        self.draw_calls = 0

    @property
    def size(self):
        return self._size

    @size.setter
    def size(self, value):
        if hasattr(value, "height"):
            self._size = np.array(getattr(value, self.win.units), dtype=float)
        else:
            self._size = np.array(value, dtype=float)

    def draw(self):
        self.draw_calls += 1


def _make_fake_window(units="height"):
    return types.SimpleNamespace(
        units=units,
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


@pytest.fixture
def headless_dropdown_env(monkeypatch):
    """Patch font loading, Slider, and GL draw calls for headless DropDownCtrl tests."""
    monkeypatch.setattr(textbox2_mod, "allFonts", _FakeFontManager())
    monkeypatch.setattr(dropdown_mod, "Slider", _HeadlessSlider)
    monkeypatch.setattr(ButtonStim, "draw", lambda self: None)
    monkeypatch.setattr(ShapeStim, "draw", lambda self: None)
    monkeypatch.setattr(ButtonStim, "isClicked", property(lambda self: False))


def test_init_default_and_non_center_anchor_positions_menu(headless_dropdown_env):
    win = _make_fake_window(units="height")
    dd = DropDownCtrl(win)

    assert dd.text == ""
    assert dd.value == ""
    assert dd.menu.active is False
    # choices are reversed with blank appended: ["three", "two", "one", ""]
    assert dd.choices == ["three", "two", "one", ""]

    dd_tl = DropDownCtrl(
        win, pos=(0.1, 0.2), size=(0.4, 0.2), anchor="top-left", choices=("a", "b")
    )
    expected = dd_tl.pos + (dd_tl.size * dd_tl.box._vertices.anchorAdjust)
    expected[1] -= dd_tl.menu.size[1] / 2 + dd_tl.size[1]
    assert np.allclose(dd_tl.menu.pos, expected)
    assert np.isclose(dd_tl.menu.pos[0], dd_tl.contentBox.pos[0])

    # Setting pos must work even when glyph _vertices has not been created yet.
    if hasattr(dd_tl, "_vertices"):
        del dd_tl._vertices
    dd_tl.pos = (0.2, 0.3)
    expected_moved = dd_tl.pos + (dd_tl.size * dd_tl.box._vertices.anchorAdjust)
    expected_moved[1] -= dd_tl.menu.size[1] / 2 + dd_tl.size[1]
    assert np.allclose(dd_tl.menu.pos, expected_moved)
    assert np.isclose(dd_tl.menu.pos[0], dd_tl.contentBox.pos[0])


def test_draw_handles_float_rating_from_slider(headless_dropdown_env):
    win = _make_fake_window(units="height")
    dd = DropDownCtrl(win, choices=("one", "two", "three"))

    dd.showMenu()
    dd.menu.rating = 1.0  # Slider returns float ratings with granularity=1
    dd.draw()

    assert dd.text == "two"
    assert dd.value == "two"
    assert dd.menu.active is False
    assert dd.menu.rating is None

    dd.showMenu()
    dd.menu.rating = np.float64(2.0)
    dd.draw()

    assert dd.text == "one"
    assert dd.value == "one"
    assert dd.menu.active is False


def test_draw_handles_string_rating_and_out_of_bounds_rating(headless_dropdown_env):
    win = _make_fake_window(units="height")
    dd = DropDownCtrl(win, choices=("one", "two", "three"))

    dd.showMenu()
    dd.menu.rating = "three"
    dd.draw()
    assert dd.text == "three"
    assert dd.menu.active is False

    # Out-of-bounds, unknown string, or non-finite ratings must not raise or corrupt text.
    for bad_rating in (-1, 99, 99.0, float("nan"), "missing"):
        dd.showMenu()
        dd.menu.rating = bad_rating
        dd.draw()
        assert dd.text == "three"
        assert dd.menu.active is False


def test_value_setter_syncs_text_and_handles_none(headless_dropdown_env):
    win = _make_fake_window(units="height")
    dd = DropDownCtrl(win, choices=("one", "two", "three"))

    dd.value = "two"
    assert dd.text == "two"
    assert dd.value == "two"
    assert dd.menu.rating == dd.choices.index("two")

    dd.value = None
    assert dd.text == ""
    assert dd.value == ""
    assert dd.menu.rating == dd.choices.index("")

    dd.value = "one"
    with pytest.raises(ValueError):
        dd.value = "nonexistent"
    assert dd.text == "one"
    assert dd.value == "one"
