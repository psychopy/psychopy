import numpy as np
import pytest

from psychopy.tools import viewtools as vt


def test_project_frustum_to_plane_preserves_top_and_bottom_y_order():
    """projectFrustumToPlane should unpack (left, right, bottom, top) so top has +y, bottom -y."""
    # Asymmetric frustum: left=-0.2, right=0.3, bottom=-0.1, top=0.4, near=0.5, far=10.0
    frustum = (-0.2, 0.3, -0.1, 0.4, 0.5, 10.0)
    plane_dist = 1.0  # scale factor = plane_dist / near = 2.0

    corners = vt.projectFrustumToPlane(frustum, plane_dist)
    top_left, bottom_left, bottom_right, top_right = corners

    expected = np.array([
        [-0.4, 0.8, -1.0],   # top-left: (l, t, -d)
        [-0.4, -0.2, -1.0],  # bottom-left: (l, b, -d)
        [0.6, -0.2, -1.0],   # bottom-right: (r, b, -d)
        [0.6, 0.8, -1.0],    # top-right: (r, t, -d)
    ])
    assert np.allclose(corners, expected)
    assert top_left[1] > bottom_left[1]
    assert top_right[1] > bottom_right[1]


def test_project_frustum_to_plane_symmetric_frustum_signs():
    """Symmetric computeFrustum should project top corners to +h/2 and bottom corners to -h/2."""
    frustum = vt.computeFrustum(
        scrWidth=0.6, scrAspect=1.5, scrDist=1.0, nearClip=0.1, farClip=10.0
    )
    top_left, bottom_left, bottom_right, top_right = vt.projectFrustumToPlane(frustum, 1.0)

    assert top_left[0] == pytest.approx(-0.3)
    assert top_left[1] == pytest.approx(0.2)
    assert bottom_left[0] == pytest.approx(-0.3)
    assert bottom_left[1] == pytest.approx(-0.2)
    assert bottom_right[0] == pytest.approx(0.3)
    assert bottom_right[1] == pytest.approx(-0.2)
    assert top_right[0] == pytest.approx(0.3)
    assert top_right[1] == pytest.approx(0.2)


def test_project_frustum_dimensions_with_bottom_top_order():
    """projectFrustum should return (width, height) consistent with (left, right, bottom, top)."""
    frustum = (-0.2, 0.3, -0.1, 0.4, 0.5, 10.0)
    dims = vt.projectFrustum(frustum, dist=1.0)
    assert np.allclose(dims, [1.0, 1.0])


def test_view_matrix_uses_out_dtype_when_out_provided(monkeypatch):
    """viewMatrix(..., out=arr) should infer computation dtype from out.dtype, ignoring dtype."""
    observed_dtypes = []
    real_look_at = vt.lookAt

    def _spy_look_at(eyePos, centerPos, upVec=(0., 1., 0.), out=None, dtype=None):
        observed_dtypes.append(dtype)
        return real_look_at(eyePos, centerPos, upVec=upVec, out=out, dtype=dtype)

    monkeypatch.setattr(vt, "lookAt", _spy_look_at)

    out32 = np.zeros((4, 4), dtype=np.float32)
    res = vt.viewMatrix([1.0, 2.0, 3.0], out=out32)
    assert res is out32
    assert res.dtype == np.float32
    assert observed_dtypes[-1] is np.float32

    # Even if a different dtype argument is passed, out.dtype must take precedence.
    res2 = vt.viewMatrix([1.0, 2.0, 3.0], out=out32, dtype=np.float64)
    assert res2 is out32
    assert observed_dtypes[-1] is np.float32


def test_point_to_ndc_singularity_only_clamps_w_component():
    """pointToNdc should clamp only w (column 3) at w ~ 0 without overwriting x, y, z."""
    V = np.eye(4, dtype=np.float64)
    P = vt.perspectiveProjectionMatrix(-1.0, 1.0, -1.0, 1.0, nearClip=1.0, farClip=10.0)
    eps = np.finfo(np.float64).eps

    # Point at the eye (0, 0, 0) has clip coords [0, 0, P[2, 3], 0].
    # Clamping only w keeps x == 0 and y == 0 instead of turning them into [1, 1, 1].
    ndc_origin = vt.pointToNdc([0.0, 0.0, 0.0], V, P)
    assert ndc_origin[0] == pytest.approx(0.0)
    assert ndc_origin[1] == pytest.approx(0.0)
    assert ndc_origin[2] == pytest.approx(P[2, 3] / eps)

    # Off-axis singular point (0.5, -0.25, 0.0) preserves signs and x/y ratio in NDC,
    # while a regular point in the same batch projects normally.
    pts = np.array([
        [0.0, 0.0, -2.0],
        [0.5, -0.25, 0.0],
    ], dtype=np.float64)
    ndc_batch = vt.pointToNdc(pts, V, P)
    assert np.allclose(ndc_batch[0, :2], [0.0, 0.0])
    assert ndc_batch[1, 0] > 1.0
    assert ndc_batch[1, 1] < -1.0
    assert ndc_batch[1, 0] / ndc_batch[1, 1] == pytest.approx(-2.0)
    assert ndc_batch[1, 2] < -1.0
