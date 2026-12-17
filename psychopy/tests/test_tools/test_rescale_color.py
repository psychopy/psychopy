# -*- coding: utf-8 -*-
"""Tests for psychopy.tools.colorspacetools.rescaleColor."""

import numpy as np
import pytest

from psychopy.tools.colorspacetools import rescaleColor


@pytest.mark.colorspacetools
@pytest.mark.parametrize("rgb_in", [
    [-1, 0, 1],
    (-1, 0, 1),
    np.array([-1.0, 0.0, 1.0]),
])
@pytest.mark.parametrize("convert_to", ["unsigned", "opengl"])
def test_rescaleColor_to_unsigned_and_opengl(rgb_in, convert_to):
    out = rescaleColor(rgb_in, convertTo=convert_to)
    assert isinstance(out, np.ndarray)
    assert np.allclose(out, [0.0, 0.5, 1.0])


@pytest.mark.colorspacetools
@pytest.mark.parametrize("rgb_in", [
    [0.0, 0.5, 1.0],
    (0.0, 0.5, 1.0),
    np.array([0.0, 0.5, 1.0]),
])
@pytest.mark.parametrize("convert_to", ["signed", "psychopy"])
def test_rescaleColor_to_signed_and_psychopy(rgb_in, convert_to):
    out = rescaleColor(rgb_in, convertTo=convert_to)
    assert isinstance(out, np.ndarray)
    assert np.allclose(out, [-1.0, 0.0, 1.0])


@pytest.mark.colorspacetools
@pytest.mark.parametrize("convert_to", ["signed", "psychopy"])
def test_rescaleColor_clip_signed_and_psychopy(convert_to):
    rgb_in = np.array([-0.5, 0.0, 0.25, 0.5, 1.5])
    unclipped = rescaleColor(rgb_in, convertTo=convert_to, clip=False)
    assert np.allclose(unclipped, [-2.0, -1.0, -0.5, 0.0, 2.0])

    clipped = rescaleColor(rgb_in, convertTo=convert_to, clip=True)
    assert np.allclose(clipped, [-1.0, -1.0, -0.5, 0.0, 1.0])


@pytest.mark.colorspacetools
@pytest.mark.parametrize("convert_to", ["unsigned", "opengl"])
def test_rescaleColor_clip_unsigned_and_opengl(convert_to):
    rgb_in = np.array([-2.0, -1.0, 0.0, 1.0, 2.0])
    unclipped = rescaleColor(rgb_in, convertTo=convert_to, clip=False)
    assert np.allclose(unclipped, [-0.5, 0.0, 0.5, 1.0, 1.5])

    clipped = rescaleColor(rgb_in, convertTo=convert_to, clip=True)
    assert np.allclose(clipped, [0.0, 0.0, 0.5, 1.0, 1.0])


@pytest.mark.colorspacetools
def test_rescaleColor_multidimensional_list():
    rgb_in = [[0.0, 0.5, 1.0], [1.0, 0.25, 0.0]]
    out = rescaleColor(rgb_in, convertTo="psychopy", clip=True)
    assert out.shape == (2, 3)
    assert np.allclose(out, [[-1.0, 0.0, 1.0], [1.0, -0.5, -1.0]])


@pytest.mark.colorspacetools
def test_rescaleColor_invalid_convertTo():
    with pytest.raises(ValueError):
        rescaleColor([0.0, 0.5, 1.0], convertTo="invalid")


if __name__ == "__main__":
    pytest.main()
