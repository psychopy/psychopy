"""Tests of shaping text for TextBox2 (`psychopy.visual.textbox2.shaping`):
bidirectional levels and line reordering, and shaping with HarfBuzz. None of
these need a window."""

import pytest
import uharfbuzz as hb
from bidi import algorithm as bidi

from psychopy.visual.textbox2 import shaping
from psychopy.visual.textbox2.shaping import (
    ShapedText, bidiLevels, reorderLine)

# a few characters, by name, so the tests read either way round
ALEF, BEH, TEH, YEH, LAM = 'ا', 'ب', 'ت', 'ي', 'ل'
HEH = '\u0647'
FATHA, KASRA, SHADDA = 'َ', 'ِ', 'ّ'
HE_ALEF, HE_BET, HE_GIMEL, HE_DALET, HE_HE, HE_VAV = (
    'א', 'ב', 'ג', 'ד', 'ה', 'ו')
RLE, PDF = '‫', '‬'
LRI, RLI, FSI, PDI = '\u2066', '\u2067', '\u2068', '\u2069'


@pytest.fixture(scope='module')
def hbFont():
    """HarfBuzz font of Arial (or a fallback) at 40 pixels."""
    from psychopy.tools.fontmanager import FontManager, GLFont

    path = FontManager().getFontsMatching('Arial', fallback=True)[0].path
    return GLFont(path, 40).hbFont


def _requireGlyphs(font, chars):
    """Skip the test if the font has no glyph for any of these characters."""
    for char in chars:
        if not font.get_nominal_glyph(ord(char)):
            pytest.skip("font has no glyph for {!r}".format(char))


# --- bidirectional levels ----------------------------------------------------

def test_bidiLevels_numbers_in_arabic():
    # numbers in right-to-left text are read left to right (level 2), the
    # spaces either side of them going with the text around them
    text = 'abcd 12 efgh'.replace('a', BEH).replace('b', YEH).replace(
        'c', TEH).replace('d', LAM).replace('e', ALEF).replace(
        'f', LAM).replace('g', BEH).replace('h', TEH)
    levels, baseLevels = bidiLevels(text, baseDir='R')
    assert levels == [1, 1, 1, 1, 1, 2, 2, 1, 1, 1, 1, 1]
    assert baseLevels == [1] * len(text)


def test_bidiLevels_paragraphs():
    # each paragraph finds its own direction, which its '\n' takes
    text = HE_ALEF + HE_BET + '\nab'
    levels, baseLevels = bidiLevels(text)
    assert levels == [1, 1, 1, 0, 0]
    assert baseLevels == [1, 1, 1, 0, 0]
    # unless it's given
    levels, baseLevels = bidiLevels(text, baseDir='R')
    assert levels == [1, 1, 1, 2, 2]
    assert baseLevels == [1] * 5


def test_bidiLevels_explicit_embedding():
    # explicit formatting characters are taken out by the algorithm, so take
    # the level of the character before them, and still have one each
    text = 'ab' + RLE + HE_ALEF + HE_BET + PDF + ' cd'
    levels, _ = bidiLevels(text)
    assert levels == [0, 0, 0, 1, 1, 1, 0, 0, 0]


def test_bidiLevels_empty():
    assert bidiLevels('') == ([], [])
    assert bidiLevels('\n', baseDir='R') == ([1], [1])


PLAIN_LTR = [
    'Hello, world!',
    'abc 12.5 def',
    '(1+2) = 3 € and $12.50, -3%',
    '  leading and trailing  ',
    '12 34',  # (nothing strong, so read left to right)
    'a\u200db',  # (zero width joiner, which rule X9 takes out)
    '\u0301abc',  # (a mark with nothing before it)
    'αβγ кириллица 漢字',
    'abc\n\ndef\n',
]


