# -*- coding: utf-8 -*-
"""Regression tests for `psychopy.tools.stringtools.makeValidVarName`."""
import pytest

from psychopy.tools.stringtools import makeValidVarName


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("", ""),
        ("123", ""),
        ("123 456", ""),
        ("!!!", ""),
        ("   ", ""),
        ("_123", "_"),
        ("___", "____"),
    ],
)
def test_make_valid_var_name_handles_empty_numeric_and_symbol_inputs(raw, expected):
    assert makeValidVarName(raw) == expected


@pytest.mark.parametrize(
    "raw, case, expected",
    [
        ("123 456 hello world", "camel", "helloWorld"),
        ("123 456 hello world", "upper", "HELLOWORLD"),
        ("123 456 hello world", "snake", "hello_world"),
    ],
)
def test_make_valid_var_name_strips_leading_numeric_tokens(raw, case, expected):
    assert makeValidVarName(raw, case=case) == expected


@pytest.mark.parametrize("case", ["up", "per", "er", "u", "p", "", None])
def test_make_valid_var_name_does_not_match_substrings_of_upper(case):
    assert makeValidVarName("hello world", case=case) == "helloworld"


def test_make_valid_var_name_exact_upper_case_still_uppercases():
    assert makeValidVarName("hello world", case="upper") == "HELLOWORLD"
