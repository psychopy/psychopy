import ast

import numpy as np
import pytest

from psychopy.experiment import Param, utils as exp_utils
from psychopy.experiment.params import legacyParams


@pytest.fixture(autouse=True)
def _isolate_script_target(monkeypatch):
    """Ensure Param string formatting targets PsychoPy without leaking state."""
    monkeypatch.setattr(exp_utils, "scriptTarget", "PsychoPy")


def test_legacy_params_separates_osf_project_id_and_line_color_space():
    """legacyParams must keep 'OSF Project ID' and 'lineColorSpace' as distinct entries."""
    assert "OSF Project ID" in legacyParams
    assert "lineColorSpace" in legacyParams
    # Previously a missing comma silently concatenated these two literals.
    assert "OSF Project IDlineColorSpace" not in legacyParams


@pytest.mark.parametrize(
    "val,expected",
    [
        (None, "None"),
        (0, "0"),
        ([0.5, 0.5, 0.5], "[0.5, 0.5, 0.5]"),
        ("", "''"),
        ("red", "'red'"),
        ("0.5, 0.5, 0.5", "[0.5, 0.5, 0.5]"),
        ("$myColor", "myColor"),
    ],
)
def test_color_param_str_handles_non_string_and_string_values(val, expected):
    """str(Param(..., 'color')) must not crash on None or numeric values."""
    param = Param(val, "color")
    rendered = str(param)
    assert rendered == expected
    ast.parse(f"color = {rendered}")


@pytest.mark.parametrize(
    "val,expected",
    [
        ("", "None"),
        (None, "None"),
        (0, "0"),
        (3, "3"),
        (3.7, "3"),
        ("3", "3"),
    ],
)
def test_int_param_str_handles_blank_and_none_like_num(val, expected):
    """Blank or None 'int' params should stringify to 'None' rather than ''."""
    param = Param(val, "int")
    rendered = str(param)
    assert rendered == expected
    ast.parse(f"value = {rendered}")


def test_int_param_str_handles_numpy_array_without_truth_value_error():
    """Checking for None/blank in 'int' params must not fail on numpy arrays."""
    param = Param(np.array([1, 2]), "int")
    assert str(param) == "[1 2]"