@pytest.mark.parametrize('baseDir', [None, 'L'])
@pytest.mark.parametrize('text', PLAIN_LTR)
def test_bidiLevels_plain_ltr(text, baseDir):
    # paragraphs read left to right with nothing in them which could be read
    # right to left skip the algorithm, which would put everything at level 0
    for para in text.split('\n'):
        assert shaping._allAtLevelZero(para)
        if para:
            assert shaping._resolveLevels(para, 0) == [0] * len(para)
    assert bidiLevels(text, baseDir=baseDir) == (
        [0] * len(text), [0] * len(text))


@pytest.mark.parametrize('para', [
    'abc ' + HE_ALEF,
    'abc ' + BEH,
    'abc ١٢',  # (Arabic numbers)
    'abc \u200f',  # (right-to-left mark)
    'ab' + RLE + 'cd' + PDF,
    'ab\u202acd\u202c',  # (left-to-right embedding, at level 2)
])
def test_bidiLevels_not_plain_ltr(para):
    # anything which could put a character at another level goes through the
    # algorithm
    assert not shaping._allAtLevelZero(para)
    assert bidiLevels(para, baseDir='L')[0] == shaping._resolveLevels(para, 0)
    # (isolates too, though python-bidi's algorithm doesn't take them)
    assert not shaping._allAtLevelZero('ab\u2067cd\u2069')



@pytest.mark.parametrize('text, baseDir, expected', [
    # an isolate's text is a level up from the text around it, read in its
    # direction (an FSI's by the first strongly directional character in
    # it), and its initiator and PDI are at the level of the text around it
    (HE_ALEF + HE_BET + ' ' + LRI + 'abc' + PDI + ' ' + HE_ALEF, 'R',
     [1, 1, 1, 1, 2, 2, 2, 1, 1, 1]),
    ('ab ' + RLI + HE_ALEF + ' ' + HE_BET + PDI + ' cd', 'L',
     [0, 0, 0, 0, 1, 1, 1, 0, 0, 0, 0]),
    ('ab ' + FSI + HE_ALEF + ' x' + PDI + ' cd', 'L',
     [0, 0, 0, 0, 1, 1, 2, 0, 0, 0, 0]),
    (HE_ALEF + ' ' + FSI + 'x ' + HE_BET + PDI + ' ' + HE_BET, 'R',
     [1, 1, 1, 2, 2, 3, 1, 1, 1]),
    # (open to the end of the paragraph)
    (HE_ALEF + ' ' + LRI + 'abc', 'R', [1, 1, 1, 2, 2, 2]),
    # (a PDI with no isolate to close is neutral)
    ('ab ' + PDI + ' cd', 'L', [0, 0, 0, 0, 0, 0, 0]),
    # the text around an isolate sees it as neutral, so a number after one
    # follows the letters before it (unlike after an embedding)
    (BEH + YEH + ' ' + LRI + 'x' + PDI + ' 12', 'R',
     [1, 1, 1, 1, 2, 1, 1, 2, 2]),
    # (isolates in isolates)
    (LRI + RLI + HE_ALEF + PDI + 'ab' + PDI + ' ' + HE_BET, 'R',
     [1, 2, 3, 2, 2, 2, 1, 1, 1]),
    # a paragraph's direction is found from its first strongly directional
    # character outside any isolate
    (LRI + 'ab' + PDI + ' ' + HE_ALEF, None, [1, 2, 2, 1, 1, 1]),
    (PDI + ' ' + HE_ALEF, None, [1, 1, 1]),
])
def test_bidiLevels_isolates(text, baseDir, expected):
    # python-bidi's algorithm doesn't take isolates, so they're resolved
    # around it (levels as the Unicode Bidirectional Algorithm gives them, as
    # python-bidi's Rust implementation does)
    assert bidiLevels(text, baseDir=baseDir)[0] == expected


# --- reordering lines --------------------------------------------------------

