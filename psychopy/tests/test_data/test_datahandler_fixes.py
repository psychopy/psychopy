import numpy as np
import pytest

from psychopy import data
from psychopy.data.base import DataHandler, _ComparisonMixin


class _CompareObj(_ComparisonMixin):
    """Minimal _ComparisonMixin subclass for testing attribute equality semantics."""

    def __init__(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)


def test_datahandler_add_grows_masked_numeric_array_and_preserves_masks():
    """DataHandler.add() out of bounds should grow MaskedArray with new slots masked."""
    dh = DataHandler(dataTypes=["rt", "acc"], dataShape=[2, 2])
    dh.add("rt", 1.25, position=[0, 0])

    # Grow along axis 1 while axis 0 stays smaller than existing shape (0 < 2).
    dh.add("rt", 2.5, position=[0, 3])
    assert isinstance(dh["rt"], np.ma.MaskedArray)
    assert dh["rt"].shape == (2, 4)
    assert dh.dataShape == [2, 4]
    assert dh["rt"][0, 0] == pytest.approx(1.25)
    assert dh["rt"][0, 3] == pytest.approx(2.5)
    assert bool(dh["rt"].mask[0, 0]) is False
    assert bool(dh["rt"].mask[0, 3]) is False
    # All untouched existing and newly allocated slots must remain masked.
    assert bool(dh["rt"].mask[0, 1]) is True
    assert bool(dh["rt"].mask[0, 2]) is True
    assert bool(dh["rt"].mask[1, 3]) is True
    assert int(np.sum(~dh["rt"].mask)) == 2

    # Grow along axis 0 while axis 1 is within current shape.
    dh.add("rt", 3.75, position=[3, 1])
    assert dh["rt"].shape == (4, 4)
    assert dh.dataShape == [4, 4]
    assert dh["rt"][0, 0] == pytest.approx(1.25)
    assert dh["rt"][0, 3] == pytest.approx(2.5)
    assert dh["rt"][3, 1] == pytest.approx(3.75)
    assert int(np.sum(~dh["rt"].mask)) == 3

    # Existing sibling datatype ('acc') still had shape (2, 2); adding at [0, 3]
    # must grow 'acc' as well instead of trusting self.dataShape alone.
    dh.add("acc", 1.0, position=[0, 3])
    assert isinstance(dh["acc"], np.ma.MaskedArray)
    assert dh["acc"].shape == (2, 4)
    assert dh["acc"][0, 3] == pytest.approx(1.0)
    assert int(np.sum(~dh["acc"].mask)) == 1


def test_datahandler_add_grows_object_array_with_missing_sentinel():
    """Growing an object-dtype DataHandler entry should fill new slots with '--'."""
    dh = DataHandler(dataTypes=["resp"], dataShape=[2, 2])
    dh.add("resp", "left", position=[0, 0])
    assert dh.isNumeric["resp"] is False
    assert dh["resp"].dtype == object

    # Grow object array in both dimensions.
    dh.add("resp", "right", position=[2, 3])
    assert dh["resp"].dtype == object
    assert dh["resp"].shape == (3, 4)
    assert dh.dataShape == [3, 4]
    assert dh["resp"][0, 0] == "left"
    assert dh["resp"][2, 3] == "right"
    assert dh["resp"][0, 1] == "--"
    assert dh["resp"][2, 2] == "--"

    # Also verify growing a numeric masked array and converting to object in one add() call.
    dh_mixed = DataHandler(dataTypes=["mixed"], dataShape=[2, 2])
    dh_mixed.add("mixed", 4.0, position=[0, 1])
    dh_mixed.add("mixed", "text", position=[2, 2])
    assert dh_mixed["mixed"].dtype == object
    assert dh_mixed["mixed"].shape == (3, 3)
    assert float(dh_mixed["mixed"][0, 1]) == pytest.approx(4.0)
    assert dh_mixed["mixed"][2, 2] == "text"
    assert dh_mixed["mixed"][0, 0] == "--"
    assert dh_mixed["mixed"][2, 0] == "--"


def test_comparison_mixin_eq_handles_shape_mismatch_and_non_numeric_arrays():
    """_ComparisonMixin.__eq__ handles shape mismatches and non-numeric arrays."""
    # Non-broadcastable numeric shape mismatch must return False instead of ValueError.
    a_num = _CompareObj(arr=np.array([1.0, 2.0]))
    b_num = _CompareObj(arr=np.array([1.0, 2.0, 3.0]))
    assert (a_num == b_num) is False
    assert (a_num != b_num) is True

    # Broadcastable shape mismatch must also return False.
    c_num = _CompareObj(arr=np.array([[1.0, 2.0], [1.0, 2.0]]))
    assert (a_num == c_num) is False

    # String and object ndarrays must not crash in np.allclose.
    s1 = _CompareObj(arr=np.array(["a", "b"]))
    s2 = _CompareObj(arr=np.array(["a", "b"]))
    s3 = _CompareObj(arr=np.array(["a", "c"]))
    s4 = _CompareObj(arr=np.array(["a", "b", "c"]))
    assert (s1 == s2) is True
    assert (s1 == s3) is False
    assert (s1 == s4) is False

    o1 = _CompareObj(arr=np.array(["--", "foo", None], dtype=object))
    o2 = _CompareObj(arr=np.array(["--", "foo", None], dtype=object))
    o3 = _CompareObj(arr=np.array(["--", "bar", None], dtype=object))
    assert (o1 == o2) is True
    assert (o1 == o3) is False

    # MaskedArray shape mismatch and mask mismatch must return False cleanly.
    m1 = _CompareObj(arr=np.ma.array([1.0, 2.0], mask=[False, True]))
    m2 = _CompareObj(arr=np.ma.array([1.0, 99.0], mask=[False, True]))
    m3 = _CompareObj(arr=np.ma.array([1.0, 2.0], mask=[False, False]))
    m4 = _CompareObj(arr=np.ma.array([1.0, 2.0, 3.0], mask=[False, True, True]))
    assert (m1 == m2) is True
    assert (m1 == m3) is False
    assert (m1 == m4) is False

    # Numeric NaNs in matching positions compare equal; ndarray vs non-ndarray is False.
    n1 = _CompareObj(arr=np.array([1.0, np.nan]))
    n2 = _CompareObj(arr=np.array([1.0, np.nan]))
    other_scalar = _CompareObj(arr=1.0)
    assert (n1 == n2) is True
    assert (n1 == other_scalar) is False
    assert (other_scalar == n1) is False


def test_datahandler_eq_non_datahandler_returns_false():
    """DataHandler.__eq__ should return False for None or non-DataHandler even with TrialHandler."""
    trials = data.TrialHandler(trialList=[{"stim": 1}, {"stim": 2}], nReps=2, autoLog=False)
    dh = trials.data

    assert (dh == None) is False  # noqa: E711
    assert (dh != None) is True  # noqa: E711
    assert (dh == {}) is False
    assert (dh == 42) is False
    assert (dh == trials) is False

    # Comparing two equivalent TrialHandler-backed DataHandlers still returns True.
    trials2 = data.TrialHandler(trialList=[{"stim": 1}, {"stim": 2}], nReps=2, autoLog=False)
    assert (dh == trials2.data) is True
