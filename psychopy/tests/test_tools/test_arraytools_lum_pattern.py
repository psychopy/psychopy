# -*- coding: utf-8 -*-
"""Tests for psychopy.tools.arraytools.createLumPattern mask parameter defaults."""

import numpy as np
import pytest

from psychopy.tools.arraytools import createLumPattern


class TestCreateLumPatternMaskParams:
    def test_gauss_default_mask_params_none(self):
        res = 64
        default_omitted = createLumPattern('gauss', res)
        default_none = createLumPattern('gauss', res, maskParams=None)
        default_empty = createLumPattern('gauss', res, maskParams={})
        explicit_sd3 = createLumPattern('gauss', res, maskParams={'sd': 3})

        assert default_omitted.shape == (res, res)
        assert np.allclose(default_omitted, default_none)
        assert np.allclose(default_omitted, default_empty)
        assert np.allclose(default_omitted, explicit_sd3)

    def test_raised_cos_default_mask_params_none(self):
        res = 64
        default_omitted = createLumPattern('raisedCos', res)
        default_none = createLumPattern('raisedCos', res, maskParams=None)
        default_empty = createLumPattern('raisedCos', res, maskParams={})
        explicit_default = createLumPattern(
            'raisedCos', res, maskParams={'fringeWidth': 0.2}
        )

        assert default_omitted.shape == (res, res)
        assert np.allclose(default_omitted, default_none)
        assert np.allclose(default_omitted, default_empty)
        assert np.allclose(default_omitted, explicit_default)
        assert default_omitted.min() >= -1.0
        assert default_omitted.max() <= 1.0

    @pytest.mark.parametrize('sd', [0.5, 1.0, 3.0, 5.0])
    def test_gauss_explicit_sd_formula(self, sd):
        res = 64
        yy, xx = np.mgrid[0:res, 0:res]
        xx = 1.0 - 2.0 / res * xx
        yy = 1.0 - 2.0 / res * yy
        rad = np.sqrt(xx ** 2 + yy ** 2)
        expected = np.exp(-(rad ** 2.0) / (2.0 * (1.0 / sd) ** 2.0)) * 2.0 - 1.0

        actual = createLumPattern('gauss', res, maskParams={'sd': sd})

        assert actual.shape == (res, res)
        assert np.allclose(actual, expected)

    def test_gauss_larger_sd_is_narrower(self):
        res = 64
        wide = createLumPattern('gauss', res, maskParams={'sd': 1.0})
        narrow = createLumPattern('gauss', res, maskParams={'sd': 3.0})

        # Center (rad == 0) peaks at +1 for both; edge (rad == 1) falls off faster for larger sd
        center = res // 2
        assert np.isclose(wide[center, center], 1.0)
        assert np.isclose(narrow[center, center], 1.0)
        assert narrow[center, 0] < wide[center, 0]

    @pytest.mark.parametrize('bad_mask_params', [3, 0.5, 'sd', [3]])
    def test_invalid_mask_params_type_raises_type_error(self, bad_mask_params):
        with pytest.raises(TypeError):
            createLumPattern('gauss', 32, maskParams=bad_mask_params)
