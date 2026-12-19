import warnings

import numpy as np
import pytest

from psychopy.tools import arraytools as at


def test_create_lum_pattern_gauss_default_mask_params():
    """createLumPattern('gauss', res) should keep default sd=3 when maskParams is None."""
    arr = at.createLumPattern("gauss", 32)
    explicit = at.createLumPattern("gauss", 32, maskParams={"sd": 3})

    assert arr.shape == (32, 32)
    assert np.allclose(arr, explicit)
    # Center of the Gaussian is bright (+1) and corners fall off toward -1.
    assert arr[16, 16] == pytest.approx(1.0)
    assert arr[0, 0] < arr[16, 16]


def test_create_lum_pattern_raised_cos_default_mask_params():
    """createLumPattern('raisedCos', res) should keep default fringeWidth when maskParams=None."""
    arr = at.createLumPattern("raisedCos", 32)
    explicit = at.createLumPattern("raisedCos", 32, maskParams={"fringeWidth": 0.2})

    assert arr.shape == (32, 32)
    assert np.allclose(arr, explicit)
    assert arr[16, 16] == pytest.approx(1.0)
    assert arr[0, 0] == pytest.approx(-1.0)


def test_create_lum_pattern_rad_ramp_radial_gradient_and_corner_clipping():
    """createLumPattern('radRamp', res) should ramp from +1 at center to -1 at and outside r=1."""
    res = 32
    arr = at.createLumPattern("radRamp", res)

    yy, xx = np.mgrid[0:res, 0:res]
    rad = np.sqrt((1.0 - 2.0 / res * xx) ** 2 + (1.0 - 2.0 / res * yy) ** 2)

    assert arr.shape == (res, res)
    # Center (r=0) should be +1, not clipped to -1.
    assert arr[res // 2, res // 2] == pytest.approx(1.0)
    # Inside and on the unit circle, intensity follows 1 - 2 * r.
    inside = rad <= 1.0
    assert np.allclose(arr[inside], 1.0 - 2.0 * rad[inside])
    # Outside the unit circle (corners), intensity is clipped to -1.
    outside = rad > 1.0
    assert np.any(outside)
    assert np.all(arr[outside] == -1.0)


def test_snapto_single_element_avoids_zero_division_and_preserves_shape():
    """snapto() should handle 1-element and scalar inputs without 0/0 NaN IndexError."""
    points = [0.0, 0.5, 1.0]

    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        snapped_1d = at.snapto([0.7], points)
        snapped_scalar = at.snapto(0.9, points)
        snapped_2d = at.snapto([[0.2]], points)

    assert snapped_1d.shape == (1,)
    assert np.allclose(snapped_1d, [0.5])

    assert snapped_scalar.shape == ()
    assert float(snapped_scalar) == pytest.approx(1.0)

    assert snapped_2d.shape == (1, 1)
    assert np.allclose(snapped_2d, [[0.0]])


def test_snapto_unsorted_and_2d_values_use_element_ranks():
    """snapto() should map unsorted 1D and 2D values by element rank rather than inverse sort."""
    snapped_1d = at.snapto([30.0, 10.0, 20.0], [10.0, 20.0, 30.0])
    assert snapped_1d.shape == (3,)
    assert np.allclose(snapped_1d, [30.0, 10.0, 20.0])

    snapped_2d = at.snapto([[30.0, 10.0], [20.0, 40.0]], [40.0, 10.0, 30.0, 20.0])
    assert snapped_2d.shape == (2, 2)
    assert np.allclose(snapped_2d, [[30.0, 10.0], [20.0, 40.0]])


def test_snapto_empty_inputs_and_slider_distribution():
    """snapto() should handle empty values/points cleanly and preserve Slider label layout."""
    empty = at.snapto(np.empty((0, 2)), [1.0, 2.0])
    assert empty.shape == (0, 2)

    with pytest.raises(ValueError):
        at.snapto([1.0], [])

    # Preserve Slider's rank-order distribution across clustered ticks.
    clustered_ticks = np.array([-0.25, -0.1944, -0.1389, 0.1944, 0.25])
    even_labels = np.linspace(-0.25, 0.25, num=5)
    assert np.allclose(at.snapto(even_labels, clustered_ticks), clustered_ticks)

    more_ticks = np.array([-0.25, 0.0833, 0.1389, 0.1944, 0.25])
    four_labels = np.linspace(-0.25, 0.25, num=4)
    assert np.allclose(at.snapto(four_labels, more_ticks), [-0.25, 0.0833, 0.1944, 0.25])
