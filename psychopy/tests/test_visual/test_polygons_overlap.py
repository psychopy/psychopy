from types import SimpleNamespace

import numpy as np
import pytest

from psychopy.visual import helpers


def _make_stim(vertices):
    """Create a lightweight stimulus-like object exposing verticesPix."""
    return SimpleNamespace(verticesPix=np.asarray(vertices, dtype=float))


SQUARE = np.array(
    [
        [-2.0, -2.0],
        [2.0, -2.0],
        [2.0, 2.0],
        [-2.0, 2.0],
    ],
    dtype=float,
)


@pytest.mark.parametrize(
    "segment,expected",
    [
        # Horizontal: ascending and descending, crossing and disjoint
        ([[-10.0, 0.0], [10.0, 0.0]], True),
        ([[10.0, 0.0], [-10.0, 0.0]], True),
        ([[-10.0, 5.0], [10.0, 5.0]], False),
        # Vertical: ascending and descending, crossing and disjoint
        ([[0.0, -10.0], [0.0, 10.0]], True),
        ([[0.0, 10.0], [0.0, -10.0]], True),
        ([[5.0, -10.0], [5.0, 10.0]], False),
        # Arbitrary non-45-degree slopes (shallow, steep, negative, descending)
        ([[-10.0, -3.0], [10.0, 3.0]], True),
        ([[10.0, 3.0], [-10.0, -3.0]], True),
        ([[-3.0, 10.0], [3.0, -10.0]], True),
        ([[-10.0, 6.0], [10.0, 9.0]], False),
        # Descending 45-degree diagonal (np.arange(10, -9) previously empty)
        ([[10.0, 10.0], [-10.0, -10.0]], True),
        # Zero-length segment inside and outside the square
        ([[0.0, 0.0], [0.0, 0.0]], True),
        ([[5.0, 5.0], [5.0, 5.0]], False),
        # Sub-pixel short segment inside and outside the square
        ([[0.0, 0.0], [0.4, 0.2]], True),
        ([[5.0, 5.0], [5.4, 5.2]], False),
    ],
)
@pytest.mark.parametrize("use_matplotlib", [True, False])
def test_polygons_overlap_line_segments_both_orders(
    monkeypatch, segment, expected, use_matplotlib
):
    if not use_matplotlib:
        monkeypatch.setattr(helpers, "haveMatplotlib", False)

    line_stim = _make_stim(segment)
    poly_stim = _make_stim(SQUARE)

    assert bool(helpers.polygonsOverlap(line_stim, poly_stim)) is expected
    assert bool(helpers.polygonsOverlap(poly_stim, line_stim)) is expected


def test_polygons_overlap_raw_2vertex_arrays_and_lists():
    crossing_arr = np.array([[-10.0, 0.0], [10.0, 0.0]])
    crossing_list = [(-10.0, 0.0), (10.0, 0.0)]
    disjoint_arr = np.array([[-10.0, 6.0], [10.0, 6.0]])

    assert bool(helpers.polygonsOverlap(crossing_arr, SQUARE)) is True
    assert bool(helpers.polygonsOverlap(SQUARE, crossing_arr)) is True
    assert bool(helpers.polygonsOverlap(crossing_list, SQUARE)) is True
    assert bool(helpers.polygonsOverlap(disjoint_arr, SQUARE)) is False


def test_polygons_overlap_two_line_stims_do_not_crash():
    horiz = _make_stim([[-10.0, 0.0], [10.0, 0.0]])
    vert = _make_stim([[0.0, -10.0], [0.0, 10.0]])
    # Must return a boolean cleanly without raising ValueError.
    result = helpers.polygonsOverlap(horiz, vert)
    assert isinstance(bool(result), bool)
