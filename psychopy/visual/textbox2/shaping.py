#!/usr/bin/env python
# -*- coding: utf-8 -*-

# Part of the PsychoPy library
# Copyright (C) 2002-2018 Jonathan Peirce (C) 2019-2026 Open Science Tools Ltd.
# Distributed under the terms of the GNU General Public License (GPL).

"""Shaping text for `TextBox2`, for scripts (e.g. Arabic and Hebrew) whose
characters aren't simply drawn one after another.

What's drawn for a character can depend on those around it: Arabic letters
join, so take a different form at the start, middle or end of a word, some
pairs (e.g. lam-alef) are drawn as one glyph, and where a diacritic goes
depends on the letter it's on. All of this is in the font's OpenType tables,
which HarfBuzz (as used by browsers, LibreOffice, Android...) reads to give the
glyphs to draw and where to draw each one: *shaping*.

Text which is read right to left may also contain text read left to right
(e.g. numbers, or a word in English), so the order characters are drawn in
along a line isn't the order they're stored (and typed) in. The Unicode
Bidirectional Algorithm (UAX #9) gives each character an embedding *level*
(odd for right to left, even for left to right), from which the order each
line is drawn in is worked out.

Text is shaped (`ShapedText`) and broken into lines in the order it's stored
in (its *logical* order), and then each line is reordered to be drawn left to
right (`ShapedText.visualOrder`, `ShapedText.visualClusters`), as lines must
be broken before they're reordered (a paragraph read right to left starts on
the right of its first line, not of its last).

Positions are in pixels at the size of the HarfBuzz font given (see
`psychopy.tools.fontmanager.GLFont.hbFont`).
"""

import re
import unicodedata
from collections import namedtuple
from itertools import repeat

import uharfbuzz as hb
from bidi import algorithm as _bidi

__all__ = ['ShapedGlyph', 'ShapedText', 'bidiLevels', 'graphemeStarts',
           'reorderLine']

# HarfBuzz positions are in 1/64ths of a pixel when its font is scaled by 64
# times the pixel size (as `GLFont.hbFont` is, like FreeType's 26.6 values)
_HB_UNITS = 64.0

# bidi classes which rule L1 sets back to the paragraph level when they end a
# line or come before a segment or paragraph separator (white space and
# isolates, and the explicit formatting characters rule X9 takes out)
_L1_TRAILING = {
    'WS', 'FSI', 'LRI', 'RLI', 'PDI',
    'BN', 'LRE', 'RLE', 'LRO', 'RLO', 'PDF',
}
_L1_SEPARATORS = {'S', 'B'}

# bidi classes which can put a character of a paragraph read left to right
# at a level other than 0: those read right to left (and Arabic numbers), and
# explicit embeddings, overrides and isolates (see `_allAtLevelZero`)
_NOT_PLAIN_LTR = frozenset({
    'R', 'AL', 'AN',
    'LRE', 'RLE', 'LRO', 'RLO', 'PDF', 'LRI', 'RLI', 'FSI', 'PDI',
})

# bidi classes of the characters which start an isolate
_ISOLATE_INITIATORS = frozenset({'LRI', 'RLI', 'FSI'})
# the only characters which start or end one (LRI, RLI, FSI and PDI)
_ISOLATE_CHARS = '\u2066\u2067\u2068\u2069'
# a neutral character (bidi class ON) which isolate characters are resolved as
# (see `_resolveLevels`)
_NEUTRAL = '\ufffc'

ShapedGlyph = namedtuple('ShapedGlyph', ['index', 'xAdvance', 'xOffset', 'yOffset'])
# (makes a ShapedGlyph from a tuple of its values, skipping the Python
# `__new__` of the named tuple, for speed)
_newTuple = tuple.__new__
ShapedGlyph.__doc__ = """A glyph given by shaping text, in pixels.

Attributes
----------
index : int
    Index of the glyph in the font (see `GLFont.glyphByIndex`).
xAdvance : float
    How far the glyph takes the pen along (to the right).
xOffset, yOffset : float
    Where the glyph is drawn relative to the pen (e.g. a diacritic moved onto
    the letter it's on), y being up.
"""