@pytest.mark.parametrize('text, baseDir', [
    ('abc ' + HE_ALEF + HE_BET + HE_GIMEL, None),
    (HE_ALEF + HE_BET + HE_GIMEL + ' abc', None),
    (HE_ALEF + HE_BET + ' 12.5 ' + HE_GIMEL + HE_DALET, 'R'),
    ('abc ' + HE_ALEF + HE_BET + ' 123 ' + HE_GIMEL + ' def', 'L'),
    ('abc ' + HE_ALEF + HE_BET + ' 123 ' + HE_GIMEL + ' def', 'R'),
    (BEH + YEH + TEH + ' 12 ' + LAM + ALEF + '  ', 'R'),
    ('ab ' + HE_ALEF + HE_BET + '  ', 'L'),
    # (lines all at the paragraph level)
    (HE_ALEF + HE_BET + ' ' + HE_GIMEL + '  ', 'R'),
    (BEH + YEH + TEH + ' ' + LAM + ALEF, 'R'),
    ('abc def  ', 'L'),
    ('abc def', None),
])
def test_reorderLine_matches_get_display(text, baseDir):
    # a whole line is drawn in the order python-bidi gives (for text with no
    # characters which are mirrored, which this leaves to shaping)
    levels, baseLevels = bidiLevels(text, baseDir=baseDir)
    order = reorderLine(text, levels, baseLevels[0])
    assert sorted(order) == list(range(len(text)))
    assert ''.join(text[i] for i in order) == bidi.get_display(
        text, base_dir=baseDir)


def test_reorderLine_wrapped():
    # a paragraph read right to left starts on the right of its first line:
    # lines are broken in logical order, then each is reordered
    text = (HE_ALEF + HE_BET + HE_GIMEL + ' ' + HE_DALET + HE_HE + HE_VAV
            + ' ' + HE_ALEF + HE_BET)
    levels, baseLevels = bidiLevels(text, baseDir='R')
    assert reorderLine(text, levels, 1, 0, 4) == [3, 2, 1, 0]
    assert reorderLine(text, levels, 1, 4, 8) == [7, 6, 5, 4]
    assert reorderLine(text, levels, 1, 8, 10) == [9, 8]


def test_reorderLine_trailing_space():
    # white space ending a line is at the paragraph level (rule L1), so stays
    # at the end of a line read left to right, after right-to-left text
    text = 'ab ' + HE_ALEF + HE_BET + ' '
    levels, _ = bidiLevels(text, baseDir='L')
    assert reorderLine(text, levels, 0) == [0, 1, 2, 4, 3, 5]
    # but not once something follows it on the line
    text = HE_ALEF + ' ' + HE_BET
    levels, _ = bidiLevels(text, baseDir='L')
    assert reorderLine(text, levels, 0) == [2, 1, 0]
    assert reorderLine(text, levels, 0, 0, 2) == [0, 1]


def test_reorderLine_empty():
    assert reorderLine('', [], 0) == []
    assert reorderLine('abc', [0, 0, 0], 0, 1, 1) == []


# --- shaping -----------------------------------------------------------------

def test_shaped_ligature(hbFont):
    # lam then alef is drawn as one glyph, so is one cluster of two characters
    _requireGlyphs(hbFont, LAM + ALEF)
    shaped = ShapedText(hbFont, LAM + ALEF, baseDir='R')
    assert shaped.clusterStart == [0, 0]
    assert len(shaped.glyphs[0]) == 1 and shaped.glyphs[1] == []
    assert shaped.advances[0] > 0 and shaped.advances[1] == 0
    assert shaped.clusterEnd(0) == shaped.clusterEnd(1) == 2
    assert shaped.visualClusters() == [0]
    assert shaped.glyphs[0][0].index not in (
        hbFont.get_nominal_glyph(ord(LAM)), hbFont.get_nominal_glyph(ord(ALEF)))


@pytest.mark.parametrize('mark', [FATHA, KASRA, SHADDA])
def test_shaped_diacritic(hbFont, mark):
    # a diacritic is a cluster of its own, which doesn't move the pen along
    # and is put where the font says it goes on the letter it's on
    _requireGlyphs(hbFont, BEH + mark)
    shaped = ShapedText(hbFont, BEH + mark, baseDir='R')
    assert shaped.clusterStart == [0, 1]
    (glyph,) = shaped.glyphs[1]
    assert glyph.xAdvance == 0 and shaped.advances[1] == 0
    assert (glyph.xOffset, glyph.yOffset) != (0, 0)
    # (drawn first, as it's then drawn on the letter after it)
    assert shaped.visualClusters() == [1, 0]


