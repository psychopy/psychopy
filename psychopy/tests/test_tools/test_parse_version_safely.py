# -*- coding: utf-8 -*-
"""Regression tests for `psychopy.tools.versionchooser.parseVersionSafely`."""
import pytest
from packaging.version import Version

from psychopy.tools.versionchooser import parseVersionSafely


def test_parseVersionSafely_returns_version_instance_unchanged():
    original = Version("2024.1.3")
    result = parseVersionSafely(original)
    assert isinstance(result, Version)
    assert result is original
    assert result == Version("2024.1.3")


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("2024.1.3", Version("2024.1.3")),
        ("2024.1.12", Version("2024.1.12")),
        ("  2024.1.3  ", Version("2024.1.3")),
        ("v2024.2.1", Version("2024.2.1")),
    ],
)
def test_parseVersionSafely_standard_strings(raw, expected):
    assert parseVersionSafely(raw) == expected


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("2024.1.3.dev4", Version("2024.1.3.dev4")),
        ("2024.1.3.dev4-custom", Version("2024.1.3")),
    ],
)
def test_parseVersionSafely_dev_strings(raw, expected):
    assert parseVersionSafely(raw) == expected


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("v2024.2.1-custom", Version("2024.2.1")),
        ("PsychoPy 2024.2.1", Version("2024.2.1")),
        ("PsychoPy 2024.2.1rc1", Version("2024.2.1rc1")),
        ("2024.2.1a1-custom", Version("2024.2.1a1")),
    ],
)
def test_parseVersionSafely_messy_strings(raw, expected):
    assert parseVersionSafely(raw) == expected


@pytest.mark.parametrize(
    "raw, expected",
    [
        (2024.1, Version("2024.1")),
        (2024, Version("2024")),
    ],
)
def test_parseVersionSafely_non_string_inputs(raw, expected):
    assert parseVersionSafely(raw) == expected


@pytest.mark.parametrize("invalid", ["not-a-version", "", None, "2024..1"])
def test_parseVersionSafely_invalid_returns_fallback(invalid):
    sentinel = Version("1.2.3")
    assert parseVersionSafely(invalid) == Version("0")
    assert parseVersionSafely(invalid, fallback=sentinel) == sentinel
    assert parseVersionSafely(invalid, fallback=None) is None
