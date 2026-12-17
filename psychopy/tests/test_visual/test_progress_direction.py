"""Regression tests for Progress._sanitizeDirection and direction aliases."""

import pytest

from psychopy.visual.progress import Progress, _directionAliases


@pytest.mark.parametrize(
    "value",
    [
        "vertical",
        "VERTICAL",
        " Vertical ",
        "vert",
        "Vert",
        "y",
        "Y",
        "1",
        " 1 ",
        "True",
        "true",
        "TRUE",
        " True ",
        1,
        True,
    ],
)
def test_sanitize_direction_vertical_aliases(value):
    """All documented vertical aliases, including case-insensitive 'True', return 'vertical'."""
    assert Progress._sanitizeDirection(value) == "vertical"


@pytest.mark.parametrize(
    "value",
    [
        "horizontal",
        "HORIZONTAL",
        " Horizontal ",
        "horiz",
        "Horiz",
        "x",
        "X",
        "0",
        " 0 ",
        "False",
        "false",
        "FALSE",
        " False ",
        0,
        False,
    ],
)
def test_sanitize_direction_horizontal_aliases(value):
    """All documented horizontal aliases return 'horizontal'."""
    assert Progress._sanitizeDirection(value) == "horizontal"


@pytest.mark.parametrize("value", [None, "", "   ", "diagonal", "unknown", 2, -1])
def test_sanitize_direction_unknown_falls_back_to_horizontal(value):
    """Unrecognized direction values fall back to 'horizontal'."""
    assert Progress._sanitizeDirection(value) == "horizontal"


def test_direction_aliases_string_keys_are_lowercase():
    """Every string key in _directionAliases must be lowercase so .lower() lookups match."""
    for key in _directionAliases:
        if isinstance(key, str):
            assert key == key.lower().strip()
