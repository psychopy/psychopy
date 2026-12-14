#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Tests for automatic XY sampling in ElementArrayStim (issue #1983)."""

import numpy as np
import pytest

from psychopy.visual.elementarray import ElementArrayStim


def _make_stub_stim(n_elements, field_size=(1.0, 1.0), field_shape='circle'):
    """Build a minimal ElementArrayStim instance for testing xys generation."""
    stim = object.__new__(ElementArrayStim)
    stim.__dict__['nElements'] = n_elements
    stim.__dict__['fieldSize'] = np.asarray(field_size, dtype=float)
    stim.__dict__['fieldShape'] = field_shape
    stim.__dict__['_xysAsNone'] = True
    stim.__dict__['_needVertexUpdate'] = False
    stim.clearTextures = lambda: None
    return stim


@pytest.mark.parametrize('n_elements', [0, 1, 2, 5, 25])
def test_circle_xys_always_generates_exact_count(n_elements):
    """Circle fieldShape must always return (nElements, 2) even for low nElements."""
    np.random.seed(0)
    stim = _make_stub_stim(n_elements, field_size=(2.0, 1.0), field_shape='circle')

    iterations = 1000 if n_elements <= 5 else 100
    for _ in range(iterations):
        stim.xys = None
        assert stim.xys.shape == (n_elements, 2)
        assert stim._xysAsNone is True
        assert stim._needVertexUpdate is True
        if n_elements > 0:
            norm_r2 = (stim.xys[:, 0] / 1.0) ** 2 + (stim.xys[:, 1] / 0.5) ** 2
            assert np.all(norm_r2 < 1.0)


def test_circle_xys_uniform_area_distribution():
    """Circle sampling must be uniform in area (E[r^2] == 0.5, zero mean)."""
    np.random.seed(42)
    field_size = np.array([4.0, 2.0])
    stim = _make_stub_stim(50000, field_size=field_size, field_shape='circle')
    stim.xys = None

    assert stim.xys.shape == (50000, 2)
    norm_xy = stim.xys / (field_size / 2.0)
    r2 = norm_xy[:, 0] ** 2 + norm_xy[:, 1] ** 2

    assert np.all(r2 < 1.0)
    assert np.isclose(np.mean(r2), 0.5, atol=0.01)
    assert np.isclose(np.mean(norm_xy[:, 0]), 0.0, atol=0.02)
    assert np.isclose(np.mean(norm_xy[:, 1]), 0.0, atol=0.02)
    # Half of the samples should lie inside radius sqrt(0.5)
    assert np.isclose(np.mean(r2 < 0.5), 0.5, atol=0.015)


def test_field_shape_switch_regenerates_circle_xys():
    """Switching fieldShape to 'circle' when xys=None generates exact nElements."""
    np.random.seed(7)
    stim = _make_stub_stim(3, field_size=(1.0, 1.0), field_shape='sqr')
    stim.xys = None
    assert stim.xys.shape == (3, 2)

    for _ in range(500):
        stim.fieldShape = 'circle'
        assert stim.xys.shape == (3, 2)
        r2 = (stim.xys[:, 0] / 0.5) ** 2 + (stim.xys[:, 1] / 0.5) ** 2
        assert np.all(r2 < 1.0)
