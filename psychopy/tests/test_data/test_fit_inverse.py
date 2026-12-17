#!/usr/bin/env python
# -*- coding: utf-8 -*-

import numpy as np
import pytest
from scipy import special

from psychopy.data.fit import (
    FitCumNormal,
    FitLogistic,
    FitNakaRushton,
    FitWeibull,
)


def _make_data(fit_cls, expected_min):
    if fit_cls is FitWeibull:
        xx = np.linspace(0.05, 1.0, 12)
        yy = expected_min + (1.0 - expected_min) * (1.0 - np.exp(-(xx / 0.3) ** 2.0))
        guess = [0.3, 2.0]
    elif fit_cls is FitLogistic:
        xx = np.linspace(0.0, 1.0, 12)
        yy = expected_min + (1.0 - expected_min) / (1.0 + np.exp((0.4 - xx) * 10.0))
        guess = [0.4, 10.0]
    elif fit_cls is FitCumNormal:
        xx = np.linspace(0.0, 1.0, 12)
        yy = expected_min + (1.0 - expected_min) * (
            (special.erf((xx - 0.4) / (np.sqrt(2.0) * 0.15)) + 1.0) * 0.5
        )
        guess = [0.4, 0.15]
    else:
        raise ValueError(f"Unsupported fit class: {fit_cls}")
    return xx, yy, guess


@pytest.mark.parametrize("fit_cls", [FitWeibull, FitLogistic, FitCumNormal])
def test_inverse_uses_instance_expectedMin(fit_cls):
    xx_a, yy_a, guess_a = _make_data(fit_cls, expected_min=0.0)
    fit_a = fit_cls(xx_a, yy_a, guess=guess_a, display=0, expectedMin=0.0)

    # Fitting another instance with a different expectedMin overwrites the
    # module-level _chance global.
    xx_b, yy_b, guess_b = _make_data(fit_cls, expected_min=0.5)
    fit_b = fit_cls(xx_b, yy_b, guess=guess_b, display=0, expectedMin=0.5)

    # Calling fit_a.inverse immediately (without calling fit_a.eval first)
    # must still use fit_a.expectedMin == 0.0.
    y_query_a = np.array([0.25, 0.5, 0.75])
    x_inv_a = fit_a.inverse(y_query_a)
    assert np.allclose(fit_a.eval(x_inv_a), y_query_a)

    # Also test scalar inverse after fit_b overwrites _chance again.
    fit_b.eval(0.4)
    x_scalar_a = fit_a.inverse(0.6)
    assert np.isclose(fit_a.eval(x_scalar_a), 0.6)

    # And after fit_a.eval sets _chance to 0.0, fit_b.inverse must still use 0.5.
    y_query_b = np.array([0.65, 0.75, 0.9])
    x_inv_b = fit_b.inverse(y_query_b)
    assert np.allclose(fit_b.eval(x_inv_b), y_query_b)


def test_fitNakaRushton_inverse_scalar_and_array():
    xx = np.linspace(0.0, 0.5, 10)
    yy = 0.5 + (1.0 - 0.5) * (xx ** 2.0 / (xx ** 2.0 + 0.2 ** 2.0))
    fit = FitNakaRushton(xx, yy, guess=[0.2, 2.0, 0.5, 1.0], display=0)

    # Array round-trip
    mod_resps = fit.eval(xx)
    inv_arr = fit.inverse(mod_resps)
    assert np.allclose(inv_arr, xx)

    # Array with value below rMin clamps to 0
    inv_clamped_arr = fit.inverse(np.array([0.1, 0.75]))
    assert inv_clamped_arr[0] == 0.0
    assert np.isclose(fit.eval(inv_clamped_arr[1]), 0.75)

    # Scalar in-range round-trip
    inv_scalar = fit.inverse(0.75)
    assert np.isscalar(inv_scalar)
    assert np.isclose(fit.eval(inv_scalar), 0.75)

    # Scalar below rMin clamps to 0
    inv_clamped_scalar = fit.inverse(0.1)
    assert np.isscalar(inv_clamped_scalar)
    assert inv_clamped_scalar == 0.0


if __name__ == '__main__':
    pytest.main()
