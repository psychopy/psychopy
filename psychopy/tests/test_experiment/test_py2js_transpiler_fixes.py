# -*- coding: utf-8 -*-
"""Unit tests for transpiler edge cases in psychopy.experiment.py2js_transpiler."""

from psychopy.experiment.py2js_transpiler import (
    transformPsychoJsCode,
    translatePythonToJavaScript,
)


def test_percent_format_preserves_trailing_literal():
    """Percent string formatting should retain literal text after the final placeholder."""
    js = translatePythonToJavaScript('msg = "Hello %s!" % name')
    assert "`Hello ${name}!`" in js

    js_multi = translatePythonToJavaScript('msg = "%s + %s = done" % (a, b)')
    assert "`${a} + ${b} = done`" in js_multi

    js_no_tail = translatePythonToJavaScript('msg = "Hello %s" % name')
    assert "`Hello ${name}`" in js_no_tail


def test_join_supports_non_literal_separator_and_empty_args():
    """join() should work with variable separators and guard against missing arguments."""
    js_var = translatePythonToJavaScript("result = sep.join(items)")
    assert "items.join(sep)" in js_var

    js_lit = translatePythonToJavaScript("' '.join(items)")
    assert js_lit == 'items.join(" ");\n'

    js_empty = translatePythonToJavaScript("items.join()")
    assert "items.join()" in js_empty


def test_sort_with_variable_reverse_does_not_crash():
    """sort(reverse=flag) should guard non-constant reverse values without raising."""
    js_var = translatePythonToJavaScript("a.sort(reverse=flag)")
    assert "a.sort(" in js_var

    js_true = translatePythonToJavaScript("a.sort(reverse=True)")
    assert js_true == "a.reverse();\n"

    js_false = translatePythonToJavaScript("a.sort(reverse=False)")
    assert "a.reverse()" not in js_false


def test_nested_list_call_emits_list_addon():
    """Nested list() calls inside other calls should emit the list() helper."""
    js = translatePythonToJavaScript("n = len(list(s))")
    assert "function list(s)" in js
    assert "list(s).length" in js


def test_pj_header_preserves_list_addon():
    """Leading var _pj; lines should preserve previously emitted addon helpers."""
    direct_js = transformPsychoJsCode("var _pj;\nx = list(s);\n", addons=["list"])
    assert direct_js.startswith("var _pj;\n")
    assert "function list(s)" in direct_js

    e2e_js = translatePythonToJavaScript("x = 'a' in list(s)")
    assert e2e_js.startswith("var _pj;\n")
    assert "function list(s)" in e2e_js
    assert "_pj.in_es6" in e2e_js
