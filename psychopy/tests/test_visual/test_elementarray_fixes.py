from types import SimpleNamespace

import numpy as np

from psychopy import logging
from psychopy.tools.attributetools import attributeSetter
from psychopy.visual.elementarray import ElementArrayStim


def _make_stub_stim(n_elements=3, units='pix'):
    """Build a minimal headless ElementArrayStim for unit testing."""
    win = SimpleNamespace(
        size=np.array([800, 600]),
        units=units,
        pixScaleFactor=1.0,
        autoLog=False,
        winType='pyglet',
        _haveShaders=True,
    )
    stim = object.__new__(ElementArrayStim)
    stim.win = win
    stim.__dict__['name'] = 'test_elem_array'
    stim.__dict__['autoLog'] = False
    stim.__dict__['units'] = units
    stim.__dict__['nElements'] = n_elements
    stim.__dict__['fieldPos'] = np.array([0.0, 0.0])
    stim.__dict__['fieldSize'] = np.array([100.0, 100.0])
    stim.__dict__['fieldShape'] = 'sqr'
    stim.__dict__['fieldDepth'] = 0.0
    stim.__dict__['depths'] = np.zeros(n_elements, dtype=float)
    stim.__dict__['depth'] = np.zeros(n_elements, dtype=float)
    stim.__dict__['xys'] = np.zeros((n_elements, 2), dtype=float)
    stim.__dict__['sizes'] = np.full((n_elements, 2), 10.0, dtype=float)
    stim.__dict__['oris'] = np.zeros(n_elements, dtype=float)
    stim.__dict__['_needVertexUpdate'] = True
    stim.__dict__['_needColorUpdate'] = True
    stim.__dict__['_needTexCoordUpdate'] = True
    stim.__dict__['texRes'] = 48
    stim.__dict__['maskParams'] = None
    stim._texID = 1
    stim._maskID = 2
    stim._createTexture = lambda *args, **kwargs: None
    stim.clearTextures = lambda: None
    return stim


def test_make_nx1_flattens_column_vector():
    stim = _make_stub_stim(n_elements=3)
    col = np.array([[10.0], [20.0], [30.0]])
    result = stim._makeNx1(col)
    assert result.shape == (3,)
    assert np.allclose(result, [10.0, 20.0, 30.0])


def test_make_nx1_flattens_single_element_column():
    stim = _make_stub_stim(n_elements=1)
    result = stim._makeNx1(np.array([[45.0]]))
    assert result.shape == (1,)
    assert np.allclose(result, [45.0])


def test_update_vertices_handles_nx1_oris_without_nxn_broadcast():
    stim_col = _make_stub_stim(n_elements=3)
    stim_col.oris = np.array([[0.0], [45.0], [90.0]])
    stim_col._updateVertices()

    stim_1d = _make_stub_stim(n_elements=3)
    stim_1d.oris = np.array([0.0, 45.0, 90.0])
    stim_1d._updateVertices()

    assert stim_col.verticesPix.shape == (3, 4, 3)
    assert np.allclose(stim_col.verticesPix, stim_1d.verticesPix)


def test_update_vertices_repeats_per_element_depths_by_four():
    stim = _make_stub_stim(n_elements=3)
    stim.__dict__['fieldDepth'] = 10.0
    stim.__dict__['depths'] = [1.0, 2.0, 3.0]

    stim._updateVertices()

    assert stim.verticesPix.shape == (3, 4, 3)
    for idx, expected_z in enumerate([11.0, 12.0, 13.0]):
        assert np.allclose(stim.verticesPix[idx, :, 2], expected_z)


def test_depth_and_depths_setters_stay_synchronized_and_update_vertices():
    stim = _make_stub_stim(n_elements=3)
    stim.__dict__['fieldDepth'] = 5.0

    stim.depth = np.array([[1.0], [2.0], [3.0]])
    assert stim.depth.shape == (3,)
    assert stim.depths.shape == (3,)
    assert np.allclose(stim.depth, [1.0, 2.0, 3.0])
    assert np.allclose(stim.depths, [1.0, 2.0, 3.0])
    assert np.allclose(stim.verticesPix[:, :, 2], [[6.0] * 4, [7.0] * 4, [8.0] * 4])

    stim.depths = [4.0, 5.0, 6.0]
    assert stim.depths.shape == (3,)
    assert stim.depth.shape == (3,)
    assert np.allclose(stim.depths, [4.0, 5.0, 6.0])
    assert np.allclose(stim.depth, [4.0, 5.0, 6.0])
    assert np.allclose(stim.verticesPix[:, :, 2], [[9.0] * 4, [10.0] * 4, [11.0] * 4])

    stim.depths = 2.5
    assert np.allclose(stim.depths, [2.5, 2.5, 2.5])
    assert np.allclose(stim.depth, [2.5, 2.5, 2.5])
    assert np.allclose(stim.verticesPix[:, :, 2], 7.5)


def test_set_rgbs_passes_rgb_colorspace_and_operation(monkeypatch):
    stim = _make_stub_stim(n_elements=2)
    stim.colorSpace = 'rgb255'

    errors = []
    monkeypatch.setattr(logging, 'error', lambda msg, *a, **kw: errors.append(msg))

    stim.setRgbs((1.0, -1.0, -1.0))
    assert stim.colorSpace == 'rgb'
    assert np.allclose(stim._colors.rgb1, [1.0, 0.0, 0.0])
    assert errors == []

    recorded = {}

    def spy_set_colors(colors, colorSpace=None, operation='', log=None):
        recorded['colors'] = colors
        recorded['colorSpace'] = colorSpace
        recorded['operation'] = operation

    monkeypatch.setattr(stim, 'setColors', spy_set_colors)
    stim.setRgbs((0.0, 1.0, -1.0), operation='+')
    assert recorded == {
        'colors': (0.0, 1.0, -1.0),
        'colorSpace': 'rgb',
        'operation': '+',
    }


def test_set_colors_preserves_existing_colorspace_when_omitted(monkeypatch):
    stim = _make_stub_stim(n_elements=2)
    stim.colorSpace = 'rgb255'

    errors = []
    monkeypatch.setattr(logging, 'error', lambda msg, *a, **kw: errors.append(msg))

    stim.setColors((255, 0, 128))
    assert stim.colorSpace == 'rgb255'
    assert np.allclose(stim.colors, [255, 0, 128])
    assert errors == []

    stim.setColors((1.0, -1.0, -1.0), colorSpace='rgb')
    assert stim.colorSpace == 'rgb'
    assert np.allclose(stim.colors, [1.0, -1.0, -1.0])


def test_element_tex_and_element_mask_store_values_not_descriptors():
    stim = _make_stub_stim(n_elements=2)

    stim.elementTex = 'sqr'
    assert not isinstance(stim.elementTex, attributeSetter)
    assert stim.elementTex == 'sqr'
    assert stim.tex == 'sqr'

    stim.setTex('sin', log=False)
    assert stim.elementTex == 'sin'
    assert stim.tex == 'sin'

    stim.elementMask = 'circle'
    assert not isinstance(stim.elementMask, attributeSetter)
    assert stim.elementMask == 'circle'
    assert stim.mask == 'circle'

    stim.setMask('gauss', log=False)
    assert stim.elementMask == 'gauss'
    assert stim.mask == 'gauss'
