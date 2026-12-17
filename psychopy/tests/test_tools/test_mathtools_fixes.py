# -*- coding: utf-8 -*-
"""Regression tests for bug fixes in psychopy.tools.mathtools."""

import numpy as np
import pytest

from psychopy.tools.mathtools import (
    applyMatrix,
    applyQuat,
    distance,
    infrange,
    isAffine,
    isOrthogonal,
    lookAt,
    normalize,
    quatFromAxisAngle,
    slerp,
)


@pytest.mark.mathtools
def test_slerp_shortest_arc_negates_q1():
    """Verify slerp negates q1 when dot(q0, q1) < 0 under shortest=True."""
    axis = np.array([0.0, 0.0, 1.0])
    q0 = quatFromAxisAngle(axis, 10.0, degrees=True)
    # Negated quaternion represents the same 30-degree orientation, dot < 0.
    q1 = -quatFromAxisAngle(axis, 30.0, degrees=True)
    expectedMid = quatFromAxisAngle(axis, 20.0, degrees=True)

    mid = slerp(q0, q1, 0.5, shortest=True)
    assert np.isclose(np.linalg.norm(mid), 1.0)
    assert np.allclose(
        applyQuat(mid, np.array([1.0, 0.0, 0.0])),
        applyQuat(expectedMid, np.array([1.0, 0.0, 0.0])),
    )

    # 2D batch mixing positive and negative dot products
    q0Batch = np.vstack([
        quatFromAxisAngle(axis, 10.0, degrees=True),
        quatFromAxisAngle(axis, 10.0, degrees=True),
    ])
    q1Batch = np.vstack([
        quatFromAxisAngle(axis, 30.0, degrees=True),
        -quatFromAxisAngle(axis, 30.0, degrees=True),
    ])
    out = np.empty_like(q0Batch)
    resBatch = slerp(q0Batch, q1Batch, 0.5, shortest=True, out=out)
    assert resBatch is out
    for row in resBatch:
        assert np.isclose(np.linalg.norm(row), 1.0)
        assert np.allclose(
            applyQuat(row, np.array([1.0, 0.0, 0.0])),
            applyQuat(expectedMid, np.array([1.0, 0.0, 0.0])),
        )

    # shortest=False takes the long arc when dot < 0
    qStart = quatFromAxisAngle(axis, 0.0, degrees=True)
    qEndNeg = -quatFromAxisAngle(axis, 60.0, degrees=True)
    longMid = slerp(qStart, qEndNeg, 0.5, shortest=False)
    expectedLongMid = quatFromAxisAngle(axis, -150.0, degrees=True)
    assert np.isclose(np.linalg.norm(longMid), 1.0)
    assert np.allclose(
        applyQuat(longMid, np.array([1.0, 0.0, 0.0])),
        applyQuat(expectedLongMid, np.array([1.0, 0.0, 0.0])),
    )


@pytest.mark.mathtools
@pytest.mark.parametrize('dtype', [np.float64, np.float32])
def test_slerp_near_parallel_and_antipodal(dtype):
    """Verify slerp returns finite unit quaternions for identical, antipodal,
    and nearly parallel inputs."""
    axis = np.array([0.0, 1.0, 0.0], dtype=dtype)
    q0 = quatFromAxisAngle(axis, 45.0, degrees=True, dtype=dtype)
    qNear = quatFromAxisAngle(axis, 45.0 + 1e-5, degrees=True, dtype=dtype)
    qFar = quatFromAxisAngle(axis, 135.0, degrees=True, dtype=dtype)

    # Identical 1D
    resIdent = slerp(q0, q0.copy(), 0.5, dtype=dtype)
    assert resIdent.dtype == dtype
    assert np.all(np.isfinite(resIdent))
    assert np.allclose(resIdent, q0, atol=1e-5)

    # Antipodal 1D with shortest=True
    resAnti = slerp(q0, -q0, 0.5, shortest=True, dtype=dtype)
    assert resAnti.dtype == dtype
    assert np.all(np.isfinite(resAnti))
    assert np.allclose(resAnti, q0, atol=1e-5)

    # Nearly parallel 1D
    resNear = slerp(q0, qNear, 0.5, dtype=dtype)
    assert np.all(np.isfinite(resNear))
    assert np.isclose(np.linalg.norm(resNear), 1.0, atol=1e-5)

    # Mixed 2D batch: identical, antipodal, near-parallel, and wide angle
    q0Batch = np.vstack([q0, q0, q0, q0])
    q1Batch = np.vstack([q0, -q0, qNear, qFar])
    resBatch = slerp(q0Batch, q1Batch, 0.5, shortest=True, dtype=dtype)
    assert resBatch.dtype == dtype
    assert np.all(np.isfinite(resBatch))
    assert np.allclose(np.linalg.norm(resBatch, axis=1), 1.0, atol=1e-5)
    assert np.allclose(resBatch[0], q0, atol=1e-5)
    assert np.allclose(resBatch[1], q0, atol=1e-5)
    expectedFarMid = quatFromAxisAngle(axis, 90.0, degrees=True, dtype=dtype)
    assert np.allclose(
        applyQuat(resBatch[3], np.array([1.0, 0.0, 0.0], dtype=dtype)),
        applyQuat(expectedFarMid, np.array([1.0, 0.0, 0.0], dtype=dtype)),
        atol=1e-5,
    )


