"""Tests for psychopy.tools.coordinatetools"""

import numpy as np

from psychopy.tools.coordinatetools import cart2sph, sph2cart


def test_cart2sph_1d_round_trip():
    el = np.array([10.0, -20.0, 45.0, 0.0])
    az = np.array([30.0, 120.0, -60.0, 0.0])
    r = np.array([1.0, 2.0, 0.5, 3.0])
    x, y, z = sph2cart(el, az, r)
    np.testing.assert_allclose(cart2sph(z, y, x), [el, az, r], atol=1e-12)


def test_cart2sph_scalar():
    x, y, z = sph2cart(10.0, 30.0, 2.0)
    out = cart2sph(z, y, x)
    assert out.shape == (3,)
    np.testing.assert_allclose(out, [10.0, 30.0, 2.0], atol=1e-12)


def test_cart2sph_2d_layout_unchanged():
    x, y, z = np.random.default_rng(0).normal(size=(3, 2, 4))
    out = cart2sph(z, y, x)
    assert out.shape == (2, 4, 3)
    np.testing.assert_allclose(out[..., 0], np.degrees(np.arctan2(z, np.hypot(x, y))))
    np.testing.assert_allclose(out[..., 1], np.degrees(np.arctan2(y, x)))
    np.testing.assert_allclose(out[..., 2], np.sqrt(x**2 + y**2 + z**2))


def test_cart2sph_1d_z_with_scalar_x_and_y():
    z = np.array([1.0, 2.0, 3.0])
    out = cart2sph(z, 0.0, 1.0)
    assert out.shape == (3, 3)
    np.testing.assert_allclose(out[0], np.degrees(np.arctan2(z, 1.0)))
    np.testing.assert_allclose(out[1], 0.0)
    np.testing.assert_allclose(out[2], np.sqrt(1.0 + z**2))