def test_shaped_joining(hbFont):
    # a letter joined to the next isn't drawn as it is on its own (fonts may
    # share glyphs between other forms, e.g. Arial's initial and medial beh)
    _requireGlyphs(hbFont, BEH)
    isolated = hbFont.get_nominal_glyph(ord(BEH))
    assert ShapedText(hbFont, BEH).glyphs[0][0].index == isolated
    for n in (2, 3):
        shaped = ShapedText(hbFont, BEH * n, baseDir='R')
        assert shaped.glyphs[0][0].index != isolated


def test_shaped_mirroring(hbFont):
    # brackets in text read right to left are mirrored
    _requireGlyphs(hbFont, HE_ALEF + '()')
    shaped = ShapedText(hbFont, '(' + HE_ALEF + ')', baseDir='R')
    assert shaped.glyphs[0][0].index == hbFont.get_nominal_glyph(ord(')'))
    assert shaped.glyphs[2][0].index == hbFont.get_nominal_glyph(ord('('))
    # (and drawn last, so on the left, opening the text read right to left)
    assert shaped.visualClusters() == [2, 1, 0]


def test_shaped_numbers_in_arabic(hbFont):
    # numbers in Arabic text are shaped and drawn left to right
    _requireGlyphs(hbFont, BEH + TEH)
    text = BEH + TEH + ' 12 ' + TEH + BEH
    shaped = ShapedText(hbFont, text, baseDir='R')
    assert shaped.visualClusters() == [7, 6, 5, 3, 4, 2, 1, 0]
    assert shaped.glyphs[3][0].index == hbFont.get_nominal_glyph(ord('1'))


def test_shaped_newline(hbFont):
    # '\n' isn't shaped, and paragraphs are shaped separately
    _requireGlyphs(hbFont, BEH)
    shaped = ShapedText(hbFont, BEH + BEH + '\n' + BEH, baseDir='R')
    assert shaped.glyphs[2] == [] and shaped.advances[2] == 0
    assert shaped.clusterStart == [0, 1, 2, 3]
    # (so the last letter is on its own, not joined to those before)
    alone = ShapedText(hbFont, BEH, baseDir='R')
    assert shaped.glyphs[3] == alone.glyphs[0]
    assert shaped.visualClusters(0, 3) == [2, 1, 0]
    assert shaped.visualClusters(3, 4) == [3]


def test_shaped_empty(hbFont):
    shaped = ShapedText(hbFont, '')
    assert len(shaped) == 0
    assert shaped.visualClusters() == []


def test_reshape(hbFont):
    # a word broken across lines is drawn as two words, so the letters either
    # side of the break are drawn as at the end and start of a word
    _requireGlyphs(hbFont, BEH + YEH + TEH)
    shaped = ShapedText(hbFont, BEH + YEH + TEH, baseDir='R')
    joined = shaped.glyphs[1]
    shaped.reshape(0, 2)
    shaped.reshape(2, 3)
    assert shaped.glyphs[1] != joined
    assert shaped.glyphs[:2] == ShapedText(hbFont, BEH + YEH).glyphs
    assert shaped.glyphs[2] == ShapedText(hbFont, TEH).glyphs[0]



def test_copy_reshaped(hbFont):
    # a copy can be shaped again in part, leaving the text it's a copy of as
    # it was (as `TextBox2` keeps shaped text to lay out again)
    _requireGlyphs(hbFont, LAM + ALEF + BEH)
    text = BEH + LAM + ALEF
    shaped = ShapedText(hbFont, text, baseDir='R')
    assert shaped.clusterEnds == [1, 3, 3]
    copy = shaped.copy()
    copy.reshape(1, 2)
    copy.reshape(2, 3)
    assert copy.clusterStart == [0, 1, 2]
    assert copy.clusterEnds == [1, 2, 3]
    fresh = ShapedText(hbFont, text, baseDir='R')
    assert shaped.clusterStart == fresh.clusterStart == [0, 1, 1]
    assert shaped.clusterEnds == [1, 3, 3]
    assert shaped.glyphs == fresh.glyphs != copy.glyphs
    assert shaped.advances == fresh.advances