def _charScript(char):
    """The script a character is in, as HarfBuzz has it: its ISO 15924 tag
    (e.g. 'Latn', 'Deva', 'Arab'), or None for one used with any script
    (spaces, digits, punctuation, ZWJ...: Unicode's Common script) or which
    takes the script of the character before it (combining marks: Inherited).
    """
    try:
        return _charScripts[char]
    except KeyError:
        buf = hb.Buffer()
        buf.add_str(char)
        buf.guess_segment_properties()
        script = _charScripts[char] = buf.script
        return script


# script of each character asked about (see `_charScript`)
_charScripts = {}


def _scriptRuns(text, start, end):
    """Split characters `start` to `end` (excluded) of the text into runs of
    one script each, which HarfBuzz shapes as that script (e.g. Devanagari
    after a Latin word, which shaped as Latin wouldn't have its conjuncts or
    its vowel signs moved).

    Characters in no script of their own (see `_charScript`) go with the run
    before them, or with the one after them at the start, so a run is in no
    script only if none of its characters are.

    Returns
    -------
    list[tuple]
        Start, end (excluded) and script (`str` or None) of each run, in
        order.
    """
    scripts = set(map(_charScript, set(text[start:end])))
    scripts.discard(None)
    if len(scripts) <= 1:
        # (all in one script, as most text is)
        return [(start, end, scripts.pop() if scripts else None)]
    runs = []
    runStart = start
    current = None
    for i in range(start, end):
        script = _charScript(text[i])
        if script is None or script == current:
            continue
        if current is not None:
            runs.append((runStart, i, current))
            runStart = i
        current = script
    runs.append((runStart, end, current))
    return runs


# viramas which join the consonants either side of them into one grapheme
# (Unicode's InCB=Linker: Devanagari, Bengali, Gujarati, Oriya, Telugu and
# Malayalam), and the consonants of those scripts (InCB=Consonant), by where
# they are in their script's block (each 128 characters, from U+0900)
_LINKERS = frozenset('\u094d\u09cd\u0acd\u0b4d\u0c4d\u0d4d')
_LINKER_BLOCKS = frozenset(ord(char) & ~0x7f for char in _LINKERS)
_CONSONANT_OFFSETS = frozenset(range(0x15, 0x3b)) | frozenset(range(0x58, 0x60))
_CONSONANT_EXTRA = frozenset(
    '\u0978\u0979\u097a\u097b\u097c\u097d\u097e\u097f\u09f0\u09f1\u0b71')


def _graphemeKind(char):
    """What a character is to grapheme boundaries (see `graphemeStarts`):
    'extend' (a combining mark, ZWJ, ZWNJ...), 'spacing' (a vowel sign
    which takes up space, e.g. Devanagari ा), 'linker' (a virama which joins
    consonants), 'consonant' (one it joins), 'ri' (a regional indicator, two
    of which are a flag), 'control' (e.g. '\\n', or an invisible formatting
    character) or 'other'."""
    try:
        return _graphemeKinds[char]
    except KeyError:
        pass
    code = ord(char)
    category = unicodedata.category(char)
    if char in _LINKERS:
        kind = 'linker'
    elif (category in ('Mn', 'Me') or char in '\u200c\u200d'
            or 0x1f3fb <= code <= 0x1f3ff  # (emoji skin tones)
            or 0xe0020 <= code <= 0xe007f):  # (emoji tags)
        kind = 'extend'
    elif category == 'Mc' or char in '\u0e33\u0eb3':  # (Thai and Lao am)
        kind = 'spacing'
    elif category in ('Cc', 'Cf', 'Zl', 'Zp'):
        kind = 'control'
    elif 0x1f1e6 <= code <= 0x1f1ff:
        kind = 'ri'
    elif category == 'Lo' and (code & ~0x7f) in _LINKER_BLOCKS and (
            (code & 0x7f) in _CONSONANT_OFFSETS or char in _CONSONANT_EXTRA):
        kind = 'consonant'
    else:
        kind = 'other'
    _graphemeKinds[char] = kind
    return kind


