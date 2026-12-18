import numpy as np
import pytest

from psychopy.visual import filters


def test_mask_matrix_forwards_center():
    matrix = np.ones((32, 32), dtype=float)
    center = (0.5, -0.3)

    shifted = filters.maskMatrix(matrix, shape='circle', radius=0.4, center=center)
    expected = filters.makeMask(32, shape='circle', radius=0.4, center=center, range=[0, 1])
    centered = filters.maskMatrix(matrix, shape='circle', radius=0.4, center=(0.0, 0.0))

    assert np.array_equal(shifted, expected)
    assert not np.array_equal(shifted, centered)


def test_mask_matrix_forwards_center_for_gauss():
    matrix = np.ones((32, 32), dtype=float)
    center = (-0.4, 0.25)

    shifted = filters.maskMatrix(matrix, shape='gauss', radius=0.6, center=center)
    expected = filters.makeMask(32, shape='gauss', radius=0.6, center=center, range=[0, 1])

    assert np.allclose(shifted, expected)


@pytest.mark.parametrize('res', [5, 17, 61, 64, 100, 127])
@pytest.mark.parametrize('cycles', [1.0, 2.5, 3.0])
def test_make_grating_exact_shape(res, cycles):
    grating = filters.makeGrating(res=res, cycles=cycles, gratType='sin')
    assert grating.shape == (res, res)
    assert np.all(np.isfinite(grating))


@pytest.mark.parametrize('grat_type', ['sin', 'sqr', 'ramp', 'sinXsin'])
def test_make_grating_zero_cycles_does_not_divide_by_zero(grat_type):
    grating = filters.makeGrating(res=16, cycles=0.0, phase=0.0, gratType=grat_type)
    assert grating.shape == (16, 16)
    assert np.all(np.isfinite(grating))


def test_make_grating_zero_cycles_phase_offset():
    grating = filters.makeGrating(res=8, cycles=0.0, phase=90.0, gratType='sin', contr=0.5)
    assert grating.shape == (8, 8)
    assert np.allclose(grating, 0.5)


def test_make_mask_raised_cosine_zero_fringe_width():
    mask = filters.makeMask(16, shape='raisedCosine', radius=1.0, fringeWidth=0.0, range=(0, 1))
    assert mask.shape == (16, 16)
    assert np.all(np.isfinite(mask))
    assert np.all((mask >= 0.0) & (mask <= 1.0))


def test_make_mask_raised_cosine_empty_fringe_band():
    mask = filters.makeMask(4, shape='raisedCosine', radius=0.1, fringeWidth=0.1, range=(-1, 1))
    assert mask.shape == (4, 4)
    assert np.all(np.isfinite(mask))
    assert np.all((mask >= -1.0) & (mask <= 1.0))


def test_make_mask_raised_cosine_calls_radial_matrix_once(monkeypatch):
    calls = []
    real_make_radial = filters.makeRadialMatrix

    def tracked_make_radial(*args, **kwargs):
        calls.append((args, kwargs))
        return real_make_radial(*args, **kwargs)

    monkeypatch.setattr(filters, 'makeRadialMatrix', tracked_make_radial)
    mask = filters.makeMask(32, shape='raisedCosine', radius=1.0, fringeWidth=0.2, range=(0, 1))

    assert len(calls) == 1
    assert mask.shape == (32, 32)
    assert np.all(np.isfinite(mask))
    assert np.any((mask > 0.0) & (mask < 1.0))


@pytest.mark.parametrize('scalar_radius', [np.float64(0.5), np.float32(1.0), np.int64(2)])
def test_make_radial_matrix_accepts_numpy_scalar_radius(scalar_radius):
    actual = filters.makeRadialMatrix(16, center=(0.1, -0.2), radius=scalar_radius)
    expected = filters.makeRadialMatrix(16, center=(0.1, -0.2), radius=float(scalar_radius))
    assert np.allclose(actual, expected)


@pytest.mark.parametrize('bad_n', [0, -1, -5, True, False, 1.5])
def test_butter2d_lp_rejects_invalid_order(bad_n):
    with pytest.raises(ValueError, match='n must be an integer >= 1'):
        filters.butter2d_lp((16, 16), cutoff=0.2, n=bad_n)


def test_butter2d_lp_valid_orders():
    for order in (1, 3):
        filt = filters.butter2d_lp((16, 16), cutoff=0.25, n=order)
        assert filt.shape == (16, 16)
        assert np.all(np.isfinite(filt))
        assert np.all((filt >= 0.0) & (filt <= 1.0))