def test_clusterEnds_follow_reshape(hbFont):
    # where clusters end is worked out once, and again when shaping again
    # changes the clusters (here, lam and alef shaped apart aren't a ligature)
    _requireGlyphs(hbFont, LAM + ALEF + BEH)
    shaped = ShapedText(hbFont, BEH + LAM + ALEF + '\n' + BEH, baseDir='R')
    assert shaped.clusterStart == [0, 1, 1, 3, 4]
    assert shaped.clusterEnds == [1, 3, 3, 4, 5]
    shaped.reshape(1, 2)
    shaped.reshape(2, 3)
    assert shaped.clusterStart == [0, 1, 2, 3, 4]
    assert shaped.clusterEnds == [1, 2, 3, 4, 5]
    assert [shaped.clusterEnd(i) for i in range(5)] == [1, 2, 3, 4, 5]



def test_shaped_isolate(hbFont):
    # text read left to right in an isolate in text read right to left is
    # shaped and drawn left to right, where the isolate is
    _requireGlyphs(hbFont, HE_ALEF + HE_BET)
    text = HE_ALEF + ' ' + LRI + 'ab' + PDI + ' ' + HE_BET
    shaped = ShapedText(hbFont, text, baseDir='R')
    assert shaped.levels == [1, 1, 1, 2, 2, 1, 1, 1]
    # (right to left: bet, space, PDI, then 'ab' left to right, LRI, space,
    # alef)
    assert shaped.visualClusters() == [7, 6, 5, 3, 4, 2, 1, 0]


@pytest.mark.parametrize('text', [
    BEH + FATHA + YEH + KASRA + TEH + SHADDA,
    LAM + ALEF + BEH + SHADDA + FATHA + TEH,
    HE_ALEF + 'ָ' + HE_BET + 'ּ' + HE_GIMEL,  # (with niqqud)
    # (one glyph to each character, in either direction)
    BEH + YEH + TEH + ' ' + BEH + TEH,
    HE_ALEF + HE_BET + HE_GIMEL,
    'AVAV office',
])
def test_shaped_matches_plain_shaping(hbFont, text):
    # glyphs of a word are drawn just where HarfBuzz shaping the word on its
    # own puts them (as ShapedTextStim draws them, which looks right)
    _requireGlyphs(hbFont, text)
    shaped = ShapedText(hbFont, text, baseDir='R')
    drawn = []
    pen = 0.0
    for first in shaped.visualClusters():
        for glyph in shaped.glyphs[first]:
            drawn.append(
                (glyph.index, pen + glyph.xOffset, glyph.yOffset))
            pen += glyph.xAdvance

    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(hbFont, buf, {})
    expected = []
    pen = 0.0
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        expected.append(
            (info.codepoint, pen + pos.x_offset / 64, pos.y_offset / 64))
        pen += pos.x_advance / 64

    assert [g[0] for g in drawn] == [g[0] for g in expected]
    assert [v for g in drawn for v in g[1:]] == pytest.approx(
        [v for g in expected for v in g[1:]])


def _glyphsOf(shaped, start, end):
    """Glyph indices of characters `start` to `end` (excluded), in order."""
    return [glyph.index for i in range(start, end)
            for glyph in shaped.glyphs[i]]


def _plainAdvance(hbFont, text, features):
    """How far HarfBuzz shaping `text` on its own, left to right, takes the
    pen."""
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    buf.direction = 'ltr'
    hb.shape(hbFont, buf, features)
    return sum(pos.x_advance for pos in buf.glyph_positions) / 64


