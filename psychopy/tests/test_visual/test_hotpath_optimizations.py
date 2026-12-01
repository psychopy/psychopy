"""Regression and invariant tests for stimulus geometry, hit-testing, unit conversion, and
arraytools hot-path optimizations."""

import numpy as np
import pytest

from psychopy import monitors, visual
from psychopy.tools import arraytools, monitorunittools
from psychopy.visual import helpers


def test_extendArr_1d_2d_3d_and_scalar_equivalence():
    """Verify `arraytools.extendArr` zero-pads 1D, 2D, 3D, and 0D scalar arrays without
    broadcasting scalar inputs across the entire output buffer."""
    arr1 = [1, 2, 3]
    np.testing.assert_array_equal(arraytools.extendArr(arr1, 5), [1, 2, 3, 0, 0])

    # 0D numpy scalar array and Python scalar inputs should populate only the leading element
    scalar_arr = np.array(7, dtype=np.int32)
    out_scalar_1d = arraytools.extendArr(scalar_arr, 5)
    assert out_scalar_1d.dtype == np.int32
    np.testing.assert_array_equal(out_scalar_1d, [7, 0, 0, 0, 0])

    out_py_scalar = arraytools.extendArr(7, 4)
    np.testing.assert_array_equal(out_py_scalar, [7, 0, 0, 0])

    out_scalar_2d = arraytools.extendArr(np.array(3.5), (2, 3))
    np.testing.assert_array_equal(out_scalar_2d, [[3.5, 0.0, 0.0], [0.0, 0.0, 0.0]])

    out_scalar_0d = arraytools.extendArr(np.array(9), ())
    assert out_scalar_0d.shape == ()
    assert out_scalar_0d.item() == 9

    arr2 = np.arange(6, dtype=np.float32).reshape(2, 3)
    out2 = arraytools.extendArr(arr2, (4, 5))
    assert out2.dtype == np.float32
    assert out2.shape == (4, 5)
    np.testing.assert_array_equal(out2[:2, :3], arr2)
    np.testing.assert_array_equal(out2[2:, :], 0)
    np.testing.assert_array_equal(out2[:, 3:], 0)

    arr3 = np.ones((2, 2, 2), dtype=int)
    out3 = arraytools.extendArr(arr3, (3, 4, 5))
    assert out3.shape == (3, 4, 5)
    assert out3.sum() == 8


def test_val2array_behavior():
    """Verify `arraytools.val2array` handles None, scalar broadcasting, length validation, and
    returns an independent float ndarray copy so callers can mutate the result safely."""
    assert arraytools.val2array(None, withNone=True) is None
    with pytest.raises(ValueError):
        arraytools.val2array(None, withNone=False)

    np.testing.assert_array_equal(arraytools.val2array(5, length=3), [5.0, 5.0, 5.0])
    with pytest.raises(ValueError):
        arraytools.val2array(5, withScalar=False, length=2)

    src = np.array([1.5, 2.5])
    out = arraytools.val2array(src, length=2)
    np.testing.assert_array_equal(out, [1.5, 2.5])
    assert out is not src


def test_point_in_polygon_and_overlap_paths(monkeypatch):
    """Verify `pointInPolygon` and `polygonsOverlap` produce identical hit-test results under
    both the cached Matplotlib `Path` fast path and the pure-Python ray-casting fallback."""
    square = np.array([[-1.0, -1.0], [1.0, -1.0], [1.0, 1.0], [-1.0, 1.0]])
    shifted = np.array([[0.5, 0.5], [2.5, 0.5], [2.5, 2.5], [0.5, 2.5]])
    disjoint = np.array([[5.0, 5.0], [6.0, 5.0], [6.0, 6.0], [5.0, 6.0]])

    assert bool(helpers.pointInPolygon(0.0, 0.0, square)) is True
    assert bool(helpers.pointInPolygon(3.0, 3.0, square)) is False
    assert bool(helpers.polygonsOverlap(square, shifted)) is True
    assert bool(helpers.polygonsOverlap(square, disjoint)) is False

    # Pure-Python fallback when haveMatplotlib is disabled
    monkeypatch.setattr(helpers, "haveMatplotlib", False)
    assert helpers.pointInPolygon(0.0, 0.0, square) is True
    assert helpers.pointInPolygon(3.0, 3.0, square) is False
    assert helpers.polygonsOverlap(square, shifted) is True
    assert helpers.polygonsOverlap(square, disjoint) is False


