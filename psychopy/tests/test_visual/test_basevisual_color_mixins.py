#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Headless unit tests for BaseColorMixin and BorderColorMixin in basevisual."""

import numpy as np

from psychopy.colors import Color
from psychopy.visual.basevisual import BorderColorMixin, ColorMixin


class _DummyColorStim(ColorMixin):
    """Minimal headless stimulus using ColorMixin (no OpenGL Window)."""

    def __init__(self, colorSpace="rgb"):
        self.name = "dummyColorStim"
        self.autoLog = False
        self.colorSpace = colorSpace
        self.foreColor = "white"
        self.fillColor = "gray"
        self.borderColor = "black"


class _DummyBorderStim(BorderColorMixin):
    """Minimal headless stimulus using BorderColorMixin only."""

    def __init__(self, colorSpace="rgb"):
        self.name = "dummyBorderStim"
        self.autoLog = False
        self.colorSpace = colorSpace
        self.borderColor = "black"


def test_set_line_color_forwards_colorspace_and_operations():
    stim = _DummyBorderStim(colorSpace="rgb")

    # Passing an explicit colorSpace different from stim.colorSpace must work
    stim.setLineColor((255, 0, 0), colorSpace="rgb255")
    assert np.allclose(stim._borderColor.rgb, [1.0, -1.0, -1.0])

    # Operations '+' and '-' must be forwarded instead of overwritten with ''
    stim.borderColor = (0.2, 0.0, -0.5)
    stim.setLineColor((0.3, 0.4, 0.5), operation="+")
    assert np.allclose(stim._borderColor.rgb, [0.5, 0.4, 0.0])

    stim.setLineColor((0.1, 0.2, 0.0, 0.0), colorSpace="rgba", operation="-")
    assert np.allclose(stim._borderColor.rgb, [0.4, 0.2, 0.0])
    assert np.isclose(stim._borderColor.alpha, 1.0)


def test_set_line_color_forwards_all_arguments_to_set_border_color():
    calls = []

    class _SpyBorderStim(_DummyBorderStim):
        def setBorderColor(self, color, colorSpace=None, operation="", log=None):
            calls.append((color, colorSpace, operation, log))
            return super().setBorderColor(
                color, colorSpace=colorSpace, operation=operation, log=log
            )

    stim = _SpyBorderStim(colorSpace="rgb")
    stim.setLineColor((0, 255, 0), colorSpace="rgb255", operation="", log=False)

    assert calls == [((0, 255, 0), "rgb255", "", False)]
    assert np.allclose(stim._borderColor.rgb, [-1.0, 1.0, -1.0])


def test_line_width_property_and_set_line_width_operations():
    stim = _DummyBorderStim()

    # Setting borderWidth must be readable via lineWidth (not an attributeSetter)
    stim.borderWidth = 3
    assert stim.lineWidth == 3
    assert stim.borderWidth == 3

    # Setting lineWidth must update borderWidth
    stim.lineWidth = 5
    assert stim.lineWidth == 5
    assert stim.borderWidth == 5

    # Operations via setLineWidth must work cleanly without TypeError
    stim.setLineWidth(2, operation="+")
    assert np.isclose(stim.lineWidth, 7.0)
    assert np.isclose(stim.borderWidth, 7.0)

    stim.setLineWidth(1.5, operation="-")
    assert np.isclose(stim.lineWidth, 5.5)
    assert np.isclose(stim.borderWidth, 5.5)

    stim.setLineWidth(2, operation="*")
    assert np.isclose(stim.lineWidth, 11.0)
    assert np.isclose(stim.borderWidth, 11.0)


def test_set_line_width_initial_and_respects_subclass_override():
    # Initial setLineWidth on uninitialized borderWidth sets both attributes
    stim = _DummyBorderStim()
    stim.setLineWidth(4, operation="", log=False)
    assert np.isclose(stim.lineWidth, 4.0)
    assert np.isclose(stim.borderWidth, 4.0)

    # Subclasses overriding lineWidth (such as TargetStim) must keep working
    class _OverrideLineWidthStim(_DummyBorderStim):
        def __init__(self):
            super().__init__()
            self._customWidth = 2.0

        @property
        def lineWidth(self):
            return self._customWidth

        @lineWidth.setter
        def lineWidth(self, value):
            self._customWidth = float(value)

    sub = _OverrideLineWidthStim()
    sub.setLineWidth(5, log=False)
    assert np.isclose(sub.lineWidth, 5.0)
    assert "borderWidth" not in sub.__dict__

    sub.setLineWidth(2, operation="+", log=False)
    assert np.isclose(sub.lineWidth, 7.0)
    assert "borderWidth" not in sub.__dict__


def test_set_contrast_operations_and_none():
    stim = _DummyColorStim()
    assert stim.contrast == 1

    # Direct assignment with '' and '='
    stim.setContrast(0.5)
    assert np.isclose(stim.contrast, 0.5)
    assert np.isclose(stim._fillColor.contrast, 0.5)
    assert np.isclose(stim._borderColor.contrast, 0.5)

    stim.setContrast(0.6, operation="=")
    assert np.isclose(stim.contrast, 0.6)

    # Incremental '+' and '-' must not overwrite contrast beforehand
    stim.setContrast(0.2, operation="+")
    assert np.isclose(stim.contrast, 0.8)
    assert np.isclose(stim._fillColor.contrast, 0.8)
    assert np.isclose(stim._borderColor.contrast, 0.8)

    stim.setContrast(0.3, operation="-")
    assert np.isclose(stim.contrast, 0.5)
    assert np.isclose(stim._fillColor.contrast, 0.5)
    assert np.isclose(stim._borderColor.contrast, 0.5)

    # Invalid operation must not mutate contrast
    stim.setContrast(0.9, operation="invalid")
    assert np.isclose(stim.contrast, 0.5)

    # None leaves existing contrast untouched without crashing
    stim.setContrast(None)
    assert np.isclose(stim.contrast, 0.5)
    stim.setContrast(None, operation="+")
    assert np.isclose(stim.contrast, 0.5)

    # Rendered foreColor reflects updated contrast
    assert np.allclose(stim.foreColor, Color("white", contrast=0.5).render("rgb"))
