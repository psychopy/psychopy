from types import SimpleNamespace

import numpy as np
import pytest

from psychopy import logging
import psychopy.tools.gltools as gt
from psychopy.visual.stim3d import BlinnPhongMaterial, LightSource, ObjMeshStim


def _make_dummy_win():
    return SimpleNamespace(
        size=np.array([800, 600]),
        units='norm',
        autoLog=False,
    )


def _write_minimal_obj(folder, with_mtllib=True, mtl_text=None):
    lines = []
    if with_mtllib:
        lines.append('mtllib tri.mtl')
    lines.extend([
        'v 0.0 0.0 0.0',
        'v 1.0 0.0 0.0',
        'v 0.0 1.0 0.0',
        'vt 0.0 0.0',
        'vt 1.0 0.0',
        'vt 0.0 1.0',
        'vn 0.0 0.0 1.0',
        'usemtl matA',
        'f 1/1/1 2/2/1 3/3/1',
    ])
    obj_path = folder / 'tri.obj'
    obj_path.write_text('\n'.join(lines) + '\n')
    if with_mtllib:
        if mtl_text is None:
            mtl_text = (
                'newmtl matA\n'
                'Ns 15\n'
                'Ka 0.1 0.2 0.3\n'
                'Kd 1.0 0.0 0.5\n'
                'Ks 0.5 0.5 0.5\n'
            )
        (folder / 'tri.mtl').write_text(mtl_text)
    return obj_path


def test_material_init_respects_colorspace_opacity_and_contrast(monkeypatch):
    win = _make_dummy_win()
    errors = []
    monkeypatch.setattr(logging, 'error', lambda msg, *a, **kw: errors.append(msg))

    mat = BlinnPhongMaterial(
        win,
        diffuseColor=(255, 0, 0),
        specularColor=(0, 255, 0),
        ambientColor=(0, 0, 255),
        emissionColor=(255, 255, 0),
        colorSpace='rgb255',
        opacity=0.4,
        contrast=0.5,
    )

    assert errors == []
    assert mat.colorSpace == 'rgb255'
    assert mat.opacity == pytest.approx(0.4)
    assert mat.contrast == pytest.approx(0.5)
    assert mat.diffuseRGB == pytest.approx([0.75, 0.25, 0.25], abs=1e-5)
    assert mat.specularRGB == pytest.approx([0.25, 0.75, 0.25], abs=1e-5)
    assert mat.ambientRGB == pytest.approx([0.25, 0.25, 0.75], abs=1e-5)
    assert mat.emissionRGB == pytest.approx([0.75, 0.75, 0.25], abs=1e-5)
    assert list(mat._ptrDiffuse) == pytest.approx([0.75, 0.25, 0.25, 0.4], abs=1e-5)


def test_light_source_applies_and_refreshes_contrast_in_place():
    win = _make_dummy_win()
    light = LightSource(
        win,
        diffuseColor=(1.0, -1.0, -1.0),
        specularColor=(-1.0, 1.0, -1.0),
        ambientColor=(-1.0, -1.0, 1.0),
        colorSpace='rgb',
        contrast=0.5,
    )

    diff_buf = light._diffuseRGB
    spec_buf = light._specularRGB
    amb_buf = light._ambientRGB

    assert light.diffuseRGB[:3] == pytest.approx([0.75, 0.25, 0.25], abs=1e-5)
    assert light.specularRGB[:3] == pytest.approx([0.25, 0.75, 0.25], abs=1e-5)
    assert light.ambientRGB[:3] == pytest.approx([0.25, 0.25, 0.75], abs=1e-5)

    light.contrast = 0.0
    assert light._diffuseRGB is diff_buf
    assert light._specularRGB is spec_buf
    assert light._ambientRGB is amb_buf
    assert light.diffuseRGB[:3] == pytest.approx([0.5, 0.5, 0.5], abs=1e-5)
    assert light.specularRGB[:3] == pytest.approx([0.5, 0.5, 0.5], abs=1e-5)
    assert light.ambientRGB[:3] == pytest.approx([0.5, 0.5, 0.5], abs=1e-5)

    light.contrast = 1.0
    assert light.diffuseRGB[:3] == pytest.approx([1.0, 0.0, 0.0], abs=1e-5)
    assert light.specularRGB[:3] == pytest.approx([0.0, 1.0, 0.0], abs=1e-5)
    assert light.ambientRGB[:3] == pytest.approx([0.0, 0.0, 1.0], abs=1e-5)


