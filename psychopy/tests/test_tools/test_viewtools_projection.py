# -*- coding: utf-8 -*-
"""Tests for psychopy.tools.viewtools.generalizedPerspectiveProjection."""

import numpy as np
import pytest

from psychopy.tools.viewtools import generalizedPerspectiveProjection


@pytest.mark.viewtools
def test_generalizedPerspectiveProjection_defaults_and_docstring_example():
    posBottomLeft = [-1.5, -0.75, -18.0]
    posBottomRight = [1.5, -0.75, -18.0]
    posTopLeft = [-1.5, 0.75, -18.0]
    posLeftEye = [-1.25, 0.0, 0.0]
    posRightEye = [1.25, 0.0, 0.0]

    leftProj, leftView = generalizedPerspectiveProjection(
        posBottomLeft, posBottomRight, posTopLeft, posLeftEye
    )
    rightProj, rightView = generalizedPerspectiveProjection(
        posBottomLeft, posBottomRight, posTopLeft, posRightEye
    )

    for mat in (leftProj, leftView, rightProj, rightView):
        assert mat.shape == (4, 4)
        assert np.all(np.isfinite(mat))

    # Left and right eye projections are symmetric about x=0
    assert not np.allclose(leftProj, rightProj)
    assert np.isclose(leftProj[0, 2], -rightProj[0, 2])


@pytest.mark.viewtools
@pytest.mark.parametrize("near_clip, far_clip", [
    (0.01, 100.0),
    (1, 100),
    (np.float64(0.01), np.float64(100.0)),
    (np.array([0.01]), np.array([100.0])),
])
def test_generalizedPerspectiveProjection_clip_types(near_clip, far_clip):
    posBottomLeft = [-0.5, -0.25, -1.0]
    posBottomRight = [0.5, -0.25, -1.0]
    posTopLeft = [-0.5, 0.25, -1.0]
    eyePos = [0.0, 0.0, 0.0]

    proj, view = generalizedPerspectiveProjection(
        posBottomLeft,
        posBottomRight,
        posTopLeft,
        eyePos,
        nearClip=near_clip,
        farClip=far_clip,
    )

    assert proj.shape == (4, 4)
    assert view.shape == (4, 4)
    assert np.all(np.isfinite(proj))
    assert np.all(np.isfinite(view))


@pytest.mark.viewtools
def test_generalizedPerspectiveProjection_float_matches_ndarray_clip():
    posBottomLeft = [-0.5, -0.25, -1.0]
    posBottomRight = [0.5, -0.25, -1.0]
    posTopLeft = [-0.5, 0.25, -1.0]
    eyePos = [0.05, 0.02, 0.0]

    proj_float, view_float = generalizedPerspectiveProjection(
        posBottomLeft,
        posBottomRight,
        posTopLeft,
        eyePos,
        nearClip=0.05,
        farClip=50.0,
    )
    proj_arr, view_arr = generalizedPerspectiveProjection(
        posBottomLeft,
        posBottomRight,
        posTopLeft,
        eyePos,
        nearClip=np.array([0.05]),
        farClip=np.array([50.0]),
    )
    proj_int, view_int = generalizedPerspectiveProjection(
        posBottomLeft,
        posBottomRight,
        posTopLeft,
        eyePos,
        nearClip=1,
        farClip=50,
    )
    proj_int_arr, view_int_arr = generalizedPerspectiveProjection(
        posBottomLeft,
        posBottomRight,
        posTopLeft,
        eyePos,
        nearClip=np.array([1.0]),
        farClip=np.array([50.0]),
    )

    assert np.allclose(proj_float, proj_arr)
    assert np.allclose(view_float, view_arr)
    assert np.allclose(proj_int, proj_int_arr)
    assert np.allclose(view_int, view_int_arr)


if __name__ == "__main__":
    pytest.main()