@pytest.mark.mathtools
def test_distance_2d_to_1d():
    """Verify distance() allocates v0.shape[0] when v0 is 2D and v1 is 1D."""
    v0 = np.array([
        [3.0, 4.0, 0.0],
        [0.0, 0.0, 2.0],
        [1.0, 2.0, 2.0],
        [0.0, 5.0, 0.0],
        [6.0, 8.0, 0.0],
    ])
    v1 = np.array([0.0, 0.0, 0.0])
    expected = np.array([5.0, 2.0, 3.0, 5.0, 10.0])

    d21 = distance(v0, v1)
    assert d21.shape == (5,)
    assert np.allclose(d21, expected)

    # Matches 1D-to-2D order as well
    assert np.allclose(d21, distance(v1, v0))

    # Works with 2-element vectors too (where N != vector dim)
    v0_2d = np.array([[3.0, 4.0], [0.0, 2.0], [6.0, 8.0], [5.0, 12.0]])
    v1_2d = np.array([0.0, 0.0])
    assert np.allclose(distance(v0_2d, v1_2d), [5.0, 2.0, 10.0, 13.0])


@pytest.mark.mathtools
@pytest.mark.parametrize("nCol", [2, 3])
@pytest.mark.parametrize("dtype", ["float32", "float64"])
def test_distance_shapes(nCol, dtype):
    """Verify distance() for all documented input shape combinations."""
    rng = np.random.default_rng(123456)
    N = 7  # differs from nCol so a wrong axis or allocation fails
    a = rng.uniform(-1.0, 1.0, (N, nCol))
    b = rng.uniform(-1.0, 1.0, (N, nCol))
    p = rng.uniform(-1.0, 1.0, (nCol,))
    q = rng.uniform(-1.0, 1.0, (nCol,))
    npDtype = np.dtype(dtype)
    tol = 1e-5 if dtype == "float32" else 1e-12

    # 1D to 1D returns a scalar and ignores `out`
    d = distance(p, q, dtype=dtype)
    assert np.ndim(d) == 0
    assert np.isclose(d, np.linalg.norm(p - q), atol=tol)
    assert np.isclose(distance(p, q, out=np.zeros((N,), dtype=dtype)), d)

    # 1D to 2D and 2D to 1D
    for v0, v1 in ((p, a), (a, p)):
        d = distance(v0, v1, dtype=dtype)
        assert d.shape == (N,)
        assert d.dtype == npDtype
        assert np.allclose(d, np.linalg.norm(a - p, axis=1), atol=tol)

    # 2D to 2D, row-wise
    d = distance(a, b, dtype=dtype)
    assert d.shape == (N,)
    assert d.dtype == npDtype
    assert np.allclose(d, np.linalg.norm(a - b, axis=1), atol=tol)

    # 2D to 2D where one input is a single row
    row = p[np.newaxis, :]
    for v0, v1 in ((row, a), (a, row)):
        d = distance(v0, v1, dtype=dtype)
        assert d.shape == (N,)
        assert np.allclose(d, np.linalg.norm(a - p, axis=1), atol=tol)

    # `out` is filled in place and returned for every array combination
    expected = np.linalg.norm(a - b, axis=1)
    for v0, v1, exp in (
            (a, b, expected),
            (a, p, np.linalg.norm(a - p, axis=1)),
            (p, a, np.linalg.norm(a - p, axis=1))):
        out = np.zeros((N,), dtype=dtype)
        res = distance(v0, v1, out=out)
        assert res is out
        assert np.allclose(out, exp, atol=tol)

    # invalid dimensions
    with pytest.raises(ValueError):
        distance(np.zeros((2, 2, 3)), p)
    with pytest.raises(ValueError):
        distance(1.0, 2.0)