# what each character asked about is to grapheme boundaries (see
# `_graphemeKind`)
_graphemeKinds = {}

# kinds of character which don't start a grapheme (after another character)
_CONTINUING = frozenset({'extend', 'spacing', 'linker', 'ri'})


def graphemeStarts(text):
    """Where each grapheme of the text starts: each character as a reader
    sees it, which is where a caret can go between characters. A grapheme is
    a character with any marks on it (e.g. Devanagari हि, ha with the vowel
    sign i, or Arabic بَ, beh with a fatha), or consonants joined by a virama
    (e.g. क्ष), or a flag (two regional indicators).

    These are the extended grapheme clusters of Unicode (UAX #29), with rule
    GB9c for consonants joined by a virama, worked out from the Unicode
    category of each character (as the grapheme cluster break property isn't
    in `unicodedata`). Prepended characters (e.g. U+0600) and conjoining
    Korean jamo (but not syllables, which are one character) aren't joined to
    what's after them, and an emoji joined by ZWJ to the one before it is a
    grapheme of its own.

    Parameters
    ----------
    text : str
        The text.

    Returns
    -------
    list[bool] or None
        Whether a grapheme starts at each index of the text, and at its end
        (so `len(text) + 1` values), or None if one starts at every index (as
        in most text, with no marks).
    """
    distinct = set(text)
    continuing = [char for char in distinct
                  if _graphemeKind(char) in _CONTINUING]
    if not continuing:
        return None
    kinds = _graphemeKinds
    n = len(text)
    starts = [True] * (n + 1)
    # each run of characters which can continue a grapheme (marks, viramas
    # and regional indicators): any other character starts one, other than a
    # consonant after a virama joining it to a consonant before it. A run
    # starts as the character before it leaves things, as those between runs
    # are consonants, controls and others, each of which does so on its own.
    runs = re.compile('[{}]+'.format(re.escape(''.join(sorted(continuing)))))
    for match in runs.finditer(text):
        start, end = match.span()
        if start:
            previous = kinds[text[start - 1]]
        else:
            previous = 'control'  # (as at the start of the text)
        # (1 after a consonant, 2 after a consonant and a virama)
        conjunct = 1 if previous == 'consonant' else 0
        flags = 0  # (regional indicators in a row)
        for i in range(start, end):
            kind = kinds[text[i]]
            # (a mark after a control, e.g. at the start of a line, or the
            # first of a pair of regional indicators, starts one)
            if previous != 'control' and (kind != 'ri' or flags % 2):
                starts[i] = False
            if kind == 'linker':
                conjunct = 2 if conjunct else 0
            elif kind != 'extend':
                conjunct = 0
            flags = flags + 1 if kind == 'ri' else 0
            previous = kind
        if conjunct == 2 and end < n and kinds[text[end]] == 'consonant':
            starts[end] = False
    return starts


def _paragraphs(text):
    """Start and end (excluding the '\\n') of each paragraph of the text."""
    start = 0
    end = text.find('\n')
    while end >= 0:
        yield start, end
        start = end + 1
        end = text.find('\n', start)
    yield start, len(text)


def _baseLevel(baseDir, text=''):
    """Paragraph level for a direction ('L', 'R' or None to find it from the
    first strongly directional character of `text`, as rule P2 does)."""
    if baseDir is None:
        return _firstStrongLevel(text)
    return _bidi.PARAGRAPH_LEVELS[baseDir.upper()]


