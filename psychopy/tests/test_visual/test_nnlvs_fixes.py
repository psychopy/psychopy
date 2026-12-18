# -*- coding: utf-8 -*-
"""Unit tests for unit conversions and validation in psychopy.visual.nnlvs."""

import numpy as np
import pytest

from psychopy.visual import nnlvs, window


@pytest.fixture
def headless_vshd(monkeypatch):
    """Create a VisualSystemHD instance without opening a graphics context."""
    def fake_window_init(self, *args, **kwargs):
        self._closed = True
        self.useFBO = False
        self._nearClip = 0.01
        self._farClip = 100.0
        self._projectionMatrix = np.identity(4, dtype=np.float32)
        self._viewMatrix = np.identity(4, dtype=np.float32)

    def fake_set_buffer(self, buffer, clear=True):
        self.buffer = buffer

    monkeypatch.setattr(window.Window, "__init__", fake_window_init)
    monkeypatch.setattr(
        window.Window, "size", property(lambda self: (1920, 1200))
    )
    monkeypatch.setattr(
        window.Window, "frameBufferSize", property(lambda self: (3840, 1200))
    )
    monkeypatch.setattr(nnlvs.VisualSystemHD, "_setupEyeBuffers", lambda self: None)
    monkeypatch.setattr(nnlvs.VisualSystemHD, "_setupLensCorrection", lambda self: None)
    monkeypatch.setattr(nnlvs.VisualSystemHD, "setBuffer", fake_set_buffer)

    return nnlvs.VisualSystemHD()


def test_vshd_screen_dimensions_in_meters():
    """Screen height and width should convert 9.6 um pixels to meters."""
    desc = nnlvs.vshdModels["vshd"]
    assert desc["scrHeightM"] == pytest.approx(0.01152)
    assert desc["scrWidthM"] == pytest.approx(0.018432)


def test_default_eye_offsets_in_meters_and_cm(headless_vshd):
    """Default eye offsets should initialize in meters to match getter and view matrix."""
    assert headless_vshd._eyeOffsets["left"] == pytest.approx(-0.031)
    assert headless_vshd._eyeOffsets["right"] == pytest.approx(0.031)

    headless_vshd.setBuffer("left")
    assert headless_vshd.eyeOffset == pytest.approx(-3.1)
    headless_vshd.setPerspectiveView(applyTransform=False)
    assert headless_vshd._viewMatrix[0, 3] == pytest.approx(0.031)

    headless_vshd.setBuffer("right")
    assert headless_vshd.eyeOffset == pytest.approx(3.1)
    headless_vshd.setPerspectiveView(applyTransform=False)
    assert headless_vshd._viewMatrix[0, 3] == pytest.approx(-0.031)


def test_set_diopters_rejects_invalid_eye(headless_vshd):
    """setDiopters should reject unknown eye names without mutating the dict."""
    with pytest.raises(ValueError):
        headless_vshd.setDiopters(-2, eye="center")
    assert set(headless_vshd._diopters.keys()) == {"left", "right"}

    headless_vshd.setDiopters(-2, eye="right")
    assert headless_vshd._diopters["right"] == -2


def test_set_eye_offset_rejects_invalid_eye(headless_vshd):
    """setEyeOffset should reject unknown eye names without mutating the dict."""
    with pytest.raises(ValueError):
        headless_vshd.setEyeOffset(3.2, eye="back")
    assert set(headless_vshd._eyeOffsets.keys()) == {"left", "right"}

    headless_vshd.setEyeOffset(3.2, eye="right")
    assert headless_vshd._eyeOffsets["right"] == pytest.approx(0.032)
    headless_vshd.setBuffer("right")
    assert headless_vshd.eyeOffset == pytest.approx(3.2)