def test_shaped_features_by_direction(hbFont):
    # features switched off for runs read left to right (e.g. kerning and
    # ligatures in Latin text) are still used in runs read right to left in
    # the same text (e.g. Arabic ligatures, which it needs), and the other
    # way round
    allah = ALEF + LAM + LAM + HEH
    _requireGlyphs(hbFont, 'AV' + allah)
    text = 'AVAV ' + allah
    latin, arabic = (0, 4), (5, 9)
    usual = ShapedText(hbFont, text)
    assert usual.levels == [0] * 5 + [1] * 4
    unkerned = _plainAdvance(hbFont, 'AVAV', {'kern': False})
    if sum(usual.advances[slice(*latin)]) == pytest.approx(unkerned):
        pytest.skip("font doesn't kern 'AV'")
    if len(_glyphsOf(usual, *arabic)) == 4:
        pytest.skip("font has no ligature for Allah")

    shaped = ShapedText(hbFont, text, ltrFeatures={'kern': False, 'liga': False})
    # Latin isn't kerned
    assert sum(shaped.advances[slice(*latin)]) == pytest.approx(unkerned)
    # Arabic is shaped as usual (the ligature, with its one glyph)
    assert _glyphsOf(shaped, *arabic) == _glyphsOf(usual, *arabic)
    assert shaped.advances[slice(*arabic)] == usual.advances[slice(*arabic)]
    # as it still is when shaped again (as a word broken across lines is)
    shaped.reshape(*arabic)
    assert _glyphsOf(shaped, *arabic) == _glyphsOf(usual, *arabic)

    shaped = ShapedText(hbFont, text, rtlFeatures={'kern': False, 'liga': False})
    # the ligature is split
    assert len(_glyphsOf(shaped, *arabic)) == 4
    # Latin is shaped as usual (kerned)
    assert shaped.advances[slice(*latin)] == usual.advances[slice(*latin)]


def test_shaped_features_numbers_in_arabic(hbFont):
    # numbers in right-to-left text are read left to right, so are shaped
    # with the features for that
    _requireGlyphs(hbFont, BEH + '1')
    text = BEH + ' 11 ' + BEH
    number = (2, 4)
    kerned = _plainAdvance(hbFont, '11', {})
    unkerned = _plainAdvance(hbFont, '11', {'kern': False})
    if kerned == pytest.approx(unkerned):
        pytest.skip("font doesn't kern '11'")
    shaped = ShapedText(hbFont, text, baseDir='R', ltrFeatures={'kern': False})
    assert shaped.levels == [1, 1, 2, 2, 1, 1]
    assert sum(shaped.advances[slice(*number)]) == pytest.approx(unkerned)
    shaped = ShapedText(hbFont, text, baseDir='R', rtlFeatures={'kern': False})
    assert sum(shaped.advances[slice(*number)]) == pytest.approx(kerned)


# --- scripts -----------------------------------------------------------------

# 'vigyan' (science) in Devanagari: its vowel sign i (ि) is typed after va (व)
# but drawn before it, and ja + virama + nya (ज्ञ) is a conjunct
VIGYAN = 'विज्ञान'
DANDA = '।'


@pytest.mark.parametrize('text, start, end, expected', [
    # all in one script, or none
    ('abc def', 0, 7, [(0, 7, 'Latn')]),
    ('12, 3.', 0, 6, [(0, 6, None)]),
    (VIGYAN + DANDA, 0, 8, [(0, 8, 'Deva')]),
    # characters in no script of their own go with the run before them...
    ('Py ' + VIGYAN + DANDA, 0, 11, [(0, 3, 'Latn'), (3, 11, 'Deva')]),
    # ...or the one after them, at the start
    ('1. ' + VIGYAN + ' Py', 0, 13, [(0, 11, 'Deva'), (11, 13, 'Latn')]),
    # combining marks go with the letter they're on
    ('e\u0301 ' + VIGYAN, 0, 10, [(0, 3, 'Latn'), (3, 10, 'Deva')]),
    # scripts read the same way (so at the same level) are split too
    (HE_ALEF + HE_BET + ' ' + BEH + TEH, 0, 5,
     [(0, 3, 'Hebr'), (3, 5, 'Arab')]),
    # only the characters asked about
    ('Py ' + VIGYAN + DANDA, 3, 11, [(3, 11, 'Deva')]),
    ('Py ' + VIGYAN + DANDA, 1, 5, [(1, 3, 'Latn'), (3, 5, 'Deva')]),
])
def test_scriptRuns(text, start, end, expected):
    assert shaping._scriptRuns(text, start, end) == expected