def _firstStrongLevel(text, start=0, inIsolate=False):
    """1 if the first strongly directional character of `text` from `start`
    is read right to left, else 0 (rules P2 and P3): characters inside
    isolates are skipped, and, `inIsolate` (as for the text of an FSI), a PDI
    closing the isolate the search started in ends it."""
    bidirectional = unicodedata.bidirectional
    depth = 0  # (isolates the search is in)
    for i in range(start, len(text)):
        bidiClass = bidirectional(text[i])
        if bidiClass in _ISOLATE_INITIATORS:
            depth += 1
        elif bidiClass == 'PDI':
            if depth:
                depth -= 1
            elif inIsolate:
                break
        elif depth:
            continue
        elif bidiClass == 'L':
            return 0
        elif bidiClass in ('R', 'AL'):
            return 1

    return 0


def bidiLevels(text, baseDir=None):
    """Get the embedding level of each character of some text, by the Unicode
    Bidirectional Algorithm (UAX #9, up to rule I2).

    Each paragraph (split by '\\n') has its own level, which a '\\n' takes.
    Explicit formatting characters (e.g. RLE, PDF), which the algorithm takes
    out, take the level of the character before them (or after, at the start).

    Parameters
    ----------
    text : str
        Text in logical order (as typed).
    baseDir : str or None
        Direction of each paragraph: 'L' (left to right), 'R' (right to left),
        or None to find it from the first strongly directional character of
        each paragraph (left to right if there are none).

    Returns
    -------
    levels : list[int]
        Level of each character: odd for right to left, even for left to right.
    baseLevels : list[int]
        Level of the paragraph each character is in (0 or 1).
    """
    levels = [0] * len(text)
    baseLevels = [0] * len(text)
    for start, end in _paragraphs(text):
        para = text[start:end]
        base = _baseLevel(baseDir, para)
        baseLevels[start:end] = [base] * (end - start)
        if end < len(text):
            levels[end] = baseLevels[end] = base  # (the '\n')
        if not para or (base == 0 and _allAtLevelZero(para)):
            continue  # (levels are 0 already)
        levels[start:end] = _resolveLevels(para, base)

    return levels, baseLevels


def _allAtLevelZero(para):
    """Whether every character of a paragraph read left to right is at level
    0, without going through the algorithm: when none is read right to left
    (nor is an Arabic number), and there are no explicit embeddings,
    overrides or isolates, everything is left to right (numbers and neutrals
    by rules W7 and N1, N2: there's only left-to-right text around them)."""
    bidirectional = unicodedata.bidirectional
    return not any(bidirectional(char) in _NOT_PLAIN_LTR
                   for char in set(para))


def _isolates(para):
    """The isolates of a paragraph (LRI, RLI or FSI ... PDI) which aren't in
    others: a list of (index of its initiator, index of the PDI closing it,
    or None if nothing does, as it's open to the end of the paragraph,
    whether its text is read right to left, an FSI's by the first strongly
    directional character in it, as rule P2 finds it)."""
    if not any(char in para for char in _ISOLATE_CHARS):
        return []
    bidirectional = unicodedata.bidirectional
    isolates = []
    depth = 0  # (isolates open)
    for i, char in enumerate(para):
        bidiClass = bidirectional(char)
        if bidiClass in _ISOLATE_INITIATORS:
            if not depth:
                start = i
                if bidiClass == 'FSI':
                    rtl = bool(_firstStrongLevel(para, i + 1, inIsolate=True))
                else:
                    rtl = bidiClass == 'RLI'
            depth += 1
        elif bidiClass == 'PDI' and depth:
            depth -= 1
            if not depth:
                isolates.append((start, i, rtl))
    if depth:
        isolates.append((start, None, rtl))

    return isolates


