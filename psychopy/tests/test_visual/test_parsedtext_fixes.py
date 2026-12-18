# -*- coding: utf-8 -*-
"""Unit tests for empty-document handling and glyph replacement in parsedtext."""

import pytest

from psychopy.visual.textbox.parsedtext import ParsedTextDocument, ParsedTextLine


class _FakeGLFont:
    def __init__(self, chars):
        self.charcode2unichr = {ord(ch): ch for ch in chars}


class _FakeTextBox:
    def __init__(self, chars):
        self._current_glfont = _FakeGLFont(chars)


class _FakeTextGrid:
    def __init__(self, shape=(20, 4), chars="ABabdehlorsw ?_-0="):
        self._shape = shape
        self._text_box = _FakeTextBox(chars)


@pytest.fixture(autouse=True)
def reset_parsed_text_line_cache(monkeypatch):
    """Ensure class-level glyph caches never leak across tests."""
    monkeypatch.setattr(ParsedTextLine, "charcodes_with_glyphs", None)
    monkeypatch.setattr(ParsedTextLine, "replacement_charcode", None)


def test_update_ords_selects_question_mark_replacement():
    """Missing glyphs should map to ord('?') when '?' is in the font."""
    grid = _FakeTextGrid(chars="AB ?")
    doc = ParsedTextDocument("A\u2603B", grid)
    line = doc.getParsedLine(0)
    assert ParsedTextLine.replacement_charcode == ord("?")
    assert line.getOrds() == [ord("A"), ord("?"), ord("B")]


def test_delete_all_text_clears_children_and_parsed_index():
    """Deleting all text should clear parsed lines and reset parsed index."""
    grid = _FakeTextGrid()
    doc = ParsedTextDocument("hello\nworld", grid)
    assert doc.getChildCount() == 2
    assert doc._text_parsed_to_index == len("hello\nworld")

    doc.deleteText(0, doc.getTextLength())
    assert doc.getText() == ""
    assert doc.getChildCount() == 0
    assert doc.getParsedLines() == []
    assert doc._text_parsed_to_index == 0
    assert doc.getDisplayedText() == ""


def test_get_parsed_line_bounds_and_empty_displayed_text():
    """Negative and out-of-range line indices should return None, and empty text gives ''."""
    grid = _FakeTextGrid()
    empty_doc = ParsedTextDocument("", grid)
    assert empty_doc.getParsedLine(-1) is None
    assert empty_doc.getParsedLine(0) is None
    assert empty_doc.getDisplayedText() == ""

    doc = ParsedTextDocument("hello", grid)
    assert doc.getParsedLine(-1) is None
    assert doc.getParsedLine(0) is not None
    assert doc.getParsedLine(1) is None
    assert doc.getDisplayedText() == "hello"


def test_clear_cached_line_display_lists_guards_empty_and_unmapped():
    """clearCachedLineDisplayLists should handle empty text and unmapped line indices."""
    grid = _FakeTextGrid()
    empty_doc = ParsedTextDocument("", grid)
    empty_doc.clearCachedLineDisplayLists(0, 0)

    doc = ParsedTextDocument("hello\nworld", grid)
    doc.getParsedLine(0)._gl_display_list[0] = 7
    doc.getParsedLine(1)._gl_display_list[0] = 9
    doc.clearCachedLineDisplayLists(0, 10)
    assert doc.getParsedLine(0)._gl_display_list[0] == 0
    assert doc.getParsedLine(1)._gl_display_list[0] == 0

    # Simulate an unparsed range where getLineIndex returns None.
    doc._children.clear()
    doc.clearCachedLineDisplayLists(0, 2)
