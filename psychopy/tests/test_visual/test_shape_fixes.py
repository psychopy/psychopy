"""Regression tests for BaseShapeStim._calculateMinEdges and legacy RGB args."""

from types import SimpleNamespace
import warnings

import numpy as np
import pytest

from psychopy.visual.shape import BaseShapeStim


def _make_dummy_win():
    """Create a lightweight window stub sufficient for headless BaseShapeStim init."""
    return SimpleNamespace(
        units="pix",
        size=np.array([800, 600]),
        colorSpace="rgb",
        autoLog=False,
        useRetina=False,
        pixScaleFactor=1.0,
        _maxLineWidth=None,
        monitor=None,
        _toDraw=[],
        _toDrawDepths=[],
        useFBO=False,
        viewScale=None,
        viewPos=None,
        viewOri=0.0,
        mouseVisible=True,
        setMouseVisible=lambda *args, **kwargs: None,
        winHandle=None,
        backend=SimpleNamespace(
            winTypeName="pyglet",
            _frameSizePixels=(800, 600),
            getMousePos=lambda *args, **kwargs: (0, 0),
            setMousePos=lambda *args, **kwargs: None,
        ),
        _frameSizePixels=(800, 600),
        viewport=(0, 0, 800, 600),
        scissor=(0, 0, 800, 600),
        _stencil=None,
        _haveShaders=False,
    )


@pytest.mark.parametrize("line_width", [0, 0.0, -1.0, -0.1, 0.01, 0.1, 0.2, 0.24, 0.25])
def test_calculate_min_edges_handles_zero_negative_and_thin_lines(line_width):
    """Zero, negative, or sub-0.25px lineWidths must not raise or warn."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        assert BaseShapeStim._calculateMinEdges(line_width, threshold=1) == 360
        assert BaseShapeStim._calculateMinEdges(line_width, threshold=5) == 72
        default_edges = BaseShapeStim._calculateMinEdges(line_width)
        assert isinstance(default_edges, int)
        assert default_edges >= 3


def test_calculate_min_edges_preserves_normal_line_widths():
    """Standard line widths keep their expected edge counts and grow monotonically."""
    assert BaseShapeStim._calculateMinEdges(1.0, threshold=180) == 12
    assert BaseShapeStim._calculateMinEdges(1.5, threshold=180) == 18
    assert BaseShapeStim._calculateMinEdges(5.0, threshold=5) == 72
    assert BaseShapeStim._calculateMinEdges(10.0, threshold=5) == 125
    assert BaseShapeStim._calculateMinEdges(20.0, threshold=5) == 251

    widths = [0.0, 0.1, 0.25, 0.5, 1.0, 3.0, 10.0, 20.0]
    counts = [BaseShapeStim._calculateMinEdges(w, threshold=180) for w in widths]
    assert counts == sorted(counts)


@pytest.mark.parametrize("line_width", [0, 0.1])
def test_circle_vertices_with_borderless_or_thin_line_width(line_width):
    """Creating a circle BaseShapeStim with lineWidth=0 or 0.1 must succeed."""
    stim = BaseShapeStim(
        _make_dummy_win(),
        vertices="circle",
        lineWidth=line_width,
        autoLog=False,
    )
    assert stim.vertices.ndim == 2
    assert stim.vertices.shape == (72, 2)


def test_legacy_fill_rgb_and_line_rgb_are_applied():
    """Passing deprecated fillRGB or lineRGB must apply those RGB colors."""
    stim = BaseShapeStim(
        _make_dummy_win(),
        fillRGB=(1.0, -1.0, -1.0),
        lineRGB=(-1.0, 1.0, -1.0),
        autoLog=False,
    )
    assert np.allclose(stim._fillColor.rgb, [1.0, -1.0, -1.0])
    assert np.allclose(stim._borderColor.rgb, [-1.0, 1.0, -1.0])


def test_legacy_fill_rgb_honors_rgb_space_under_other_color_space():
    """fillRGB must remain interpreted in rgb space even when colorSpace differs."""
    stim = BaseShapeStim(
        _make_dummy_win(),
        colorSpace="rgb255",
        fillRGB=(1.0, -1.0, -1.0),
        lineRGB=(-1.0, -1.0, 1.0),
        autoLog=False,
    )
    assert np.allclose(stim._fillColor.rgb255, [255.0, 0.0, 0.0])
    assert np.allclose(stim._borderColor.rgb255, [0.0, 0.0, 255.0])