def _resolveLevels(para, base):
    """Level of each character of a paragraph (with no '\\n') at a base
    level (0 or 1), by the Unicode Bidirectional Algorithm, up to rule I2
    (see `bidiLevels`).

    python-bidi's algorithm doesn't take isolates (LRI, RLI or FSI ... PDI),
    so they're resolved as the algorithm resolves them: the text around an
    isolate sees it as neutral characters (its initiator and PDI, which are
    at the level of the text around them, rule X5a-c and X6a), and its text
    is resolved on its own (rule BD13), at the next level up in its
    direction (as for a paragraph of its own in that direction, whose levels
    are then moved up by a multiple of 2, which changes nothing else).
    """
    isolates = _isolates(para)
    if not isolates:
        # (any PDI has no isolate to close, so is neutral, U+2069 being the
        # only character which is a PDI)
        if '\u2069' in para:
            para = para.replace('\u2069', _NEUTRAL)
        return _resolveWithoutIsolates(para, base)
    # the text around the isolates, with each isolate's initiator and PDI (or
    # one with no isolate to close) as a neutral character, and where in the
    # paragraph each of its characters is
    bidirectional = unicodedata.bidirectional
    outside = []
    where = []
    pos = 0
    for start, end, _ in isolates + [(len(para), None, None)]:
        for i in range(pos, start):
            unmatched = bidirectional(para[i]) == 'PDI'
            outside.append(_NEUTRAL if unmatched else para[i])
            where.append(i)
        if start == len(para):
            break
        outside.append(_NEUTRAL)
        where.append(start)
        if end is None:
            break
        outside.append(_NEUTRAL)
        where.append(end)
        pos = end + 1
    levels = [0] * len(para)
    outsideLevels, explicitLevels = _resolveWithoutIsolates(
        ''.join(outside), base, explicit=True)
    for k, i in enumerate(where):
        levels[i] = outsideLevels[k]
    # the text of each isolate, a level up from where it is
    for start, end, rtl in isolates:
        explicit = explicitLevels[where.index(start)]
        inner = (explicit + 1) | 1 if rtl else (explicit + 2) & ~1
        end = len(para) if end is None else end
        if start + 1 < end:
            levels[start + 1:end] = [
                level + inner - rtl
                for level in _resolveLevels(para[start + 1:end], int(rtl))]

    return levels


def _resolveWithoutIsolates(para, base, explicit=False):
    """Resolve the levels of a paragraph with no isolates (see
    `_resolveLevels`) by python-bidi's algorithm.

    Returns
    -------
    levels : list[int]
        Level of each character. Explicit formatting characters (e.g. RLE),
        which the algorithm takes out, take the level of the character before
        them (or after, at the start).
    explicitLevels : list[int or None]
        Only if `explicit`: embedding level of each character from the
        explicit embeddings and overrides (rules X1-X8), before its type is
        resolved (None for those taken out).
    """
    # python-bidi's steps, as `get_display` takes them, up to reordering
    storage = _bidi.get_empty_storage()
    storage['base_level'] = base
    storage['base_dir'] = ('L', 'R')[base]
    _bidi.get_embedding_levels(para, storage, False, False)
    # (X9 takes characters out, so which they are is noted first)
    for i, char in enumerate(storage['chars']):
        char['index'] = i
    _bidi.explicit_embed_and_overrides(storage, False)
    if explicit:
        explicitLevels = [None] * len(para)
        for char in storage['chars']:
            explicitLevels[char['index']] = char['level']
    _bidi.resolve_weak_types(storage, False)
    _bidi.resolve_neutral_types(storage, False)
    _bidi.resolve_implicit_levels(storage, False)
    resolved = [None] * len(para)
    for char in storage['chars']:
        resolved[char['index']] = char['level']
    # characters taken out take the level of those before them
    last = next((lvl for lvl in resolved if lvl is not None), base)
    for i, lvl in enumerate(resolved):
        if lvl is None:
            resolved[i] = last
        else:
            last = lvl
    if explicit:
        return resolved, explicitLevels

    return resolved


