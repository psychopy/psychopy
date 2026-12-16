#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Headless unit tests for Slider color properties and borderColor styling."""

from types import SimpleNamespace
import numpy as np
import pytest

from psychopy.colors import Color
from psychopy.visual.slider import Slider


class _StubLine:
    """Minimal stand-in for Slider.line (Rect) mimicking ShapeStim color props."""

    def __init__(self):
        self.color_set_count = 0
        self._color = None
        self._fillColor = None
        self._borderColor = None

    @property
    def color(self):
        return self._color

    @color.setter
    def color(self, value):
        self.color_set_count += 1
        self._color = value
        self._fillColor = value
        self._borderColor = value

    @property
    def fillColor(self):
        return self._fillColor

    @fillColor.setter
    def fillColor(self, value):
        self._fillColor = value


def _make_headless_slider(style="rating", colorSpace="rgb", with_elements=True):
    """Build a Slider instance without an OpenGL Window."""
    slider = object.__new__(Slider)
    slider.autoLog = False
    slider._colorSpace = colorSpace
    slider._style = style
    if with_elements:
        slider.line = _StubLine()
        slider.tickLines = SimpleNamespace(colors=None, opacities=None)
        slider.marker = SimpleNamespace(fillColor=None)
        slider.labelObjs = [
            SimpleNamespace(color=None),
            SimpleNamespace(color=None),
        ]
    return slider


def test_color_getters_and_synonyms():
    slider = _make_headless_slider(style="rating", colorSpace="rgb")

    slider.foreColor = "blue"
    assert slider.foreColor is not None
    assert np.allclose(slider.foreColor, Color("blue").rgb)
    assert np.allclose(slider.labelColor, Color("blue").rgb)
    assert np.allclose(slider.color, Color("blue").rgb)
    for lbl in slider.labelObjs:
        assert lbl.color == Color("blue")
        assert lbl.color is not slider._foreColor

    slider.labelColor = "green"
    assert np.allclose(slider.foreColor, Color("green").rgb)
    assert np.allclose(slider.labelColor, Color("green").rgb)

    slider.fillColor = "red"
    assert slider.fillColor is not None
    assert np.allclose(slider.fillColor, Color("red").rgb)
    assert np.allclose(slider.markerColor, Color("red").rgb)
    assert np.allclose(slider.backColor, Color("red").rgb)
    assert slider.marker.fillColor == Color("red")
    assert slider.marker.fillColor is not slider._fillColor

    slider.markerColor = "yellow"
    assert np.allclose(slider.fillColor, Color("yellow").rgb)
    assert np.allclose(slider.markerColor, Color("yellow").rgb)

    slider.borderColor = "white"
    assert slider.borderColor is not None
    assert np.allclose(slider.borderColor, Color("white").rgb)
    assert np.allclose(slider.lineColor, Color("white").rgb)

    # Verify getters respect other color spaces as well
    slider.colorSpace = "hex"
    assert slider.foreColor == Color("green").hex
    assert slider.fillColor == Color("yellow").hex
    assert slider.borderColor == Color("white").hex

    slider.colorSpace = "named"
    assert slider.foreColor == "green"
    assert slider.fillColor == "yellow"
    assert slider.borderColor == "white"


@pytest.mark.parametrize("style", ["rating", "radio"])
def test_border_color_rating_and_radio_styles(style):
    slider = _make_headless_slider(style=style, colorSpace="rgba")

    slider.borderColor = (1.0, -1.0, -1.0, 0.5)

    assert np.allclose(slider.borderColor, (1.0, -1.0, -1.0, 0.5))
    assert slider.line.color_set_count == 1
    assert slider.line._borderColor == Color((1.0, -1.0, -1.0, 0.5), "rgba")
    assert slider.line._fillColor == Color((1.0, -1.0, -1.0, 0.5), "rgba")
    assert np.isclose(slider.line._fillColor.alpha, 0.5)
    assert slider.tickLines.colors == Color((1.0, -1.0, -1.0, 0.5), "rgba")
    assert np.isclose(slider.tickLines.opacities, 0.5)


@pytest.mark.parametrize("style", ["slider", ["slider"], ["slider", "labels45"]])
def test_border_color_slider_style_translucent_fill(style):
    slider = _make_headless_slider(style=style, colorSpace="rgba")

    slider.borderColor = (1.0, 1.0, 1.0, 0.5)

    assert np.allclose(slider.borderColor, (1.0, 1.0, 1.0, 0.5))
    # Slider keeps an outline at full requested alpha, with translucent 0.2x fill
    assert slider.line.color_set_count == 1
    assert np.isclose(slider.line._borderColor.alpha, 0.5)
    assert np.isclose(slider.line._fillColor.alpha, 0.1)
    assert np.isclose(slider._borderColor.alpha, 0.5)
    assert slider.tickLines.colors == Color((1.0, 1.0, 1.0, 0.5), "rgba")
    assert np.isclose(slider.tickLines.opacities, 0.5)


@pytest.mark.parametrize("style", ["scrollbar", ["scrollbar"], ["scrollbar", "labels45"]])
def test_border_color_scrollbar_style_no_outline_translucent_fill(style):
    slider = _make_headless_slider(style=style, colorSpace="rgb")

    slider.borderColor = "white"

    assert np.allclose(slider.borderColor, Color("white").rgb)
    # Scrollbar does not set an outline via line.color, only translucent fillColor
    assert slider.line.color_set_count == 0
    assert slider.line._borderColor is None
    assert np.isclose(slider.line._fillColor.alpha, 0.2)
    assert np.isclose(slider._borderColor.alpha, 1.0)
    assert slider.tickLines.colors == Color("white")
    assert np.isclose(slider.tickLines.opacities, 1.0)


@pytest.mark.parametrize("style", ["rating", "slider", "scrollbar"])
def test_border_color_none_and_reset(style):
    slider = _make_headless_slider(style=style, colorSpace="rgba")

    slider.borderColor = None
    assert np.isclose(slider._borderColor.alpha, 0.0)
    assert np.isclose(slider.line._fillColor.alpha, 0.0)
    assert np.isclose(slider.tickLines.opacities, 0.0)

    slider.borderColor = "white"
    assert np.isclose(slider.tickLines.opacities, 1.0)
    expected_fill_alpha = 0.2 if style in ("slider", "scrollbar") else 1.0
    assert np.isclose(slider.line._fillColor.alpha, expected_fill_alpha)


def test_color_setters_before_elements_exist():
    slider = _make_headless_slider(style="slider", colorSpace="rgb", with_elements=False)
    slider.foreColor = "white"
    slider.fillColor = "red"
    slider.borderColor = "blue"

    assert np.allclose(slider.foreColor, Color("white").rgb)
    assert np.allclose(slider.fillColor, Color("red").rgb)
    assert np.allclose(slider.borderColor, Color("blue").rgb)

    # Also verify None placeholders (as during __init__ before _createElements)
    slider.line = None
    slider.tickLines = None
    slider.marker = None
    slider.labelObjs = None
    slider.foreColor = "green"
    slider.fillColor = "yellow"
    slider.borderColor = "black"
    assert np.allclose(slider.foreColor, Color("green").rgb)
    assert np.allclose(slider.fillColor, Color("yellow").rgb)
    assert np.allclose(slider.borderColor, Color("black").rgb)
