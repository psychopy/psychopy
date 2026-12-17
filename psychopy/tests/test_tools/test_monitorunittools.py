"""Tests for psychopy.tools.monitorunittools"""

import numpy as np
import pandas as pd
import pytest

from psychopy import monitors
from psychopy.tools import monitorunittools as mut


@pytest.fixture
def mon():
    """A 53 cm wide 1920 px monitor at 57 cm"""
    m = monitors.Monitor("testCorrectFlat", width=53, distance=57)
    m.setSizePix((1920, 1080))
    return m


def _grid():
    """Positions in degrees in all four quadrants and on both axes"""
    return np.array([[x, y] for x in np.linspace(-40, 40, 9) for y in np.linspace(-30, 30, 7)])


def test_cm2deg_inverts_deg2cm_with_correctFlat(mon):
    deg = _grid()
    cm = mut.deg2cm(deg, mon, correctFlat=True)
    np.testing.assert_allclose(mut.cm2deg(cm, mon, correctFlat=True), deg, atol=1e-9)


def test_pix2deg_inverts_deg2pix_with_correctFlat(mon):
    deg = _grid()
    pix = mut.deg2pix(deg, mon, correctFlat=True)
    np.testing.assert_allclose(mut.pix2deg(pix, mon, correctFlat=True), deg, atol=1e-9)


def test_pix2deg_single_position_with_correctFlat(mon):
    pix = mut.deg2pix(np.array([10.0, 10.0]), mon, correctFlat=True)
    np.testing.assert_allclose(mut.pix2deg(pix, mon, correctFlat=True), [10.0, 10.0], atol=1e-9)


def test_cm2deg_other_shapes_stay_per_axis(mon):
    expected = np.degrees(np.arctan(5.0 / 57))
    assert mut.cm2deg(5.0, mon, correctFlat=True) == pytest.approx(expected)
    np.testing.assert_allclose(mut.cm2deg(np.array([5.0, 5.0, 5.0]), mon, correctFlat=True), [expected] * 3)
    series = mut.cm2deg(pd.Series([5.0, 5.0, 5.0]), mon, correctFlat=True)
    assert isinstance(series, pd.Series)
    np.testing.assert_allclose(series, [expected] * 3)