def reorderLine(text, levels, baseLevel, start=0, end=None):
    """Get the order to draw the characters of a line in, left to right (by
    rules L1 and L2 of the Unicode Bidirectional Algorithm).

    Parameters
    ----------
    text : str
        Text the line is part of, in logical order.
    levels : list[int]
        Level of each character of the text (see `bidiLevels`).
    baseLevel : int
        Level of the paragraph the line is in.
    start, end : int
        Where the line starts and ends in the text (end excluded). By default,
        the whole text.

    Returns
    -------
    list[int]
        Indices (in the text) of the characters of the line, left to right.
    """
    if end is None:
        end = len(text)
    lineLevels = list(levels[start:end])
    if lineLevels and min(lineLevels) == baseLevel == max(lineLevels):
        # (all at the paragraph level, which rule L1 doesn't change, so only
        # a line read right to left is reversed, by rule L2)
        if baseLevel % 2:
            return list(range(end - 1, start - 1, -1))
        return list(range(start, end))
    # L1: separators, and white space (and isolates) before them or at the
    # end of the line, are at the paragraph level
    trailing = True  # (the end of the line is like a separator)
    for i in range(end - 1, start - 1, -1):
        bidiClass = unicodedata.bidirectional(text[i])
        if bidiClass in _L1_SEPARATORS:
            lineLevels[i - start] = baseLevel
            trailing = True
        elif trailing and bidiClass in _L1_TRAILING:
            lineLevels[i - start] = baseLevel
        else:
            trailing = False
    # L2: from the highest level down to the lowest odd one, reverse each run
    # of characters at that level or higher
    order = list(range(start, end))
    if not order:
        return order
    highest = max(lineLevels)
    lowestOdd = min(lvl for lvl in lineLevels) | 1
    for level in range(highest, lowestOdd - 1, -1):
        i = 0
        while i < len(order):
            if lineLevels[i] >= level:
                j = i
                while j < len(order) and lineLevels[j] >= level:
                    j += 1
                order[i:j] = order[i:j][::-1]
                lineLevels[i:j] = lineLevels[i:j][::-1]
                i = j
            else:
                i += 1

    return order


