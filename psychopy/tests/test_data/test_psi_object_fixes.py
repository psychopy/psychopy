# -*- coding: utf-8 -*-
"""Regression tests for `psychopy.contrib.psi.PsiObject` prior handling."""
import warnings

import numpy as np
import pytest

from psychopy.contrib.psi import PsiObject


def _make_non_uniform_2d_prior(n_alpha=5, n_beta=3):
    weights = np.arange(1, n_alpha * n_beta + 1, dtype=float).reshape(n_alpha, n_beta)
    return weights / weights.sum()


def test_psi_object_accepts_2d_prior_and_matches_4d_prior():
    prior_2d = _make_non_uniform_2d_prior(5, 3)
    prior_4d = prior_2d.reshape(1, 5, 3, 1)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        psi_2d = PsiObject(
            x=[0.1, 10.0],
            alpha=[1.0, 5.0],
            beta=[1.0, 3.0],
            xPrecision=1.0,
            aPrecision=1.0,
            bPrecision=1.0,
            delta=0.01,
            prior=prior_2d,
        )
        psi_4d = PsiObject(
            x=[0.1, 10.0],
            alpha=[1.0, 5.0],
            beta=[1.0, 3.0],
            xPrecision=1.0,
            aPrecision=1.0,
            bPrecision=1.0,
            delta=0.01,
            prior=prior_4d,
        )

    assert caught == []
    assert psi_2d._probLambda.shape == (1, 5, 3, 1)
    assert np.allclose(psi_2d._probLambda, prior_4d)
    assert np.allclose(psi_2d._probLambda, psi_4d._probLambda)

    for response in (None, 1, 0):
        psi_2d.update(response)
        psi_4d.update(response)

    assert psi_2d.nextIntensityIndex == psi_4d.nextIntensityIndex
    assert psi_2d.nextIntensity == pytest.approx(psi_4d.nextIntensity)
    assert np.allclose(psi_2d.estimateLambda(), psi_4d.estimateLambda())


def test_psi_object_accepts_2d_list_prior():
    prior_2d = _make_non_uniform_2d_prior(5, 3)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        psi = PsiObject(
            x=[0.1, 10.0],
            alpha=[1.0, 5.0],
            beta=[1.0, 3.0],
            xPrecision=1.0,
            aPrecision=1.0,
            bPrecision=1.0,
            delta=0.01,
            prior=prior_2d.tolist(),
        )

    assert caught == []
    assert psi._probLambda.shape == (1, 5, 3, 1)
    assert np.allclose(psi._probLambda, prior_2d.reshape(1, 5, 3, 1))


@pytest.mark.parametrize(
    "bad_prior",
    [
        np.ones((2, 2)) / 4.0,
        np.ones((1, 2, 2, 1)) / 4.0,
        np.ones((15,)) / 15.0,
        np.ones((1, 5, 3)) / 15.0,
    ],
)
def test_psi_object_incompatible_prior_warns_and_falls_back_to_uniform(bad_prior):
    with pytest.warns(UserWarning, match="Prior has incompatible dimensions"):
        psi = PsiObject(
            x=[0.1, 10.0],
            alpha=[1.0, 5.0],
            beta=[1.0, 3.0],
            xPrecision=1.0,
            aPrecision=1.0,
            bPrecision=1.0,
            delta=0.01,
            prior=bad_prior,
        )

    assert psi._probLambda.shape == (1, 5, 3, 1)
    assert np.allclose(psi._probLambda, 1.0 / 15.0)
    psi.update(None)
    assert np.isfinite(psi.nextIntensity)


def test_psi_object_none_prior_uses_uniform_without_warning():
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        psi = PsiObject(
            x=[0.1, 10.0],
            alpha=[1.0, 5.0],
            beta=[1.0, 3.0],
            xPrecision=1.0,
            aPrecision=1.0,
            bPrecision=1.0,
            delta=0.01,
            prior=None,
        )

    assert caught == []
    assert psi._probLambda.shape == (1, 5, 3, 1)
    assert np.allclose(psi._probLambda, 1.0 / 15.0)


def test_psi_object_saved_posterior_roundtrip_4d_and_2d(tmp_path):
    psi = PsiObject(
        x=[0.1, 10.0],
        alpha=[1.0, 5.0],
        beta=[1.0, 3.0],
        xPrecision=1.0,
        aPrecision=1.0,
        bPrecision=1.0,
        delta=0.01,
    )
    psi.update(None)
    psi.update(1)

    posterior_file = tmp_path / "posterior.npy"
    psi.savePosterior(str(posterior_file))
    saved = np.load(posterior_file)

    psi_from_4d = PsiObject(
        x=[0.1, 10.0],
        alpha=[1.0, 5.0],
        beta=[1.0, 3.0],
        xPrecision=1.0,
        aPrecision=1.0,
        bPrecision=1.0,
        delta=0.01,
        prior=saved,
    )
    psi_from_2d = PsiObject(
        x=[0.1, 10.0],
        alpha=[1.0, 5.0],
        beta=[1.0, 3.0],
        xPrecision=1.0,
        aPrecision=1.0,
        bPrecision=1.0,
        delta=0.01,
        prior=saved.reshape(5, 3),
    )

    assert np.allclose(psi_from_4d._probLambda, saved)
    assert np.allclose(psi_from_2d._probLambda, saved)