@pytest.fixture(scope='module')
def devanagariFont():
    """HarfBuzz font with Devanagari glyphs at 40 pixels, of one of a few
    fonts which have them, or the test is skipped."""
    from psychopy.tools.fontmanager import FontManager, GLFont

    fonts = FontManager()
    for name in ('Noto Sans Devanagari', 'Nirmala UI', 'Kohinoor Devanagari',
                 'Devanagari Sangam MN', 'Lohit Devanagari', 'Mangal'):
        # (a font which isn't there gives another, which may have none)
        for font in fonts.getFontsMatching(name):
            hbFont = GLFont(font.path, 40).hbFont
            if all(hbFont.get_nominal_glyph(ord(char)) for char in VIGYAN):
                return hbFont
    pytest.skip("no font with Devanagari glyphs")


T, F = True, False


@pytest.mark.parametrize('text, expected', [
    # no marks, so a grapheme starts at every index
    ('', None),
    ('abc', None),
    (LAM + ALEF, None),
    # a letter and a vowel sign or marks on it
    ('हि', [T, F, T]),
    ('में', [T, F, F, T]),
    (BEH + FATHA + TEH, [T, F, T, T]),
    # consonants joined by a virama, and a vowel sign on them
    ('क्ष', [T, F, F, T]),
    ('स्थिति', [T, F, F, F, T, F, T]),
    ('धर्म', [T, T, F, F, T]),
    # (with a ZWJ for the half form)
    ('क्\u200dष', [T, F, F, F, T]),
    # (but not in Tamil, whose virama doesn't join them)
    ('க்ஷ', [T, F, T, T]),
    # a mark at the start of the text or a line is a grapheme of its own
    ('\u0301a', [T, T, T]),
    ('a\n\u0301', [T, T, T, T]),
    # flags: regional indicators in pairs
    ('\U0001F1EC\U0001F1E7\U0001F1EB\U0001F1F7', [T, F, T, F, T]),
])
def test_graphemeStarts(text, expected):
    assert shaping.graphemeStarts(text) == expected


def test_shaped_graphemeStarts(hbFont):
    # shaped text has where its graphemes start, shared with copies (which
    # shaping again doesn't change)
    shaped = ShapedText(hbFont, BEH + FATHA + TEH, baseDir='R')
    assert shaped.graphemeStarts == [T, F, T, T]
    copy = shaped.copy()
    copy.reshape(0, 2)
    assert copy.graphemeStarts == [T, F, T, T]


def test_shaped_script_after_latin(devanagariFont):
    # Devanagari after a Latin word (in one run read left to right) is shaped
    # as Devanagari, as it is on its own, not as Latin
    alone = ShapedText(devanagariFont, VIGYAN)
    if len(_glyphsOf(alone, 0, 7)) == 7:
        pytest.skip("font has no Devanagari conjuncts")
    shaped = ShapedText(devanagariFont, 'Py ' + VIGYAN)
    assert shaped.levels == [0] * 10
    assert _glyphsOf(shaped, 3, 10) == _glyphsOf(alone, 0, 7)
    assert shaped.clusterStart[3:] == [i + 3 for i in alone.clusterStart]
    assert shaped.advances[3:] == alone.advances
    # Latin is shaped as Latin, as it is on its own
    assert shaped.glyphs[:3] == ShapedText(devanagariFont, 'Py ').glyphs
    # and still when shaped again (as a line broken after the Latin word is)
    shaped.reshape(0, 10)
    assert _glyphsOf(shaped, 3, 10) == _glyphsOf(alone, 0, 7)