class ShapedText:
    """Text shaped by HarfBuzz, character by character in logical order.

    Each run of characters at the same embedding level (see `bidiLevels`) and
    in the same script (see `_scriptRuns`) in each paragraph is shaped in its
    direction, as that script. Characters are grouped into
    *clusters*: usually a cluster is one character (diacritics included, which
    are clusters of their own), but characters drawn as one glyph (e.g. the
    lam-alef ligature) are one cluster. The glyphs of each cluster, and how
    far it takes the pen along, are with its first character (in logical
    order); the other characters of a cluster have none.

    '\\n' characters aren't shaped: they have no glyphs and take the pen no
    further along.

    Parameters
    ----------
    hbFont : uharfbuzz.Font
        Font to shape the text with (see `GLFont.hbFont`).
    text : str
        Text in logical order (as typed).
    baseDir : str or None
        Direction of each paragraph (see `bidiLevels`).
    language : str or None
        BCP 47 language tag (e.g. 'ar', 'fa', 'ur'), which some fonts draw some
        characters differently for. If None, HarfBuzz guesses it.
    ltrFeatures : dict or None
        OpenType features to switch on or off (e.g. ``{'liga': False}``) in
        runs read left to right (those at an even level, including numbers
        in right-to-left text). E.g. ``{'kern': False, 'liga': False}`` lays
        out Latin text as one glyph after another, while Arabic in the same
        text is still joined and has its ligatures (which it needs to be
        read). Features not given are as HarfBuzz has them by default.
    rtlFeatures : dict or None
        OpenType features to switch on or off in runs read right to left
        (those at an odd level).

    Attributes
    ----------
    text : str
        The text.
    levels : list[int]
        Embedding level of each character.
    baseLevels : list[int]
        Level of the paragraph each character is in.
    clusterStart : list[int]
        Index of the first character of each character's cluster.
    advances : list[float]
        How far each cluster takes the pen along, in pixels, given for its
        first character (0 for the others).
    glyphs : list[list[ShapedGlyph]]
        Glyphs of each cluster, left to right, given for its first character
        (empty for the others).
    graphemeStarts : list[bool] or None
        Whether a grapheme (a character as a reader sees it, e.g. one with
        marks on it) starts at each index of the text, and at its end, or None
        if one starts at every index (see `graphemeStarts`). A grapheme can
        be in more than one cluster (e.g. a letter and a diacritic), and a
        cluster can have more than one (e.g. lam-alef).
    """

    def __init__(self, hbFont, text, baseDir=None, language=None,
                 ltrFeatures=None, rtlFeatures=None):
        self.hbFont = hbFont
        self.text = text
        self.language = language
        self.ltrFeatures = dict(ltrFeatures or {})
        self.rtlFeatures = dict(rtlFeatures or {})
        self.levels, self.baseLevels = bidiLevels(text, baseDir=baseDir)
        self.graphemeStarts = graphemeStarts(text)
        n = len(text)
        self.clusterStart = list(range(n))
        self.advances = [0.0] * n
        self.glyphs = [[] for _ in range(n)]
        self._clusterEnds = None  # (see `clusterEnds`)
        levels = self.levels
        for start, end in _paragraphs(text):
            if start == end:
                continue
            if levels[start:end].count(levels[start]) == end - start:
                # (a paragraph all at one level, e.g. all left to right, is
                # one run)
                self._shapeRuns(start, end)
                continue
            # each run of characters at the same level
            runStart = start
            for i in range(start + 1, end + 1):
                if i == end or levels[i] != levels[runStart]:
                    self._shapeRuns(runStart, i)
                    runStart = i

    def __len__(self):
        return len(self.text)

    def copy(self):
        """A copy of the shaped text, which can be shaped again in part (see
        `reshape`) leaving this as it is.

        Returns
        -------
        ShapedText
            The copy (sharing what shaping again doesn't change: the levels,
            and the glyphs of each cluster, which are replaced rather than
            changed).
        """
        other = ShapedText.__new__(ShapedText)
        other.__dict__.update(self.__dict__)
        other.clusterStart = list(self.clusterStart)
        other.advances = list(self.advances)
        other.glyphs = list(self.glyphs)

        return other

    def _shapeRuns(self, start, end):
        """Shape characters `start` to `end` (excluded), all at the same
        level, each run of them in one script on its own (see
        `_scriptRuns`)."""
        for runStart, runEnd, script in _scriptRuns(self.text, start, end):
            self._shape(runStart, runEnd, script)

    def _shape(self, start, end, script=None):
        """Shape characters `start` to `end` (excluded), all at the same level
        and in one script (`script`, an ISO 15924 tag, or None for HarfBuzz to
        guess), as text on their own (so what's either side of them doesn't
        change how they're drawn), and store their clusters."""
        if start >= end:
            return
        buf = hb.Buffer()
        buf.add_str(self.text[start:end])
        buf.guess_segment_properties()
        if script is not None:
            buf.script = script
        rtl = self.levels[start] % 2
        buf.direction = 'rtl' if rtl else 'ltr'
        if self.language is not None:
            buf.language = self.language
        # each character its own cluster (diacritics included), other than
        # those drawn together, with clusters in order along the run
        buf.cluster_level = hb.BufferClusterLevel.MONOTONE_CHARACTERS
        hb.shape(self.hbFont, buf,
                 self.rtlFeatures if rtl else self.ltrFeatures)
        self._clusterEnds = None  # (clusters change)
        infos = buf.glyph_infos or []
        positions = buf.glyph_positions or []
        clusters = [info.cluster for info in infos]
        size = end - start
        if len(clusters) == size and (
                clusters == list(range(size - 1, -1, -1)) if rtl
                else clusters == list(range(size))):
            # each character drawn with one glyph of its own (most text), so
            # each is a cluster, and the glyphs are in order (backwards, if
            # read right to left, as they come left to right)
            if rtl:
                infos = infos[::-1]
                positions = positions[::-1]
            advances = [pos.x_advance / _HB_UNITS for pos in positions]
            self.clusterStart[start:end] = range(start, end)
            self.advances[start:end] = advances
            self.glyphs[start:end] = [
                [glyph] for glyph in map(_newTuple, repeat(ShapedGlyph), zip(
                    [info.codepoint for info in infos], advances,
                    [pos.x_offset / _HB_UNITS for pos in positions],
                    [pos.y_offset / _HB_UNITS for pos in positions]))]
            return
        # clear what was there (e.g. when shaped again, see `reshape`)
        for i in range(start, end):
            self.clusterStart[i] = i
            self.advances[i] = 0.0
            self.glyphs[i] = []
        # glyphs come left to right, those of a cluster together
        clusters = []
        for info, pos in zip(infos, positions):
            first = start + info.cluster
            self.glyphs[first].append(ShapedGlyph(
                info.codepoint,
                pos.x_advance / _HB_UNITS,
                pos.x_offset / _HB_UNITS,
                pos.y_offset / _HB_UNITS,
            ))
            self.advances[first] += pos.x_advance / _HB_UNITS
            clusters.append(first)
        # characters from one cluster's first to the next are in it
        firsts = sorted(set(clusters))
        for k, first in enumerate(firsts):
            last = firsts[k + 1] if k + 1 < len(firsts) else end
            for i in range(first, last):
                self.clusterStart[i] = first
        # (characters before the first cluster, which HarfBuzz doesn't give)
        for i in range(start, firsts[0] if firsts else end):
            self.clusterStart[i] = i

    def reshape(self, start, end):
        """Shape some of the text again as if it were on its own, e.g. the two
        parts of a word broken across lines, so that letters either side of
        the break are drawn as at the end and start of a word.

        Parameters
        ----------
        start, end : int
            Where the text to shape again starts and ends (end excluded).
            Should start and end at clusters (see `clusterStart`).
        """
        runStart = start
        for i in range(start + 1, end + 1):
            if (i == end or self.text[i] == '\n'
                    or self.levels[i] != self.levels[runStart]):
                if self.text[runStart] != '\n':
                    self._shapeRuns(runStart, i)
                runStart = i

    @property
    def clusterEnds(self):
        """Index after the last character of the cluster each character is
        in (`list[int]`), worked out once for the clusters as they are (the
        characters of a cluster are together, from its first)."""
        if self._clusterEnds is None:
            n = len(self.text)
            ends = [n] * n
            clusterStart = self.clusterStart
            end = n
            for i in range(n - 1, -1, -1):
                ends[i] = end
                if clusterStart[i] == i:
                    end = i
            self._clusterEnds = ends
        return self._clusterEnds

    def clusterEnd(self, i):
        """Index after the last character of the cluster character `i` is in."""
        return self.clusterEnds[i]

    def visualOrder(self, start=0, end=None):
        """Get the order to draw the characters of a line in, left to right.

        Parameters
        ----------
        start, end : int
            Where the line starts and ends in the text (end excluded). By
            default, the whole text (which should then be one line).

        Returns
        -------
        list[int]
            Indices of the characters of the line, left to right.
        """
        if end is None:
            end = len(self.text)
        if start >= end:
            return []
        return reorderLine(self.text, self.levels, self.baseLevels[start],
                           start=start, end=end)

    def visualClusters(self, start=0, end=None):
        """Get the clusters of a line, left to right, as the index of the first
        character of each (which its glyphs are given for).

        Parameters
        ----------
        start, end : int
            Where the line starts and ends in the text (end excluded), at
            clusters. By default, the whole text.

        Returns
        -------
        list[int]
            Index of the first character of each cluster, left to right.
        """
        if end is None:
            end = len(self.text)
        if start < end:
            baseLevel = self.baseLevels[start]
            if self.levels[start:end].count(baseLevel) == end - start:
                # (all at the paragraph level, so in order, or backwards if
                # read right to left, see `reorderLine`: the characters of a
                # cluster are together, so each cluster is where its
                # characters' run of the same `clusterStart` is)
                starts = self.clusterStart[start:end]
                if baseLevel % 2:
                    starts.reverse()
                return [first for first, before in zip(starts, [-1] + starts)
                        if first != before]
        clusters = []
        seen = set()
        for i in self.visualOrder(start, end):
            first = self.clusterStart[i]
            if first not in seen:
                seen.add(first)
                clusters.append(first)

        return clusters
