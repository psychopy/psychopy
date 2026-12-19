from types import SimpleNamespace

import numpy as np

from psychopy.visual.target import TargetStim, targetFromDict


class _DummyWin:
    """Minimal headless window stub supporting TargetStim layout math."""

    def __init__(self, size=(800, 600), units="height"):
        self.size = np.array(size)
        self.units = units
        self.colorSpace = "rgb"
        self.color = [0, 0, 0]
        self.autoLog = False
        self.pixScaleFactor = 1.0
        self._maxLineWidth = None
        self._haveShaders = False
        self.useRetina = False
        self.monitor = None
        self.viewScale = None
        self.viewPos = None
        self.viewOri = 0.0
        self._isMainCurrent = True
        self.mouseVisible = True
        self._toDraw = []
        self._toDrawDepths = []
        self.winType = "pyglet"
        self.backend = SimpleNamespace(getMousePos=lambda: np.array([0.0, 0.0]))

    def setMouseVisible(self, visible, log=None):
        self.mouseVisible = visible


def test_pos_setter_updates_pos_without_corrupting_size():
    win = _DummyWin(size=(800, 600), units="pix")
    target = TargetStim(win, units="pix", pos=(10, 20), radius=50, innerRadius=10)

    # Set an explicit size so self._size exists before moving the target.
    target.size = (120, 120)
    assert np.allclose(target._size.pix, (120, 120))

    target.pos = (30, -40)
    assert hasattr(target, "_pos")
    assert np.allclose(target._pos.pix, (30, -40))
    assert np.allclose(target._size.pix, (120, 120))
    assert np.allclose(target.pos, (30, -40))
    assert np.allclose(target.outer.pos, (30, -40))
    assert np.allclose(target.inner.pos, (30, -40))

    target.setPos((-15, 25))
    assert np.allclose(target._pos.pix, (-15, 25))
    assert np.allclose(target._size.pix, (120, 120))
    assert np.allclose(target.outer.pos, (-15, 25))
    assert np.allclose(target.inner.pos, (-15, 25))


def test_target_from_dict_returns_target_without_mutating_spec():
    win = _DummyWin(size=(800, 600), units="pix")
    spec = {
        "outer_diameter": 100,
        "outer_stroke_width": 4,
        "outer_fill_color": "blue",
        "outer_line_color": "white",
        "inner_diameter": 20,
        "inner_stroke_width": 2,
        "inner_fill_color": "red",
        "inner_line_color": "green",
    }
    original = dict(spec)

    target = targetFromDict(win, spec, name="cal", pos=(10, -20), units="pix")

    assert isinstance(target, TargetStim)
    assert spec == original
    assert np.isclose(target.outerRadius, 50.0)
    assert np.isclose(target.innerRadius, 10.0)
    assert target.lineWidth == 4
    assert target.inner.lineWidth == 2
    assert np.allclose(target.pos, (10, -20))
    assert target.units == "pix"


def test_target_from_dict_partial_spec_does_not_mutate_or_crash():
    win = _DummyWin(size=(800, 600), units="height")
    spec = {"outer_fill_color": "yellow"}
    original = dict(spec)

    target = targetFromDict(win, spec, units="height")

    assert isinstance(target, TargetStim)
    assert spec == original
    assert np.isclose(target.outerRadius, 0.05)
    assert np.isclose(target.innerRadius, 0.01)
    assert target.lineWidth == 2


def test_target_from_dict_explicit_none_values_use_safe_defaults():
    win = _DummyWin(size=(800, 600), units="height")
    spec = {
        "outer_diameter": None,
        "inner_diameter": None,
        "outer_stroke_width": None,
        "inner_stroke_width": None,
        "outer_fill_color": None,
    }
    original = dict(spec)

    target = targetFromDict(win, spec, units="height")

    assert isinstance(target, TargetStim)
    assert spec == original
    assert np.isclose(target.outerRadius, 0.05)
    assert np.isclose(target.innerRadius, 0.01)
    assert target.lineWidth == 2
    assert target.inner.lineWidth == 2
    assert target.outer._fillColor.alpha == 0.0


def test_target_from_dict_preserves_zero_diameter():
    win = _DummyWin(size=(800, 600), units="pix")
    spec = {"outer_diameter": 60, "inner_diameter": 0}

    target = targetFromDict(win, spec, units="pix")

    assert isinstance(target, TargetStim)
    assert np.isclose(target.outerRadius, 30.0)
    assert np.isclose(target.innerRadius, 0.0)


def test_target_from_dict_roundtrip():
    win = _DummyWin(size=(800, 600), units="pix")
    orig = TargetStim(
        win,
        units="pix",
        pos=(0, 0),
        radius=40,
        innerRadius=12,
        lineWidth=3,
        innerLineWidth=1,
    )
    spec = dict(orig)
    rebuilt = targetFromDict(win, spec, units="pix")

    assert isinstance(rebuilt, TargetStim)
    assert np.isclose(rebuilt.outerRadius, orig.outerRadius)
    assert np.isclose(rebuilt.innerRadius, orig.innerRadius)
    assert rebuilt.lineWidth == orig.lineWidth
    assert rebuilt.inner.lineWidth == orig.inner.lineWidth