@pytest.mark.mathtools
def test_normalize_with_separate_out():
    """Verify normalize() copies v into out when out is a distinct array."""
    v1d = np.array([3.0, 4.0])
    out1d = np.zeros(2)
    res1d = normalize(v1d, out=out1d)
    assert res1d is out1d
    assert np.allclose(out1d, [0.6, 0.8])
    assert np.allclose(v1d, [3.0, 4.0])

    v2d = np.array([[3.0, 4.0], [0.0, 0.0], [0.0, 5.0]])
    out2d = np.full((3, 2), -99.0)
    res2d = normalize(v2d, out=out2d)
    assert res2d is out2d
    assert np.allclose(out2d, [[0.6, 0.8], [0.0, 0.0], [0.0, 1.0]])
    assert np.allclose(v2d, [[3.0, 4.0], [0.0, 0.0], [0.0, 5.0]])

    # Python list of ints into float32 out array
    outF32 = np.zeros(2, dtype=np.float32)
    resF32 = normalize([3, 4], out=outF32)
    assert resF32 is outF32
    assert outF32.dtype == np.float32
    assert np.allclose(outF32, [0.6, 0.8])

    # In-place normalization still works
    vInplace = np.array([3.0, 4.0])
    assert normalize(vInplace, out=vInplace) is vInplace
    assert np.allclose(vInplace, [0.6, 0.8])


@pytest.mark.mathtools
def test_lookAt_orthonormal_basis():
    """Verify lookAt() normalizes the side vector so the rotation submatrix is
    orthonormal even when forward and up vectors are not perpendicular."""
    eye = np.array([0.0, 5.0, 5.0])
    center = np.array([0.0, 0.0, 0.0])
    up = np.array([0.0, 2.0, 0.0])  # non-unit up vector
    upCopy = up.copy()

    viewMat = lookAt(eye, center, upVec=up)
    rot = viewMat[:3, :3]

    # Caller's upVec should not be mutated
    assert np.allclose(up, upCopy)

    # Rotation block must be orthonormal with det == +1
    assert np.allclose(np.linalg.norm(rot, axis=1), 1.0)
    assert isOrthogonal(rot)
    assert np.isclose(np.linalg.det(rot), 1.0)

    # Eye maps to origin; center lies along -Z at distance ||center - eye||
    dist = np.linalg.norm(center - eye)
    assert np.allclose(applyMatrix(viewMat, eye), [0.0, 0.0, 0.0], atol=1e-6)
    assert np.allclose(applyMatrix(viewMat, center), [0.0, 0.0, -dist], atol=1e-6)


@pytest.mark.mathtools
def test_isAffine_array_like_and_ndim():
    """Verify isAffine() accepts array-like inputs and rejects non-4x4 shapes."""
    identList = [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]
    assert isAffine(identList)

    identIntList = [
        [1, 0, 0, 0],
        [0, 1, 0, 0],
        [0, 0, 1, 0],
        [0, 0, 0, 1],
    ]
    assert isAffine(identIntList)

    nonAffineList = [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, -1.0, 0.0],
    ]
    assert not isAffine(nonAffineList)

    with pytest.raises(AssertionError):
        isAffine([1.0, 0.0, 0.0, 0.0])

    with pytest.raises(AssertionError):
        isAffine(np.zeros((4, 4, 4)))


@pytest.mark.mathtools
def test_infrange_truediv():
    """Verify infrange supports true division via __truediv__."""
    r = infrange(2, 10, 2)
    divided = r / 2
    assert isinstance(divided, infrange)
    assert divided == infrange(1.0, 5.0, 1.0)

    rZeroStep = infrange(0, 10)
    assert (rZeroStep / 2) == infrange(0.0, 5.0, 0.0)
