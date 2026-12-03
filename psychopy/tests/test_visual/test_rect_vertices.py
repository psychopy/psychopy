"""Tests for custom vertex tessellation on psychopy.visual.Rect (issue #5225)."""

from copy import copy

import numpy as np
import pytest

from psychopy import visual
from psychopy.visual.shape import ShapeStim


class TestRectVertices:
    """Verify that Rect inherits ShapeStim tessellation for custom vertices."""

    @classmethod
    def setup_class(cls):
        cls.win = visual.Window(
            [128, 128], units="height", allowGUI=False, autoLog=False
        )

    @classmethod
    def teardown_class(cls):
        cls.win.close()

    def test_rect_is_shapestim_and_tessellates_default_quad(self):
        """Default 4-vertex Rect should subclass ShapeStim and tessellate into 2 triangles."""
        rect = visual.Rect(
            self.win,
            width=0.4,
            height=0.2,
            fillColor="white",
            lineColor="red",
            autoLog=False,
        )
        assert isinstance(rect, ShapeStim)
        assert rect.width == pytest.approx(0.4)
        assert rect.height == pytest.approx(0.2)
        assert hasattr(rect, "_tesselVertices")
        assert rect._tesselVertices.shape == (6, 2)
        assert np.asarray(rect.border).shape == (4, 2)

    def test_rect_concave_nine_vertices_fill_matches_border(self):
        """Setting concave 9-vertex polygon on Rect tessellates all vertices without skipping."""
        rect = visual.Rect(
            self.win,
            size=(0.4, 0.4),
            fillColor="white",
            lineColor="red",
            autoLog=False,
        )
        verts = [
            [-0.5, 0.5],
            [0.0, 0.5],
            [0.5, 0.5],
            [0.5, 0.0],
            [0.5, -0.5],
            [0.0, -0.5],
            [-0.5, -0.5],
            [-0.5, 0.0],
            [-1.0, 0.25],
        ]
        rect.vertices = verts

        assert np.allclose(rect.border, verts)
        assert hasattr(rect, "_tesselVertices")
        assert rect._tesselVertices.ndim == 2
        assert rect._tesselVertices.shape[1] == 2
        assert len(rect._tesselVertices) >= 9
        assert len(rect._tesselVertices) % 3 == 0
        dists = np.linalg.norm(rect._tesselVertices - np.array([-1.0, 0.25]), axis=1)
        assert np.min(dists) < 1e-6
        rect.draw()

    def test_rect_copy_preserves_original_border_pixels(self):
        """Mutating a shallow copy's pos/size must not displace the original Rect's border."""
        rect = visual.Rect(
            self.win,
            units="pix",
            pos=(0, 0),
            size=(64, 64),
            lineColor="white",
            fillColor="black",
            autoLog=False,
        )
        expected_border = rect._borderPix.copy()
        dup = copy(rect)
        dup.pos = (40, 30)
        dup.size = (20, 20)
        rect._needVertexUpdate = True
        assert np.allclose(rect._borderPix, expected_border)