def test_material_contrast_setter_updates_rgb_and_ctypes_pointers_in_place():
    win = _make_dummy_win()
    mat = BlinnPhongMaterial(
        win,
        diffuseColor=(1.0, -1.0, -1.0),
        specularColor=(-1.0, 1.0, -1.0),
        ambientColor=(-1.0, -1.0, 1.0),
        emissionColor=(1.0, 1.0, -1.0),
        colorSpace='rgb',
        contrast=1.0,
    )

    assert list(mat._ptrDiffuse)[:3] == pytest.approx([1.0, 0.0, 0.0], abs=1e-5)
    assert list(mat._ptrSpecular)[:3] == pytest.approx([0.0, 1.0, 0.0], abs=1e-5)
    assert list(mat._ptrAmbient)[:3] == pytest.approx([0.0, 0.0, 1.0], abs=1e-5)
    assert list(mat._ptrEmission)[:3] == pytest.approx([1.0, 1.0, 0.0], abs=1e-5)

    mat.contrast = 0.5
    assert list(mat._ptrDiffuse)[:3] == pytest.approx([0.75, 0.25, 0.25], abs=1e-5)
    assert list(mat._ptrSpecular)[:3] == pytest.approx([0.25, 0.75, 0.25], abs=1e-5)
    assert list(mat._ptrAmbient)[:3] == pytest.approx([0.25, 0.25, 0.75], abs=1e-5)
    assert list(mat._ptrEmission)[:3] == pytest.approx([0.75, 0.75, 0.25], abs=1e-5)

    mat.contrast = 0.0
    assert list(mat._ptrDiffuse)[:3] == pytest.approx([0.5, 0.5, 0.5], abs=1e-5)
    assert list(mat._ptrSpecular)[:3] == pytest.approx([0.5, 0.5, 0.5], abs=1e-5)
    assert list(mat._ptrAmbient)[:3] == pytest.approx([0.5, 0.5, 0.5], abs=1e-5)
    assert list(mat._ptrEmission)[:3] == pytest.approx([0.5, 0.5, 0.5], abs=1e-5)


def test_obj_mesh_stim_respects_explicit_use_material(tmp_path, monkeypatch):
    win = _make_dummy_win()
    obj_path = _write_minimal_obj(tmp_path, with_mtllib=True)
    custom_mat = BlinnPhongMaterial(win, diffuseColor=(1.0, -1.0, -1.0))

    monkeypatch.setattr(gt, 'createVBO', lambda *args, **kwargs: 'vbo')
    monkeypatch.setattr(gt, 'createVAO', lambda *args, **kwargs: 'vao')

    def fail_load_mtl(self, mtl_file):
        raise AssertionError('_loadMtlLib should not run when useMaterial is given')

    monkeypatch.setattr(ObjMeshStim, '_loadMtlLib', fail_load_mtl)

    stim = ObjMeshStim(win, str(obj_path), useMaterial=custom_mat, loadMtllib=True, autoLog=False)
    assert stim.material is custom_mat


def test_obj_mesh_stim_without_mtllib_does_not_crash(tmp_path, monkeypatch):
    win = _make_dummy_win()
    obj_path = _write_minimal_obj(tmp_path, with_mtllib=False)

    monkeypatch.setattr(gt, 'createVBO', lambda *args, **kwargs: 'vbo')
    monkeypatch.setattr(gt, 'createVAO', lambda *args, **kwargs: 'vao')

    stim = ObjMeshStim(win, str(obj_path), loadMtllib=True, autoLog=False)
    assert stim.material is None


def test_load_mtllib_handles_multiple_spaces_and_tabs(tmp_path, monkeypatch):
    win = _make_dummy_win()
    mtl_text = (
        'newmtl  matA\n'
        'Ns   32.0\n'
        'Ka  0.25   0.50\t0.75\n'
        'Kd\t1.0\t0.5  0.0\n'
        'Ks  0.0  1.0   0.25\n'
    )
    obj_path = _write_minimal_obj(tmp_path, with_mtllib=True, mtl_text=mtl_text)

    monkeypatch.setattr(gt, 'createVBO', lambda *args, **kwargs: 'vbo')
    monkeypatch.setattr(gt, 'createVAO', lambda *args, **kwargs: 'vao')

    stim = ObjMeshStim(win, str(obj_path), loadMtllib=True, autoLog=False)
    assert 'matA' in stim.material
    mat = stim.material['matA']
    assert mat.shininess == pytest.approx(32.0)
    assert mat.ambientRGB == pytest.approx([0.25, 0.50, 0.75], abs=1e-5)
    assert mat.diffuseRGB == pytest.approx([1.0, 0.5, 0.0], abs=1e-5)
    assert mat.specularRGB == pytest.approx([0.0, 1.0, 0.25], abs=1e-5)