def test_monitorunittools_zero_copy_inputs(monkeypatch):
    """Verify `convertToPix` and `deg2cm` reuse incoming `numpy.ndarray` inputs via `np.asarray`
    without allocating intermediate `np.array` copies before arithmetic conversion."""
    mon = monitors.Monitor("testPerfMon", width=50.0, distance=57.0)
    mon.setSizePix((1920, 1080))

    class DummyWin:
        size = np.array([1920, 1080])
        pixScaleFactor = 1.0
        monitor = mon

    verts = np.array([[-0.5, -0.5], [0.5, 0.5]], dtype=float)
    pos = np.array([0.25, -0.25], dtype=float)
    deg_arr = np.array([1.0, 2.0], dtype=float)

    real_asarray = np.asarray
    seen_ndarray_coercions = []

    def tracking_asarray(a, *args, **kwargs):
        res = real_asarray(a, *args, **kwargs)
        if isinstance(a, np.ndarray) and not args and not kwargs:
            seen_ndarray_coercions.append((a, res))
        return res

    def forbid_np_array(*args, **kwargs):
        raise AssertionError("monitorunittools should use zero-copy np.asarray instead of np.array")

    fake_np = type("ZeroCopyNumpyProxy", (), {})()
    for attr in dir(np):
        setattr(fake_np, attr, getattr(np, attr))
    fake_np.asarray = tracking_asarray
    fake_np.array = forbid_np_array
    monkeypatch.setattr(monitorunittools, "np", fake_np)

    out_norm = monitorunittools.convertToPix(verts, pos, "norm", DummyWin)
    np.testing.assert_allclose(out_norm, (pos + verts) * DummyWin.size / 2.0)

    out_deg_flat = monitorunittools.convertToPix(verts, pos, "degFlat", DummyWin)
    assert out_deg_flat.shape == (2, 2)

    out_cm = monitorunittools.deg2cm(deg_arr, mon, correctFlat=False)
    np.testing.assert_allclose(out_cm, deg_arr * 57.0 * 0.017455)

    # Every ndarray passed into np.asarray must be returned directly with zero copying
    assert len(seen_ndarray_coercions) >= 5
    for src_arr, coerced_arr in seen_ndarray_coercions:
        assert coerced_arr is src_arr


def test_elementarray_and_dotstim_in_place_updates():
    """Verify `ElementArrayStim` and `DotStim` reuse preallocated coordinate/vertex containers
    across frame updates while preserving exact texture coordinates and pixel vertices."""
    win = visual.Window(size=(128, 128), monitor="testMonitor", autoLog=False)
    try:
        elem = visual.ElementArrayStim(
            win,
            units="pix",
            nElements=16,
            sizes=12,
            oris=np.linspace(0, 180, 16),
            sfs=2.0,
            phases=0.25,
            autoLog=False,
        )
        elem._updateVertices()
        elem.updateElementColors()
        elem.updateTextureCoords()
        mask_ref = elem._maskCoords
        tex_orig = elem._texCoords.copy()

        # Verify exact texCoord layout [[R, B], [L, B], [L, T], [R, T]]
        L = (-elem.sfs[:, 0] / 2) - elem.phases[:, 0] + 0.5
        R = (+elem.sfs[:, 0] / 2) - elem.phases[:, 0] + 0.5
        T = (+elem.sfs[:, 1] / 2) - elem.phases[:, 1] + 0.5
        B = (-elem.sfs[:, 1] / 2) - elem.phases[:, 1] + 0.5
        expected_tex = (
            np.concatenate([[R, B], [L, B], [L, T], [R, T]])
            .transpose()
            .reshape([16, 4, 2])
            .astype("d")
        )
        np.testing.assert_allclose(tex_orig, expected_tex)
        assert elem._texCoords.flags["C_CONTIGUOUS"]

        # Updating phases reuses _maskCoords buffer when nElements is unchanged
        elem.phases = 0.5
        elem.updateTextureCoords()
        assert elem._maskCoords is mask_ref

        dots = visual.DotStim(
            win,
            units="pix",
            nDots=64,
            fieldSize=(100, 100),
            fieldShape="circle",
            noiseDots="position",
            coherence=0.5,
            speed=2.0,
            autoLog=False,
        )
        verts_obj = dots._vertices
        for _ in range(5):
            dots._update_dotsXY()
        assert dots._vertices is verts_obj
        assert dots.verticesPix.shape == (64, 2)

        # Also exercise initialization fallback when _vertices has not been created yet
        del dots.__dict__["_vertices"]
        dots._update_dotsXY()
        assert hasattr(dots, "_vertices")
        assert dots.verticesPix.shape == (64, 2)
    finally:
        win.close()
