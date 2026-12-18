#!/usr/bin/env python
# -*- coding: utf-8 -*-

import pytest

from psychopy.data.utils import dictFromString


def test_dictFromString_braced_literal():
    assert dictFromString("{'a': 1, 'b': 2}") == {'a': 1, 'b': 2}
    assert dictFromString("  {'a': 1, 'b': 'two'}  ") == {'a': 1, 'b': 'two'}


def test_dictFromString_unbraced_literal():
    assert dictFromString("'a': 1, 'b': 2") == {'a': 1, 'b': 2}
    assert dictFromString("  'x': 10, 'y': [1, 2]  ") == {'x': 10, 'y': [1, 2]}


def test_dictFromString_unbraced_unquoted_keys():
    assert dictFromString("a: 1, b: 2") == {'a': '1', 'b': '2'}
    assert dictFromString("{a: 1, b: 2}") == {'a': '1', 'b': '2'}


def test_dictFromString_one_sided_braces():
    assert dictFromString("'a': 1}") == {'a': 1}
    assert dictFromString("{'a': 1") == {'a': 1}
    assert dictFromString("a: 1}") == {'a': '1'}
    assert dictFromString("{a: 1") == {'a': '1'}
    assert dictFromString("{'a': {'x': 1}") == {'a': {'x': 1}}


def test_dictFromString_unbraced_nested_braces():
    assert dictFromString("'a': {'x': 1}") == {'a': {'x': 1}}
    assert dictFromString("'a': {}") == {'a': {}}
    assert dictFromString("'a': 1, 'b': {'c': 2}") == {'a': 1, 'b': {'c': 2}}
    assert dictFromString("'a': {1, 2}") == {'a': {1, 2}}
    assert dictFromString("a: {'x': 1}") == {'a': "{'x': 1}"}
    assert dictFromString("{a: {'x': 1}}") == {'a': "{'x': 1}"}


def test_dictFromString_empty_and_whitespace():
    assert dictFromString("") == {}
    assert dictFromString("   ") == {}
    assert dictFromString("{}") == {}


def test_dictFromString_existing_dict_passthrough():
    original = {'a': 1, 'b': 2}
    result = dictFromString(original)
    assert result is original
    assert result == {'a': 1, 'b': 2}


if __name__ == '__main__':
    pytest.main()
