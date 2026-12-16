#!/usr/bin/env python
# -*- coding: utf-8 -*-
# -----------------------------------------------------------------------------
#
#  FreeType high-level python API - Copyright 2011-2015 Nicolas P. Rougier
#  Distributed under the terms of the new BSD license.
#
# -----------------------------------------------------------------------------
r"""
TextBox2 provides a combination of features from TextStim and TextBox and then
some more added:

    - fast like TextBox (TextStim is pyglet-based and slow)
    - provides for fonts that aren't monospaced (unlike TextBox)
    - adds additional options to use <b>bold<\b>, <i>italic<\i>, <c=#ffffff>color</c> tags in text

"""
from ast import literal_eval

import ctypes
import numpy as np
import sys
from arabic_reshaper import ArabicReshaper
import psychopy.tools.opengl as gl
from bidi import algorithm as bidi
import re
import weakref

from ..aperture import Aperture
from ..basevisual import (
    BaseVisualStim, ColorMixin, ContainerMixin, WindowMixin, DraggingMixin, PointerMixin
)
from psychopy import logging
from psychopy.tools.attributetools import attributeSetter, setAttribute
from psychopy.tools import mathtools as mt
from psychopy.colors import Color
from psychopy.tools.fontmanager import FontManager, GLFont
from psychopy.tools import gltools as gt
from .. import shaders
from ..helpers import callOnGLThread
from ..rect import Rect
from ... import core, alerts, layout

from psychopy.tools.linebreak import get_breakable_points, break_units

USE_LEGACY_GL = gl.USE_LEGACY_GL

allFonts = FontManager()

# compile global shader programs later (when we're certain a GL context exists)
rgbShader = None
alphaShader = None
showWhiteSpace = False

# Layout of the buffer each textbox keeps its glyphs in on the graphics card
# (see `TextBox2._bindGlyphBuffer`): every vertex is its position (x, y) in
# 'pix', its texture coordinates (s, t) in the font atlas and its color
# (r, g, b, a), all `float32`. Each attribute is given as (its index for
# non-legacy OpenGL, its number of values, its offset in bytes).
_GLYPH_STRIDE = 8 * 4
_GLYPH_ATTRIBS = (
    (gt.VERTEX_ATTRIBS['gl_Vertex'], 2, 0),
    (gt.VERTEX_ATTRIBS['gl_MultiTexCoord0'], 2, 2 * 4),
    (gt.VERTEX_ATTRIBS['gl_Color'], 4, 4 * 4),
)


def _deleteGlyphBuffer(buffer):
    """Delete a textbox's buffer of glyphs, see `TextBox2.__del__`.

    A function of its own, rather than a method, so that a textbox being
    garbage collected isn't kept alive while this waits to be called.
    """
    gl.glDeleteBuffers(1, ctypes.byref(buffer))


def _padGlyphQuads(vertices, texcoords, atlasSize):
    """Grow each glyph's quad, and the part of the font atlas it shows, by one
    texel on every side.

    A glyph's quad otherwise ends where its bitmap does. Drawn off the pixel
    grid, each pixel blends the two texels either side of it (the atlas is
    filtered linearly), so the edge rows and columns of the bitmap would need
    pixels beyond the quad to show all of their ink, and part of them would be
    lost (e.g. the bottom of an 'o' looks flattened). The atlas leaves a blank
    texel around every glyph (see `GLFont.fetch`), so the grown quad only
    shows the glyph.

    Parameters
    ----------
    vertices : ndarray
        Corners of each glyph's quad (top left, bottom left, bottom right, top
        right), as (n * 4, 2).
    texcoords : ndarray
        Texture coordinates of the same corners, as (n * 4, 2).
    atlasSize : tuple
        Width and height of the font atlas, in texels.

    Returns
    -------
    tuple
        The grown vertices and texture coordinates, each as (n * 4, 2).

    """
    verts = np.asarray(vertices, dtype=float).reshape(-1, 4, 2)
    tex = np.array(texcoords, dtype=float).reshape(-1, 4, 2)
    # how many texels each quad shows across and down
    nAcross = (tex[:, 3, 0] - tex[:, 0, 0]) * atlasSize[0]
    nDown = (tex[:, 1, 1] - tex[:, 0, 1]) * atlasSize[1]
    # glyphs with no bitmap (e.g. a space) are left as they are
    hasBitmap = (nAcross > 0) & (nDown > 0)
    nAcross = np.where(hasBitmap, nAcross, 1)[:, None]
    nDown = np.where(hasBitmap, nDown, 1)[:, None]
    pad = hasBitmap[:, None]
    # one texel along each edge of the quad, as it's drawn (so the padding
    # follows the glyph's scale, slant, rotation and flip)
    topL, botL, botR, topR = verts[:, 0], verts[:, 1], verts[:, 2], verts[:, 3]
    acrossTop = (topR - topL) / nAcross * pad
    acrossBot = (botR - botL) / nAcross * pad
    downL = (botL - topL) / nDown * pad
    downR = (botR - topR) / nDown * pad
    verts = np.stack([
        topL - acrossTop - downL,
        botL - acrossBot + downL,
        botR + acrossBot + downR,
        topR + acrossTop - downR,
    ], axis=1)
    texel = np.divide(1.0, atlasSize) * pad
    tex[:, 0] -= texel
    tex[:, 1] += texel * (-1, 1)
    tex[:, 2] += texel
    tex[:, 3] += texel * (1, -1)
    return verts.reshape(-1, 2), tex.reshape(-1, 2)


codes = {'BOLD_START': u'\uE100',
         'BOLD_END': u'\uE101',
         'ITAL_START': u'\uE102',
         'ITAL_END': u'\uE103',
         'COLOR_START': u'\uE104',
         'COLOR_END': u'\uE105'}

# Compile regex pattern for color matching once
re_color_pattern = re.compile('<c=[^>]*>')
_colorCache = {}

# Building an `ArabicReshaper` parses its configuration each time, which costs
# more than laying out the text, so one is shared by all `Styling` objects and
# only built once arabic text is first used (see `_getArabicReshaper`)
_arabicReshaper = None


def _getArabicReshaper():
    """Get the `ArabicReshaper` shared by all `Styling` objects, building it the
    first time it's asked for.
    """
    global _arabicReshaper
    if _arabicReshaper is None:
        _arabicReshaper = ArabicReshaper(configuration={
            'delete_harakat': False,  # if present, retain any diacritics
            'shift_harakat_position': False  # shift by 1 to be compatible with the bidi algorithm
        })

    return _arabicReshaper


def _overlongBreak(segment, charWidths, glyphWidths, lineMax, hyphenWidth=0):
    """Where to break a piece of text too wide for a line on its own (as with
    the default line breaking): at its first character after the first which
    goes past the line, or before it, after as many characters as fit on the
    line with the hyphen after them, or after the first if none do (so that
    each line has some of it).

    Parameters
    ----------
    segment : str
        The text, which is laid out from the start of a line.
    charWidths : list of float
        How far along the line each character of `segment` takes it (with
        letterSpacing).
    glyphWidths : list of float
        How far along the line each character of `segment` is seen to go
        (without letterSpacing, which is between characters).
    lineMax : float
        Width of a line.
    hyphenWidth : float
        How far along the line the hyphen drawn after the characters which
        stay on it is seen to go (0 if there isn't one).

    Returns
    -------
    int or None
        How many characters of `segment` go on this line, or None if it isn't
        to be broken (as only spacing at its end goes past the line, or it's
        a single character).
    """
    nWord = len(segment.rstrip())
    # where each character starts (added up a character at a time, as where
    # they're drawn is, so that it's the same to the last bit), up to the
    # first after the first which goes past the line
    penX = []
    x = 0
    for k in range(nWord):
        penX.append(x)
        if k > 0 and x + glyphWidths[k] > lineMax:
            break
        x = x + charWidths[k]
    else:
        return None
    keep = 1
    for k in range(len(penX) - 1, 0, -1):
        if penX[k] + hyphenWidth <= lineMax:
            keep = k
            break
    return keep


END_OF_THIS_LINE = 983349843

# Setting debug to True will make the sub-elements on TextBox2 to be outlined in red, making it easier to determine their position
debug = False

# If text is ". " we don't want to start next line with single space?


class TextBox2(BaseVisualStim, PointerMixin, DraggingMixin, ContainerMixin, ColorMixin):
    def __init__(
        self, 
        win, 
        text,
        font="Noto Sans",
        pos=(0, 0),
        units=None,
        letterHeight=None,
        ori=0,
        size=None,
        color=(1.0, 1.0, 1.0), 
        colorSpace='rgb',
        fillColor=None, 
        fillColorSpace=None,
        borderWidth=2, 
        borderColor=None, 
        borderColorSpace=None,
        contrast=1,
        opacity=None,
        bold=False,
        italic=False,
        placeholder="Type here...",
        hyphenate=True,
        lineSpacing=1.0,
        letterSpacing=None,
        padding=None,  # gap between box and text
        speechPoint=None,
        anchor='center',
        alignment='left',
        flipHoriz=False,
        flipVert=False,
        formattingSyntax="md",
        languageStyle="LTR",
        editable=False,
        overflow="visible",
        lineBreaking='default',
        draggable=False,
        name='',
        autoLog=None,
        autoDraw=False,
        depth=0,
        onTextCallback=None,
        clickable=True
    ):
        """

        Parameters
        ----------
        win : Window
            The window this stimulus is associated with.
        text : str
            The text to display in the TextBox.
        font
        pos
        units
        letterHeight : float or None
            Size of the font, in `units`: its em size, which is what a font's
            size means in typography (e.g. 12 pt text has a 12 pt em), not the
            height of any letter. Letters are smaller than it: in most Latin
            fonts capitals are about 0.7 of it tall and an 'x' about 0.5, and
            the height of a line of text is set by the font (usually about
            1.1 to 1.4 times the em). Glyphs are drawn hinted to the pixel
            grid, so on screen their heights can differ from the font's design
            by up to about a pixel. `None` gives 20 pix.
        size : Specifying None gets the default size for this type of unit.
            Specifying [None, None] gets a TextBox that's expandable in both
            dimensions. Specifying [0.75, None] gets a textbox that expands in the
            length but fixed at 0.75 units in the width. A dimension given as
            None fits the text (plus padding): a width of None doesn't wrap the
            text (other than at new lines), and an empty editable textbox fits
            its placeholder text
        color
        colorSpace
        contrast
        opacity
        bold
        italic
        placeholder : str
            Text to display when editable textbox is empty, default is "Type here..."
        hyphenate : bool
            Whether or not to add a hyphen when splitting a word at a line break
        lineSpacing
        padding
        speechPoint : list, tuple, np.ndarray or None
            Location of the end of a speech bubble tail on the textbox, in the same
            units as this textbox. If the point sits within the textbox, the tail
            will be inverted. Use `None` for no tail.
        anchor
        alignment
        fillColor
        borderWidth
        borderColor
        flipHoriz
        flipVert
        editable
        lineBreaking: Specifying 'default', text will be broken at a set of
            characters defined in the module. Specifying 'uax14', text will be
            broken in accordance with UAX#14 (Unicode Line Breaking Algorithm).
        draggable : bool
            Can this stimulus be dragged by a mouse click?
        name
        autoLog
        """

        BaseVisualStim.__init__(self, win, units=units, name=name)
        self.depth = depth
        self.win = win
        self.colorSpace = colorSpace
        ColorMixin.foreColor.fset(self, color)  # Have to call the superclass directly on init as text has not been set
        self.onTextCallback = onTextCallback
        self.clickable = clickable
        self.draggable = draggable

        # Box around the whole textbox - drawn
        self.box = Rect(
            win,
            units=self.units, pos=(0, 0), size=(0, 0),  # set later by self.size and self.pos
            colorSpace=colorSpace, lineColor=borderColor, fillColor=fillColor,
            lineWidth=borderWidth,
            opacity=self.opacity,
            autoLog=False,
        )
        # Aperture & scrollbar
        self.container = None
        self.scrollbar = None
        # Box around just the content area, excluding padding - not drawn
        self.contentBox = Rect(
            win,
            units=self.units, pos=(0, 0), size=(0, 0),  # set later by self.size and self.pos
            colorSpace=colorSpace, lineColor='red', fillColor=None,
            lineWidth=1, opacity=int(debug),
            autoLog=False
        )
        # Box around current content, wrapped tight - not drawn, so its Rect is
        # only made when asked for (see `boundingBox`); `_updateVertices` keeps
        # its size, position and orientation here
        self._tightSize = layout.Size((0, 0), units='pix', win=win)
        self._tightPos = layout.Position((0, 0), units='pix', win=win)
        self._tightOri = 0.0
        # Sizing params
        self.letterHeight = letterHeight
        self.padding = padding
        # anchor ('center', 'top_left', 'bottom-center'...), given to the box
        # before size and pos, which place the content box by it
        self.box.anchor = anchor
        self.size = size
        self.pos = pos

        # self._pixLetterHeight helps get font size right but not final layout
        if 'deg' in self.units:  # treat deg, degFlat or degFlatPos the same
            scaleUnits = 'deg'  # scale units are just for font resolution
        else:
            scaleUnits = self.units
        self._pixelScaling = self.letterHeightPix / self.letterHeight
        self.bold = bold
        self.italic = italic
        if lineSpacing is None:
            lineSpacing = 1.0
        self.lineSpacing = lineSpacing
        self.glFont = None  # will be set by the self.font attribute setter
        self.font = font
        self.letterSpacing = letterSpacing
        # store hyphen preference
        self.hyphenate = hyphenate
        # If font not found, default to Noto Sans Regular and raise alert
        if not self.glFont:
            logging.warn(
                (
                    "Font `{font} {style}` not available in weight `{weight}`, component `{name}` will use default font."
                ).format(
                    font=font,
                    weight='bold' if self.bold is True else 'regular' if self.bold is False else self.bold,
                    style='italic' if self.italic else '',
                    name=self.name
                )
            )
            self.bold = False
            self.italic = False
            self.font = "Noto Sans"

        # once font is set up we can set the shader (depends on rgb/a of font
        # and on how the window composites what's drawn into it)
        self.shader = None
        self._shaderKey = None
        self._setShader()
        self._needVertexUpdate = False  # this will be set True during layout
        # the glyphs' vertices, texture coordinates and colors, kept on the
        # graphics card between draws (made when first drawn, see
        # `_bindGlyphBuffer`) and filled again only once any have changed
        self._glyphBuffer = None
        self._glyphBufferStale = True
        self._glyphBufferCount = 0

        # orientation (which places the content box again, if not 0)
        self.ori = ori
        # used at render time
        self._lines = None  # np.array the line numbers for each char
        self._colors = None
        self._styles = {}
        self.flipHoriz = flipHoriz
        self.flipVert = flipVert
        # params about positioning (after layout has occurred)
        self.alignment = alignment

        # box border and fill
        self.borderWidth = borderWidth
        self.borderColor = borderColor
        self.fillColor = fillColor
        self.contrast = contrast
        self.opacity = opacity

        # set linebraking option
        if lineBreaking not in ('default', 'uax14'):
            raise ValueError("Unknown lineBreaking option ({}) is"
                "specified.".format(lineBreaking))
        self._lineBreaking = lineBreaking
        # then set the text (which is laid out when first needed, see
        # `_ensureLayout`)
        self.formattingSyntax = formattingSyntax
        self.languageStyle = languageStyle
        self._text = ''
        self.text = self.startText = text if text is not None else ""

        # caret
        self.editable = editable
        self.overflow = overflow
        self.caret = Caret(self, color=self.color, width=2)

        # tail
        self.speechPoint = speechPoint

        # Placeholder text, shown while editable and empty (the box which shows
        # it is made when first needed, see `_getPlaceholder`)
        self.__dict__['placeholder'] = placeholder

        self.autoDraw = autoDraw
        self.autoLog = autoLog

    def __copy__(self):
        return TextBox2(
            self.win, self.text, self.font,
            pos=self.pos, units=self.units, letterHeight=self.letterHeight,
            size=self.size,
            color=self.color, colorSpace=self.colorSpace,
            fillColor=self.fillColor,
            borderWidth=self.borderWidth, borderColor=self.borderColor,
            contrast=self.contrast,
            opacity=self.opacity,
            bold=self.bold,
            italic=self.italic,
            lineSpacing=self.lineSpacing,
            # gap between box and text (the default follows the letter height)
            padding=None if self._paddingDefault else self.padding,
            anchor=self.anchor,
            alignment=self.alignment,
            flipHoriz=self.flipHoriz,
            flipVert=self.flipVert,
            editable=self.editable,
            lineBreaking=self._lineBreaking,
            name=self.name,
            autoLog=self.autoLog,
            onTextCallback=self.onTextCallback
        )

    @property
    def editable(self):
        """Determines whether or not the TextBox2 instance can receive typed text"""
        return self._editable
    
    @editable.setter
    def editable(self, editable):
        self._editable = editable
        if editable is False:
            if self.win:
                self.win.removeEditable(self)
        if editable is True:
            if self.win:
                self.win.addEditable(self)

    @property
    def palette(self):
        """Describes the current visual properties of the TextBox in a dict"""
        # only make the variant needed, as the colors for when the textbox has
        # focus are copies, which are slow to make (and this is got every draw)
        if self.hasFocus:
            return {
                'lineColor': self._borderColor-0.1,
                'lineWidth': self.borderWidth+1,
                'fillColor': self._fillColor+0.1
            }

        return {
            'lineColor': self._borderColor,
            'lineWidth': self.borderWidth,
            'fillColor': self._fillColor
        }

    @palette.setter
    def palette(self, value):
        self._palette = {
            False: value,
            True: value
        }

    @property
    def pallette(self):
        """
        Disambiguation for palette.
        """
        return self.palette

    @pallette.setter
    def pallette(self, value):
        self.palette = value

    @property
    def foreColor(self):
        return ColorMixin.foreColor.fget(self)
    @foreColor.setter
    def foreColor(self, value):
        ColorMixin.foreColor.fset(self, value)
        self._needLayout = True
        if hasattr(self, "foreColor") and hasattr(self, 'caret'):
            self.caret.color = self._foreColor

    @attributeSetter
    def font(self, fontName):
        if isinstance(fontName, GLFont):
            # a font given ready-made is used at its own size, so it isn't
            # loaded again when `letterHeight` changes
            self._fontByName = False
            self.glFont = fontName
            self.__dict__['font'] = fontName.name
        else:
            self._fontByName = True
            self.__dict__['font'] = fontName
            self.glFont = self._loadFont()

    def _loadFont(self):
        """Get the font named by `font`, at the size of `letterHeight` (in pix)
        and with the current `bold`, `italic` and `lineSpacing`.

        Returns
        -------
        GLFont or bool
            The font (shared by everything using the same font at the same
            size), or False if no font could be found.
        """
        # Glyphs are rendered at the resolution of the framebuffer, which
        # is higher than 'pix' units on high DPI (e.g. Retina) displays,
        # so the text is drawn sharply. They're still measured in 'pix'.
        return allFonts.getFont(
                self.__dict__['font'],
                size=self.letterHeightPix,
                bold=self.bold,
                italic=self.italic,
                lineSpacing=self.lineSpacing,
                rasterScale=self.win.pixScaleFactor)

    def _reloadFont(self):
        """Load the font again after `bold`, `italic` or `lineSpacing` has
        changed, if it was given by name and has been loaded (a font given
        ready-made is used as it is). Swapping `glFont` lays the text out
        again when it's next used.
        """
        if not (self.__dict__.get('glFont') and self.__dict__.get('_fontByName')):
            return
        newFont = self._loadFont()
        if newFont:
            self.glFont = newFont
        else:
            logging.warn(
                f"Font `{self.font}` not available with bold={self.bold!r}, "
                f"italic={self.italic!r}, so TextBox2 `{self.name}` keeps "
                f"its current font."
            )

    @attributeSetter
    def bold(self, value):
        """Whether the text is bold: `True`/`False`, or a weight such as
        `'semibold'` or `600`. Loads the font again in that weight.
        """
        old = self.__dict__.get('bold')
        self.__dict__['bold'] = value
        if old != value:
            self._reloadFont()

    @attributeSetter
    def italic(self, value):
        """Whether the text is italic. Loads the font again in that style.
        """
        old = self.__dict__.get('italic')
        self.__dict__['italic'] = value
        if old != value:
            self._reloadFont()

    @attributeSetter
    def lineSpacing(self, value):
        """Spacing between lines, as a multiple of the font's own line height
        (`None` gives 1). Loads the font again with that spacing.
        """
        if value is None:
            value = 1.0
        old = self.__dict__.get('lineSpacing')
        self.__dict__['lineSpacing'] = value
        if old != value:
            self._reloadFont()

    @attributeSetter
    def overflow(self, value):
        if 'overflow' in self.__dict__ and value == self.__dict__['overflow']:
            return
        self.__dict__['overflow'] = value
        self.container = None
        self.scrollbar = None
        # the aperture and scrollbar are put in place when drawn (see
        # `_placeOverflow`), so they follow the box as it changes
        self._overflowKey = None
        if value in ("hidden", "scroll"):
            # If needed, create Aperture
            self.container = Aperture(
                self.win, inverted=False,
                size=self.contentBox.size, pos=self.contentBox.pos, anchor='center',
                shape='square', units=self.units,
                autoLog=False
            )
            self.container.disable()
        if value in ("scroll",):
            # If needed, create scrollbar (a Slider, which contains
            # textboxes, so only import now)
            from .scrollbar import TextBoxScrollbar
            self.scrollbar = TextBoxScrollbar(
                self.win,
                ticks=(-1, 1),
                labels=None,
                startValue=1,
                pos=self.pos + (self.size[0] * 1.05 / 2, 0),
                size=self.size * (0.05, 1 / 1.2),
                units=self.units,
                style='scrollbar',
                granularity=0,
                labelColor=None,
                markerColor=self.color,
                lineColor=self.fillColor,
                colorSpace=self.colorSpace,
                opacity=self.opacity,
                autoLog=False
            )

    @property
    def units(self):
        return WindowMixin.units.fget(self)

    @units.setter
    def units(self, value):
        if hasattr(self, "_placeholder"):
            self._placeholder.units = value
        WindowMixin.units.fset(self, value)
        if hasattr(self, "box"):
            self.box.units = value
        if hasattr(self, "contentBox"):
            self.contentBox.units = value
        if hasattr(self, "caret"):
            self.caret.units = value

    @property
    def size(self):
        """The size of the TextBox (w,h) in whatever units the stimulus is using

        This determines the outer extent of the area.

        If the width is set to None then the text will continue extending and not wrap.
        If the height is set to None then the text will continue to grow downwards as needed.
        Either way, the size given back is the size the textbox has with its
        current text.
        """
        # a box which fits its text is the size of its text as laid out
        if any(self.__dict__.get('_sizeFits', ())):
            self._ensureLayout()
        return WindowMixin.size.fget(self)

    @size.setter
    def size(self, value):
        # a width or height given as None fits the text (see `_fitToText`),
        # until then it's the default (the window's) in that dimension
        self._sizeFits = self._noneDims(value)
        WindowMixin.size.fset(self, value)
        if hasattr(self, "box"):
            self.box.size = self._size
        if hasattr(self, "contentBox"):
            self.contentBox.size = self._size - self._padding * 2
        # placeholder text is laid out in the content box, as text would be
        if hasattr(self, "_placeholder"):
            self._placeholder.size = self._placeholderSize()
        # Refresh pos
        self.pos = self.pos
        # lines wrap according to the size, so lay the text out again
        self._needLayout = True

    @property
    def pos(self):
        """The position of the center of the TextBox in the stimulus
        :ref:`units <units>`

        `value` should be an :ref:`x,y-pair <attrib-xy>`.
        :ref:`Operations <attrib-operations>` are also supported.

        Example::

            stim.pos = (0.5, 0)  # Set slightly to the right of center
            stim.pos += (0.5, -1)  # Increment pos rightwards and upwards.
                Is now (1.0, -1.0)
            stim.pos *= 0.2  # Move stim towards the center.
                Is now (0.2, -0.2)

        Tip: If you need the position of stim in pixels, you can obtain
        it like this:

            myTextbox._pos.pix
        """
        return WindowMixin.pos.fget(self)

    @pos.setter
    def pos(self, value):
        WindowMixin.pos.fset(self, value)
        self._placeContent()

    def _placeContent(self):
        """Put the box, content box (by the anchor), placeholder and caret
        where they go for the textbox's position and size."""
        # setting the position gives the glyph vertices this textbox's pos, but they're relative
        # to the content box, so should take its pos (see `vertices`)
        if hasattr(self, "_vertices"):
            self._vertices._pos = None
        if hasattr(self, "box"):
            self.box.pos = self._pos
        if hasattr(self, "contentBox"):
            # set content box pos with offset for anchor (accounting for orientation)
            # (the size as it is: a textbox which fits its text is placed
            # while it's laid out)
            size = getattr(self._size, self.units)
            self.contentBox.pos = self.pos + np.dot(size * self.box._vertices.anchorAdjust, self._rotationMatrix)
            self.contentBox._needVertexUpdate = True
            # where the content box rests (in pix), as scrolling moves it from
            # here (see `_placeOverflow`)
            self._contentRestPix = np.array(self.contentBox._pos.pix, float)
        # placeholder text is laid out in the content box, as text would be
        if hasattr(self, "_placeholder"):
            self._placeholder.pos = self.contentBox._pos
        # Set caret pos again so it recalculates its vertices
        if hasattr(self, "caret"):
            self.caret.index = self.caret.index
        # the text needn't be laid out again, as it's laid out relative to the
        # content box, so moves with it
        self._needVertexUpdate = True

    @property
    def vertices(self):
        self._ensureLayout()
        return WindowMixin.vertices.fget(self)

    @vertices.setter
    def vertices(self, value):
        # If None, use defaut
        if value is None:
            value = [
                [0.5, -0.5],
                [-0.5, -0.5],
                [-0.5, 0.5],
                [0.5, 0.5],
            ]
        # Create Vertices object
        self._vertices = layout.Vertices(value, obj=self.contentBox, flip=self.flip)

    @attributeSetter
    def speechPoint(self, value):
        # the box is a plain rectangle (as made) unless it has had a tail
        hadTail = self.__dict__.get('speechPoint') is not None
        self.__dict__['speechPoint'] = value
        # Match box size to own size
        self.box.size = self.size

        # No tail if value is None
        if value is None:
            if not hadTail:
                return
            self.box.vertices = [
                [0.5, -0.5],
                [-0.5, -0.5],
                [-0.5, 0.5],
                [0.5, 0.5],
            ]
            return

        # Normalize point to vertex units
        _point = layout.Vertices(
            [[1, 1]], obj=self
        )
        _point.setas([value], self.units)
        point = _point.base[0]
        # Square with snap points and tail point
        verts = [
            # Top right -> Bottom right
            [0.5, 0.5],
            [0.5, 0.3],
            [0.5, 0.1],
            [0.5, -0.1],
            [0.5, -0.3],
            # Bottom right -> Bottom left
            [0.5, -0.5],
            [0.3, -0.5],
            [0.1, -0.5],
            [-0.1, -0.5],
            [-0.3, -0.5],
            # Bottom left -> Top left
            [-0.5, -0.5],
            [-0.5, -0.3],
            [-0.5, -0.1],
            [-0.5, 0.1],
            [-0.5, 0.3],
            # Top left -> Top right
            [-0.5, 0.5],
            [-0.3, 0.5],
            [-0.1, 0.5],
            [0.1, 0.5],
            [0.3, 0.5],
            # Tail
            point
        ]
        # Sort clockwise so tail point moves to correct place in vertices order
        verts = mt.sortClockwise(verts)
        verts.reverse()
        # Assign vertices
        self.box.vertices = verts

    def setSpeechPoint(self, value, log=None):
        setAttribute(self, 'speechPoint', value, log)

    @property
    def padding(self):
        if hasattr(self, "_padding"):
            return getattr(self._padding, self.units)

    @padding.setter
    def padding(self, value):
        # None gives half the letter height, which follows later changes to
        # `letterHeight` (until padding is given)
        self._paddingDefault = value is None
        if value is None:
            value = self.letterHeight / 2
        # Create a Size object to handle padding
        self._padding = layout.Size(value, self.units, self.win)
        # Update size of bounding box
        if hasattr(self, "contentBox") and hasattr(self, "_size"):
            self.contentBox.size = self._size - self._padding * 2
        # placeholder text is laid out in the content box, as text would be
        if hasattr(self, "_placeholder"):
            self._placeholder.size = self._placeholderSize()

    @property
    def letterHeight(self):
        """
        Size of the font, in `units`: its em size (the size a font is set at
        in typography), not the height of any letter. In most Latin fonts
        capitals are about 0.7 of it tall.
        """
        if hasattr(self, "_letterHeight"):
            return getattr(self._letterHeight, self.units)[1]

    @letterHeight.setter
    def letterHeight(self, value):
        # Cascade to placeholder
        if hasattr(self, "_placeholder"):
            self._placeholder.letterHeight = value
        if isinstance(value, layout.Vector):
            # If given a Vector, use it directly
            self._letterHeight = value
        elif isinstance(value, (int, float)):
            # If given an integer, convert it to a 2D Vector with width 0
            self._letterHeight = layout.Size([0, value], units=self.units, win=self.win)
        elif value is None:
            # If None, use default (20px)
            self._letterHeight = layout.Size([0, 20], units='pix', win=self.win)
        elif isinstance(value, (list, tuple, np.ndarray)):
            # If given an array, convert it to a Vector
            self._letterHeight = layout.Size(value, units=self.units, win=self.win)
        # the default padding is half the letter height, so follows it
        if self.__dict__.get('_paddingDefault'):
            self.padding = None
        # glyphs are got from a font loaded at the letter height, so load it
        # again at the new one (which lays the text out again, as the layout
        # depends on `glFont`)
        glFont = self.__dict__.get('glFont')
        if (glFont and self.__dict__.get('_fontByName')
                and glFont.size != self.letterHeightPix):
            newFont = self._loadFont()
            if newFont:
                self.glFont = newFont

    def setLetterHeight(self, value, log=None):
        setAttribute(
            self, "letterHeight", value=value, log=log
        )

    @property
    def letterHeightPix(self):
        """
        `letterHeight` (the font's em size) in pix, as a single number
        """
        return self._letterHeight.pix[1]

    @attributeSetter
    def letterSpacing(self, value):
        """
        Spacing between characters, relative to the font's own: 1 (or None)
        leaves it unchanged, and each 1 above it adds half an em (half of
        `letterHeight`) after every character, spaces included, or takes it
        away below 1 (as tracking does in typography). The space added is the
        same whatever the width of the character, so narrow ones (e.g. 'i')
        are spaced the same as wide ones. Characters are never moved back
        past where the one before them starts.
        """
        # Default is 1
        if value is None:
            value = 1
        # Set
        self.__dict__['letterSpacing'] = value
        # Text needs laying out again
        self._needLayout = True

    @property
    def fontMGR(self):
        return allFonts

    @fontMGR.setter
    def fontMGR(self, mgr):
        global allFonts
        if isinstance(mgr, FontManager):
            allFonts = mgr
        else:
            raise TypeError(f"Could not set font manager for TextBox2 object `{self.name}`, must be supplied with a FontManager object")

    @property
    def languageStyle(self):
        """
        How is text laid out? Left to right (LTR), right to left (RTL) or using Arabic layout rules?
        """
        if hasattr(self, "_languageStyle"):
            return self._languageStyle

    @languageStyle.setter
    def languageStyle(self, value):
        self._languageStyle = value
        if hasattr(self, "_placeholder"):
            self._placeholder.languageStyle = value

    @property
    def anchor(self):
        return self.box.anchor

    @anchor.setter
    def anchor(self, anchor):
        # Box should use this anchor
        self.box.anchor = anchor
        # Set pos again to update sub-element vertices
        self.pos = self.pos

    @property
    def alignment(self):
        if hasattr(self, "_alignX") and hasattr(self, "_alignY"):
            return (self._alignX, self._alignY)
        else:
            return ("top", "left")

    @alignment.setter
    def alignment(self, alignment):
        if hasattr(self, "_placeholder"):
            self._placeholder.alignment = alignment
        # look for unambiguous terms first (top, bottom, left, right)
        self._alignY = None
        self._alignX = None
        if 'top' in alignment:
            self._alignY = 'top'
        elif 'bottom' in alignment:
            self._alignY = 'bottom'
        if 'right' in alignment:
            self._alignX = 'right'
        elif 'left' in alignment:
            self._alignX = 'left'
        # then 'center' can apply to either axis that isn't already set
        if self._alignX is None:
            self._alignX = 'center'
        if self._alignY is None:
            self._alignY = 'center'

        self._needVertexUpdate = True
        # Text needs laying out again
        self._needLayout = True
    
    @property
    def rawText(self):
        return self._stylingObj.text
    
    @rawText.setter
    def rawText(self, value):
        self.text = value

    @property
    def text(self):
        return self._text
    
    @text.setter
    def text(self, text):
        # convert to string
        text = str(text)
        # if the text, and how it's parsed, is the same as last time then
        # there's nothing to do (Builder sets the text every frame when it's
        # updated every frame, changed or not), as anything else it's laid out
        # with is checked before it's next used (see `_ensureLayout`)
        stylingKey = (text, self.formattingSyntax, self.languageStyle)
        if stylingKey == self.__dict__.get('_stylingKey'):
            return
        # split into visible text and styling array
        self._stylingObj = Styling(
            text,
            syntax=self.formattingSyntax,
            languageStyle=self.languageStyle,
        )
        self._text, self._styles = self._stylingObj.getVisibleTextAndStyling()
        self._stylingKey = stylingKey

        self._needLayout = True

    def addCharAtCaret(self, char):
        """Allows a character to be added programmatically at the current caret"""
        # get raw text
        rawText = self.rawText
        # get index of caret within raw text
        i = self._stylingObj.visible2raw(self.caret.index)
        # insert char at caret
        rawText = rawText[:i] + char + rawText[i:]
        # set text
        self.text = rawText
        # move caret to end of new char
        self.caret.index += 1

    def deleteCaretLeft(self):
        """Deletes 1 character to the left of the caret"""
        if self.caret.index > 0:
            # get raw text
            rawText = self.rawText
            # get index of caret within raw text
            i = self._stylingObj.visible2raw(self.caret.index)
            # remove char to left of caret
            rawText = rawText[:i-1] + rawText[i:]
            # set text
            self.text = rawText
            # move caret back 1
            self.caret.index -= 1

    def deleteCaretRight(self):
        """Deletes 1 character to the right of the caret"""        
        if self.caret.index > 0:
            # get raw text
            rawText = self.rawText
            # get index of caret within raw text
            i = self._stylingObj.visible2raw(self.caret.index)
            # remove char to right of caret
            rawText = rawText[:i] + rawText[i+1:]
            # set text
            self.text = rawText
        
    @property
    def _glyphColor(self):
        """The color to render the glyphs in, as rgba (0:1) (`numpy.ndarray`).

        This is `self._foreColor` rendered as `'rgba1'`, except that a fore
        color of `None` is treated as "no color given" rather than "fully
        transparent". `Color(None)` has an alpha of 0 and the glyph shaders
        multiply coverage by that alpha, so taking it literally would leave the
        text invisible. Setting `opacity` to 0 still hides the text, as that
        gives an alpha of 0 on a color which *was* given.

        """
        rgba = self._foreColor.render('rgba1')
        if self._foreColor == None:  # Color.__eq__ checks it was given None
            rgba = np.append(rgba[:3], 1.0)

        return rgba

    def _getLayoutKey(self):
        """Get the values, besides the text, which `_layout` lays the text out
        according to.

        Some of these change without marking the text as needing to be laid out
        again (e.g. `opacity` changes the alpha of `_foreColor` in place, and
        `font` only swaps `glFont`), so `_ensureLayout` compares these against
        the values the text was last laid out with (`_layoutKey`).

        Returns
        -------
        tuple
            Values to compare (with ``==``) against those of another layout.

        """
        return (
            self.glFont,
            tuple(self._glyphColor),
            tuple(self.contentBox._size.pix),
            self.alignment,
            self.letterSpacing,
            self.hyphenate,
            self._lineBreaking,
            self.__dict__.get('ori'),
            bool(self.flipVert),
            self.__dict__.get('_sizeFits'),
            # an empty editable textbox which fits its text fits its placeholder
            (self.__dict__.get('_editable'), self.__dict__.get('placeholder'))
            if any(self.__dict__.get('_sizeFits', ())) and not self._text
            else None,
        )

    def _ensureLayout(self):
        """Lay the text out if anything it's laid out according to has changed
        since it last was.

        Setters only mark the text as needing to be laid out again (by setting
        `_needLayout`), so that changing several things (e.g. `text`, `pos` and
        `size` each frame) lays it out once rather than once per change. This
        is called before anything uses the layout, i.e. when drawing, and from
        `vertices`, `_updateVertices`, `_lineBottoms`, `_lineWidths` and the
        caret.
        """
        if '_stylingKey' not in self.__dict__:
            return  # no text yet, so nothing to lay out
        if self.__dict__.get('_layingOut'):
            return  # (asked while being laid out, e.g. for its size)
        if (self.__dict__.get('_needLayout', True)
                or self.__dict__.get('_layoutKey') != self._getLayoutKey()):
            self._layout()

    def _layout(self):
        """Layout the text, calculating the vertex locations, straight away.

        Usually it's better to set `_needLayout` and let `_ensureLayout` lay
        the text out when needed.
        """
        # (a textbox which fits its text is resized while being laid out, so
        # nothing asked of it meanwhile should lay it out again)
        self._layingOut = True
        try:
            self._layoutText()
        finally:
            self._layingOut = False

    def _layoutText(self):
        """Lay the text out (see `_layout`)."""
        # values this layout depends on, stored once it's done
        layoutKey = self._getLayoutKey()

        rgb = self._glyphColor
        font = self.glFont

        # the vertices are initially pix (natural for freetype)
        # then we convert them to the requested units for self._vertices
        # then they are converted back during rendering using standard BaseStim
        visible_text = self._text
        self._charIndices = np.zeros((len(visible_text)), dtype=int)
        self._glIndices = np.zeros((len(visible_text) * 4), dtype=int)
        self._renderChars = []
        # the corners (x, y of each, flattened), texture coords (likewise) and
        # line of each character, which are gathered in lists and made into
        # arrays once they're all laid out (setting array slices for each
        # character took most of the time), and characters with their own color
        charVertices = []
        charTexcoords = []
        lineNs = []
        customColors = []
        # styles of each character (or None if there are none of a style)
        styles = self._styles
        italics = styles['italic'] if 'italic' in styles else None
        bolds = styles['bold'] if 'bold' in styles else None
        boldItalics = styles['bolditalic'] if 'bolditalic' in styles else None
        colors = styles['color'] if 'color' in styles else None
        # space added after every character (taken away if negative), the
        # same whatever its width (see `letterSpacing`)
        tracking = (self.letterSpacing - 1) * font.size / 2

        def spacedWidth(advance):
            """How far along the line a character of this advance takes the
            next one (not back past where it starts)."""
            return max(0, advance + tracking)

        # the following are used internally for layout
        _lineBottoms = []
        self._lineLenChars = []  #
        _lineWidths = []  # width in stim units of each line

        # a textbox which fits the width of its text only wraps at new lines
        fitWidth, fitHeight = self.__dict__.get('_sizeFits', (False, False))
        lineMax = np.inf if fitWidth else self.contentBox._size.pix[0]
        current = [0, 0 - font.ascender]
        fakeItalic = 0.0
        fakeBold = 0.0
        # for some reason glyphs too wide when using alpha channel only
        if font.atlas.format == 'alpha':
            alphaCorrection = 1 / 3.0
        else:
            alphaCorrection = 1

        if self._lineBreaking == 'default':

            wordLen = 0
            charsThisLine = 0
            lineN = 0
            # values from the glyph for each character, got the first time the
            # character comes up (glyphs don't change once they're fetched)
            glyphValues = {}
            # where along its line each character starts
            penX = []
            # how wide each character is, without letterSpacing (which is
            # spacing between characters)
            glyphWidths = []
            # how far each character takes the next along, with letterSpacing
            spacedWidths = []
            # room needed for the hyphen after a broken word (its glyph, as
            # nothing follows it)
            hyphenWidth = font["-"].advance[0] if self.hyphenate else 0

            for i, charcode in enumerate(self._text):
                # handle formatting codes
                fakeItalic = 0.0
                fakeBold = 0.0
                if italics is not None and italics[i]:
                    fakeItalic = 0.1 * font.size
                if bolds is not None and bolds[i]:
                    fakeBold = 0.3 * font.size
                if boldItalics is not None and boldItalics[i]:
                    fakeItalic = 0.1 * font.size
                    fakeBold = 0.3 * font.size

                # handle newline
                printable = charcode != '\n'

                values = glyphValues.get(charcode)
                if values is None:
                    if printable:
                        glyph = font[charcode]
                        if showWhiteSpace and charcode == " ":
                            glyph = font[u"·"]
                        elif charcode == " ":
                            # glyph size of space is smaller than actual size, so use size of dot instead
                            glyph.size = font[u"·"].size
                    else:
                        glyph = font[u"·"]
                    u0, v0, u1, v1 = glyph.texcoords
                    values = glyphValues[charcode] = (
                        glyph.offset[0],
                        glyph.offset[1],
                        glyph.size[1],
                        glyph.size[0] * alphaCorrection / 2,  # half width
                        (u0, v0, u0, v1, u1, v1, u1, v0),
                        glyph.advance[0],
                        glyph.advance[1],
                    )
                offsetX, offsetY, height, halfWidth, texcoords, advanceX, advanceY = values

                # Get top and bottom coords
                yTop = current[1] + offsetY
                yBot = yTop - height
                # handle printable characters
                if printable:
                    # Get x mid point
                    xMid = current[0] + offsetX + halfWidth + fakeBold / 2
                    # Get left and right corners from midpoint
                    xBotL = xMid - halfWidth - fakeItalic - fakeBold / 2
                    xBotR = xMid + halfWidth - fakeItalic + fakeBold / 2
                    xTopL = xMid - halfWidth - fakeBold / 2
                    xTopR = xMid + halfWidth + fakeBold / 2
                else:
                    x = current[0] + offsetX
                    xBotL = x
                    xTopL = x
                    xBotR = x
                    xTopR = x

                charVertices.extend((xTopL, yTop, xBotL, yBot,
                                     xBotR, yBot, xTopR, yTop))
                charTexcoords.extend(texcoords)
                # handle character color (others get the default color)
                if colors is not None and colors[i] is not None:
                    customColors.append((i, colors[i]))  # set custom color
                lineNs.append(lineN)
                penX.append(current[0])
                glyphWidths.append(advanceX + fakeBold / 2)
                spacedWidths.append(spacedWidth(advanceX + fakeBold / 2))
                current[0] = current[0] + spacedWidths[i]
                current[1] = current[1] + advanceY

                # are we wrapping the line?
                if charcode == "\n":
                    # check if we have stored the top/bottom of the previous line yet
                    if lineN + 1 > len(_lineBottoms):
                        _lineBottoms.append(current[1])
                    current[0] = 0
                    current[1] -= font.height
                    lineN += 1
                    charsThisLine += 1
                    self._lineLenChars.append(charsThisLine)
                    charsThisLine = 0
                    # (the next word starts on the new line)
                    wordLen = 0
                elif charcode == " ":
                    wordLen = 0
                    charsThisLine += 1
                elif printable:
                    # (a "-" too: it's seen, so needs room on the line as the
                    # rest of the word it ends does, as with uax14)
                    wordLen += 1
                    charsThisLine += 1

                # end line with auto-wrap on space (but not after the first
                # character of a word alone on its line: it stays, as there's
                # nothing to move or break, and the word goes on, or the next
                # one goes to the next line, as after any other word), again
                # while what's moved to the next line doesn't fit there either
                # (where the character is seen to end being past lineMax:
                # text reaching it fits, as does letterSpacing after it, and
                # spaces aren't seen, so can go past it)
                while (penX[i] + glyphWidths[i] > lineMax and wordLen > 0
                        and not charsThisLine == wordLen == 1):
                    wordStart = i - wordLen + 1
                    if charsThisLine == wordLen:
                        # if the word is all there is on this line, moving it
                        # wouldn't help, so it's broken: as much of it as fits
                        # with the hyphen after it stays, or its first
                        # character if none does (so each line has some of it)
                        keep = wordStart + 1
                        for j in range(i, wordStart, -1):
                            if penX[j] + hyphenWidth <= lineMax:
                                keep = j
                                break
                        # the rest goes to the next line
                        nMoved = i - keep + 1
                        lineBreakPt = penX[keep]
                        # add hyphen (drawn, but not part of the text)
                        if self.hyphenate:
                            self._renderChars.append({
                                "line": lineN,
                                "current": (lineBreakPt, current[1]),
                                "glyph": font["-"]
                            })
                    else:
                        # move the current word to next line, starting from
                        # the start of the line as text on any line does (its
                        # first glyph keeps the space it has to the left)
                        nMoved = wordLen
                        lineBreakPt = penX[wordStart]
                    # shift the chars moving left by lineBreakPt (as float32
                    # values, as they were when these were float32 arrays)
                    start, end = (i - nMoved + 1) * 8, (i + 1) * 8
                    word = np.array(
                        charVertices[start:end], dtype=np.float32
                    ).reshape((-1, 2))
                    word[:, 0] -= lineBreakPt
                    word[:, 1] -= font.height
                    charVertices[start:end] = word.ravel().tolist()
                    # update line values (pen positions added up from the
                    # start of the line, as for text starting it, rather than
                    # less lineBreakPt, so that where text reaches is the same
                    # to the last bit, for telling whether it fits)
                    penEnd = 0
                    for j in range(i - nMoved + 1, i + 1):
                        lineNs[j] += 1
                        penX[j] = penEnd
                        penEnd = penEnd + spacedWidths[j]
                    self._lineLenChars.append(charsThisLine - nMoved)
                    # (the line ended may have had no character added after
                    # wrapping to it, so its top/bottom isn't stored yet)
                    if lineN + 1 > len(_lineBottoms):
                        _lineBottoms.append(current[1])
                    lineN += 1
                    # and set current to correct location
                    current[0] = penEnd
                    current[1] -= font.height
                    # (what's moved is the start of the word on the next line)
                    wordLen = nMoved
                    charsThisLine = nMoved

                # a "-" ends the word it's in (once it's on a line it fits
                # on): what follows it starts a new one, which can go on the
                # next line
                if charcode == "-":
                    wordLen = 0

                # have we stored the top/bottom of this line yet
                if lineN + 1 > len(_lineBottoms):
                    _lineBottoms.append(current[1])

            # add length of this (unfinished) line
            self._lineLenChars.append(charsThisLine)

            # where each line's text is seen to end, for aligning it: after
            # its last character other than spaces (and not letterSpacing
            # after it, as no character follows), or its hyphen if a word's
            # broken there (from where characters ended up, once moved)
            lineEnds = [0] * len(self._lineLenChars)
            for j, charcode in enumerate(self._text):
                if not charcode.isspace():
                    lineEnds[lineNs[j]] = penX[j] + glyphWidths[j]
            for rend in self._renderChars:
                lineEnds[rend['line']] = (
                    rend['current'][0] + rend['glyph'].advance[0])
            _lineWidths.extend(lineEnds)

        elif self._lineBreaking == 'uax14':

            # get a list of line-breakable points according to UAX#14
            breakable_points = list(get_breakable_points(self._text))
            text_seg = list(break_units(self._text, breakable_points))

            lineN = 0
            charwidth_list = []
            # widths of characters without letterSpacing, which is spacing
            # between them (so not seen after the last of a line)
            glyphwidth_list = []
            y_advance_list = []
            vertices_list = []
            texcoords_list = []
            # values from the glyph for each character, got the first time the
            # character comes up (glyphs don't change once they're fetched)
            glyphValues = {}
            # keep track of simple char index
            i = 0
            # calculate width of each character
            for this_seg in range(len(text_seg)):
                for charcode in text_seg[this_seg]:
                    # handle formatting codes
                    fakeItalic = 0.0
                    fakeBold = 0.0
                    if italics is not None and italics[i]:
                        fakeItalic = 0.1 * font.size
                    if bolds is not None and bolds[i]:
                        fakeBold = 0.3 * font.size
                    if boldItalics is not None and boldItalics[i]:
                        fakeItalic = 0.1 * font.size
                        fakeBold = 0.3 * font.size

                    # handle newline
                    printable = charcode != '\n'

                    values = glyphValues.get(charcode)
                    if values is None:
                        if printable:
                            if showWhiteSpace and charcode == " ":
                                glyph = font[u"·"]
                            else:
                                glyph = font[charcode]
                        else:
                            glyph = font[u"·"]
                        u0, v0, u1, v1 = glyph.texcoords
                        values = glyphValues[charcode] = (
                            glyph.offset[0],
                            glyph.offset[1],
                            glyph.size[1],
                            glyph.size[0] * alphaCorrection,  # width
                            (u0, v0, u0, v1, u1, v1, u1, v0),
                            glyph.advance[0],
                            glyph.advance[1],
                        )
                    offsetX, offsetY, height, width, texcoords, advanceX, advanceY = values

                    yTop = offsetY
                    yBot = yTop - height
                    # handle printable characters
                    if printable:
                        xBotL = offsetX - fakeItalic - fakeBold / 2
                        xTopL = offsetX - fakeBold / 2
                        xBotR = xBotL + width + fakeBold
                        xTopR = xTopL + width + fakeBold
                    else:
                        x = offsetX
                        xBotL = x
                        xTopL = x
                        xBotR = x
                        xTopR = x

                    # calculate width (spaced out by letterSpacing, as with the
                    # default line breaking)
                    w = spacedWidth(advanceX + fakeBold / 2)

                    # keep vertices, texcoords, width and y_advance of this character
                    vertices_list.append([[xTopL, yTop], [xBotL, yBot],
                                          [xBotR, yBot], [xTopR, yTop]])
                    texcoords_list.append(texcoords)
                    charwidth_list.append(w)
                    glyphwidth_list.append(advanceX + fakeBold / 2)
                    y_advance_list.append(advanceY)
                    i += 1

            # concatenate segments to build line
            lines = []
            # room needed for the hyphen after a broken word (its glyph, as
            # nothing follows it)
            hyphenWidth = font["-"].advance[0] if self.hyphenate else 0
            # whether each line ends part way through a word
            wordBroken = []
            # index (in the text) of the first character of text_seg[0]
            segStart = 0
            while text_seg:
                # a segment too wide for a line on its own is broken part way
                # through, the rest of it starting the next line
                seg = text_seg[0]
                segSlice = slice(segStart, segStart + len(seg))
                k = _overlongBreak(seg, charwidth_list[segSlice],
                                   glyphwidth_list[segSlice], lineMax,
                                   hyphenWidth)
                if k is not None:
                    lines.append(seg[:k])
                    wordBroken.append(True)
                    text_seg[0] = seg[k:]
                    segStart += k
                    continue
                line_width = 0
                segEnd = segStart  # index (in the text) after text_seg[i]
                for i in range(len(text_seg)):
                    seg = text_seg[i]
                    segEnd += len(seg)
                    endsLine = seg[-1] == '\n'
                    # how far this segment's characters are seen to go on the
                    # line: spaces and a \n ending it aren't seen, so need no
                    # room, nor does letterSpacing after a character (added
                    # up a character at a time, as where they're drawn is, so
                    # that it's the same to the last bit)
                    inkEnd = 0
                    penEnd = line_width
                    seenEnd = segEnd - (len(seg) - len(seg.rstrip()))
                    for c in range(segEnd - len(seg), segEnd):
                        if c < seenEnd:
                            inkEnd = max(inkEnd, penEnd + glyphwidth_list[c])
                        penEnd = penEnd + charwidth_list[c]
                    # break if that's past lineMax (the segment going on the
                    # next line, even one ending in \n), text reaching it
                    # fitting, as with the default line breaking
                    if lineMax < inkEnd:
                        break
                    # concatenate next segment
                    line_width = penEnd
                    # if this segment ends in \n, break line after it
                    if endsLine:
                        i += 1  # increment index to include \n to current line
                        break
                else:
                    # if for sentence finished without break, all segments 
                    # should be concatenated.
                    i = len(text_seg)
                p = max(1, i)
                # concatenate segments and remove from segment list
                line = "".join(text_seg[:p])
                lines.append(line)
                wordBroken.append(False)
                segStart += len(line)
                del text_seg[:p]

            # build lines
            i = 0 # index of the current character
            if lines:
                for line, broken in zip(lines, wordBroken):
                    # where the line's text is seen to end, for aligning it:
                    # after its last character other than spaces (and not
                    # letterSpacing after it, as no character follows)
                    lineEnd = 0
                    for c in line:
                        theseVertices = vertices_list[i]
                        #update vertices
                        for j in range(4):
                            theseVertices[j][0] += current[0]
                            theseVertices[j][1] += current[1]
                        texcoords = texcoords_list[i]

                        for corner in theseVertices:
                            charVertices.extend(corner)
                        charTexcoords.extend(texcoords)
                        # handle character color (others get the default color)
                        if colors is not None and colors[i] is not None:
                            customColors.append((i, colors[i]))  # set custom color
                        lineNs.append(lineN)

                        if not c.isspace():
                            lineEnd = current[0] + glyphwidth_list[i]
                        current[0] = current[0] + charwidth_list[i]
                        current[1] = current[1] + y_advance_list[i]

                        # have we stored the top/bottom of this line yet
                        if lineN + 1 > len(_lineBottoms):
                            _lineBottoms.append(current[1])

                        # next chacactor
                        i += 1

                    # a word broken part way through is hyphenated with a
                    # character which is drawn but isn't part of the text
                    if broken and self.hyphenate:
                        self._renderChars.append({
                            "line": lineN,
                            "current": (current[0], current[1]),
                            "glyph": font["-"]
                        })
                        # (which is seen at the end of the line)
                        lineEnd = current[0] + font["-"].advance[0]

                    # prepare for next line
                    current[0] = 0
                    current[1] -= font.height

                    self._lineLenChars.append(len(line))
                    _lineWidths.append(lineEnd)

                    # need not increase lineN when the last line doesn't end with '\n'
                    if lineN < len(lines)-1 or line[-1] == '\n' :
                        lineN += 1
        else:
            raise ValueError("Unknown lineBreaking option ({}) is"
                "specified.".format(self._lineBreaking))

        # make arrays of the values gathered for each character
        nVerts = len(visible_text) * 4
        vertices = np.array(
            charVertices, dtype=np.float32).reshape((nVerts, 2))
        self._texcoords = np.array(
            charTexcoords, dtype=np.double).reshape((nVerts, 2))
        charColors = np.empty((len(visible_text), 4), dtype=np.double)
        charColors[:] = rgb
        for i, color in customColors:
            charColors[i] = color
        self._colors = np.repeat(charColors, 4, axis=0)
        self._lineNs = np.array(lineNs, dtype=int)

        # Add render-only characters, after all of the text's, so that the
        # text's characters keep their indices (e.g. for the caret)
        for rend in self._renderChars:
            vertices = self._addRenderOnlyChar(
                x=rend['current'][0],
                y=rend['current'][1],
                vertices=vertices,
                glyph=rend['glyph'],
                alphaCorrection=alphaCorrection
            )

        # a textbox which fits its text takes the size of its text (in the
        # dimensions it fits), which the text is then aligned in
        if fitWidth or fitHeight:
            lastLine = min(_lineBottoms) if len(_lineBottoms) else current[1]
            textSize = (max(_lineWidths, default=0), -(lastLine + font.descender))
            if self._fitToText(textSize):
                layoutKey = self._getLayoutKey()

        # Apply vertical alignment
        if self.alignment[1] in ("bottom", "center"):
            # Get bottom of last line (or starting line, if there are none)
            if len(_lineBottoms):
                lastLine = min(_lineBottoms)
            else:
                lastLine = current[1]
            if self.alignment[1] == "bottom":
                # Work out how much we need to adjust by for the bottom base line to sit at the bottom of the content box
                adjustY = lastLine + self.contentBox._size.pix[1]
            if self.alignment[1] == "center":
                # Work out how much we need to adjust by for the line midpoint (mean of ascender and descender) to sit in the middle of the content box
                adjustY = (lastLine + font.descender + self.contentBox._size.pix[1]) / 2
            # Adjust vertices and line bottoms
            vertices[:, 1] = vertices[:, 1] - adjustY
            _lineBottoms -= adjustY

        # Apply horizontal alignment
        if self.alignment[0] in ("right", "center"):
            if self.alignment[0] == "right":
                # Calculate adjust value per line
                lineAdjustX = self.contentBox._size.pix[0] - np.array(_lineWidths)
            if self.alignment[0] == "center":
                # Calculate adjust value per line
                lineAdjustX = (self.contentBox._size.pix[0] - np.array(_lineWidths)) / 2
            # Get adjust value per vertex (render-only characters are last)
            charLines = np.concatenate([
                self._lineNs, [rend['line'] for rend in self._renderChars]
            ]).astype(int)
            adjustX = lineAdjustX[np.repeat(charLines, 4)]
            # Adjust vertices
            vertices[:, 0] = vertices[:, 0] + adjustX

        # convert the vertices to be relative to content box and set
        vertices = vertices / self.contentBox._size.pix + (-0.5, 0.5)
        # apply orientation
        self.vertices = (vertices * self.contentBox._size.pix).dot(self._rotationMatrix) / self.contentBox._size.pix

        # store lines relative to the content box, so they move with it (see
        # `_lineBottoms` and `_lineWidths`)
        self._lineBottomsRel = np.array(_lineBottoms)
        self._lineWidthsRel = np.array(_lineWidths)

        # if we had to add more glyphs to make possible then
        if self.glFont._dirty:
            self.glFont.upload()
            self.glFont._dirty = False
        self._needVertexUpdate = True
        self._glyphBufferStale = True  # (new texture coordinates and colors)
        self._layoutKey = layoutKey
        self._needLayout = False

    @property
    def _lineBottoms(self):
        """Bottom of each line of text, in 'pix' (`np.ndarray`).

        These are stored relative to the top of the content box, and converted
        each time so they're correct wherever the textbox has since moved (or
        scrolled) to.
        """
        self._ensureLayout()
        rel = self._lineBottomsRel
        if not len(rel):
            return rel.copy()
        ys = self.contentBox._vertices.pix[:, 1]
        if self.flipVert:
            return ys.min() - rel

        return ys.max() + rel

    @property
    def _lineWidths(self):
        """Right edge of each line of text, in 'pix' (`np.ndarray`), or each
        line's width if there are no lines yet (e.g. there's no text).

        These are stored relative to the left of the content box, and converted
        each time so they're correct wherever the textbox has since moved (or
        scrolled) to.
        """
        self._ensureLayout()
        rel = self._lineWidthsRel
        if not len(self._lineBottomsRel):
            return rel.copy()

        return self.contentBox._vertices.pix[:, 0].min() + rel

    @attributeSetter
    def ori(self, value):
        # get previous orientaiton
        lastOri = self.__dict__.get("ori", 0)
        # set new value
        BaseVisualStim.ori.func(self, value)
        # set on all boxes
        self.box.ori = value
        self.contentBox.ori = value
        if hasattr(self, "_placeholder"):
            self._placeholder.ori = value
        if lastOri != value:
            # the content box is offset from the anchor in the rotated frame,
            # so place it again (see `pos`)
            if hasattr(self, "_pos"):
                self.pos = self.pos
            # and the text needs laying out again
            self._needLayout = True

    def _setShader(self):
        """Select and compile the shader program to render the glyphs with.

        Which program is needed depends on two things: the format of the glyph
        atlas held by the font (``'alpha'`` or, for subpixel antialiasing,
        ``'rgb'``), and how the window this text is drawn to composites its
        fragments. The latter is determined by ``win.blendMode`` together with
        ``win.useFBO`` - additive blending requires signed, halved colours,
        while every other combination (``blendMode='avg'``, or any window with
        ``useFBO=False``) requires unsigned colours and coverage clamped to
        0:1.

        Programs are cached against the window, since they belong to its GL
        context, so switching blend modes back and forth doesn't leak
        programs. Sets `self.shader` and returns it.

        """
        win = self.win
        atlasFormat = self.glFont.atlas.format if self.glFont else 'alpha'
        blendMode = getattr(win, 'blendMode', 'avg') if win is not None else 'avg'
        useFBO = bool(getattr(win, 'useFBO', False)) if win is not None else False

        key = (atlasFormat, blendMode == 'add' and useFBO)
        if self.shader is not None and key == self._shaderKey:
            return self.shader  # nothing has changed since we last looked

        # programs live in the window's GL context, so cache them there
        if win is not None:
            cache = getattr(win, '_textbox2Shaders', None)
            if cache is None:
                cache = win._textbox2Shaders = {}
        else:
            cache = {}

        if key not in cache:
            # get the shader source appropriate for this window and atlas format
            if atlasFormat not in ('alpha', 'rgb'):
                raise ValueError(
                    "Font atlas format should be 'alpha' or 'rgb' but we received "
                    "the value {}".format(repr(atlasFormat)))
            
            adding = (win is not None
                    and getattr(win, 'blendMode', 'avg') == 'add'
                    and getattr(win, 'useFBO', False))

            # select the appropriate shader
            if atlasFormat == 'rgb':
                if adding:
                    fragShader = shaders.fragTextBox2_adding 
                else:
                    fragShader = shaders.fragTextBox2
            else:
                if adding:
                    fragShader = shaders.fragTextBox2alpha_adding
                else:
                    fragShader = shaders.fragTextBox2alpha

            cache[key] = shaders.Shader(
                shaders.vertSimple,
                fragShader)
            # the glyph atlas is always on texture unit 0, and a program keeps
            # its uniforms' values, so this needn't be set each draw
            if win is None or win.USE_LEGACY_GL:
                cache[key].bind()
                cache[key].setInt('texture', 0)
                cache[key].unbind()
            else:
                gt.useProgram(cache[key].handle)
                gt.setUniformSampler2D(cache[key].handle, b'uTexture', 0)
                gt.useProgram(None)

        self.shader = cache[key]
        self._shaderKey = key

        # keep the legacy module-level handles pointing at the last program
        # compiled for each atlas format, for backwards compatibility
        global rgbShader, alphaShader
        if atlasFormat == 'rgb':
            rgbShader = self.shader
        else:
            alphaShader = self.shader

        return self.shader

    def _bindGlyphBuffer(self):
        """Bind the buffer holding the glyphs' vertices, texture coordinates
        and colors (laid out as `_GLYPH_ATTRIBS` describes) as the
        `GL_ARRAY_BUFFER`, first filling it if any of them have changed since
        it was last filled.

        Static text keeps the same glyphs from one draw to the next, so keeping
        them on the graphics card saves sending them every draw. The buffer is
        made in the current OpenGL context the first time it's needed. Windows
        share OpenGL objects with all the others of their backend (the font
        atlas texture the glyphs are drawn from is shared by them too), so the
        one buffer serves whichever window the textbox is drawn to.

        Returns
        -------
        int
            The number of vertices in the buffer (four per glyph).

        """
        if self._glyphBuffer is None:
            self._glyphBuffer = gl.GLuint()
            gl.glGenBuffers(1, ctypes.byref(self._glyphBuffer))
            self._glyphBufferStale = True
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, self._glyphBuffer)

        if self._glyphBufferStale:
            # drawn one texel bigger all round than laid out, so that glyphs
            # off the pixel grid aren't cut off (see `_padGlyphQuads`)
            atlas = self.glFont.atlas
            verts, texcoords = _padGlyphQuads(
                self.verticesPix, self._texcoords, (atlas.width, atlas.height))
            data = np.empty((len(verts), 8), dtype=np.float32)
            data[:, 0:2] = verts
            data[:, 2:4] = texcoords
            data[:, 4:8] = self._colors
            gl.glBufferData(
                gl.GL_ARRAY_BUFFER, data.nbytes, data.ctypes.data,
                gl.GL_STATIC_DRAW)
            self._glyphBufferCount = len(data)
            self._glyphBufferStale = False

        return self._glyphBufferCount

    def __del__(self):
        """Delete the buffer of glyphs from the graphics card (see
        `_bindGlyphBuffer`), as it would otherwise outlive the textbox.
        """
        buffer = self.__dict__.get('_glyphBuffer')
        if buffer is None:
            return
        try:
            # the garbage collector may be running on any thread, so it's
            # deleted on the one with the window's OpenGL context
            callOnGLThread(
                self.__dict__.get('win'), _deleteGlyphBuffer, buffer)
        except (ImportError, ModuleNotFoundError, TypeError, AttributeError,
                gl.GLException):
            pass  # has probably been garbage-collected already

    def _drawLegacyGL(self):
        """Legacy draw routine for older GL versions.
        """
        self._selectWindow(self.win)
        gl.glPushMatrix()
        self.win.setScale('pix')

        gl.glActiveTexture(gl.GL_TEXTURE0)
        gl.glBindTexture(gl.GL_TEXTURE_2D, self.glFont.textureID)
        gl.glEnable(gl.GL_TEXTURE_2D)
        gl.glDisable(gl.GL_DEPTH_TEST)

        nVerts = self._bindGlyphBuffer()
        if nVerts:
            gl.glEnableClientState(gl.GL_VERTEX_ARRAY)
            gl.glEnableClientState(gl.GL_COLOR_ARRAY)
            gl.glEnableClientState(gl.GL_TEXTURE_COORD_ARRAY)

            # (offsets into the buffer bound above, see `_GLYPH_ATTRIBS`)
            gl.glVertexPointer(2, gl.GL_FLOAT, _GLYPH_STRIDE, 0)
            gl.glTexCoordPointer(2, gl.GL_FLOAT, _GLYPH_STRIDE, 2 * 4)
            gl.glColorPointer(4, gl.GL_FLOAT, _GLYPH_STRIDE, 4 * 4)

            self.shader.bind()  # (its sampler is set to unit 0 by `_setShader`)
            gl.glDrawArrays(gl.GL_QUADS, 0, nVerts)
            self.shader.unbind()

            # removed the colors and font texture
            gl.glDisableClientState(gl.GL_COLOR_ARRAY)
            gl.glDisableClientState(gl.GL_TEXTURE_COORD_ARRAY)
            gl.glDisableVertexAttribArray(1)
            gl.glDisableClientState(gl.GL_VERTEX_ARRAY)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, 0)

        gl.glActiveTexture(gl.GL_TEXTURE0)
        gl.glBindTexture(gl.GL_TEXTURE_2D, 0)
        gl.glDisable(gl.GL_TEXTURE_2D)

        if self.hasFocus:  # draw caret line
            self.caret.draw()

        gl.glPopMatrix()

    def draw(self):
        """Draw the text to the back buffer"""
        if self._editable:
            # so the window knows it's on screen (to be clicked or tabbed to)
            self.win._drawnEditable(self)
        self._ensureLayout()
        palette = self.palette
        # Border width
        self.box.setLineWidth(palette['lineWidth']) # Use 1 as base if border width is none
        # Border colour and background, given to the box as they are rather
        # than copied, so it keeps their cached renders between draws (and
        # they're drawn with this textbox's contrast)
        self.box.borderColor = palette['lineColor']
        self.box.fillColor = palette['fillColor']

        # Inherit win
        self.box.win = self.win
        self.contentBox.win = self.win

        if self._needVertexUpdate:
            #print("Updating vertices...")
            self._updateVertices()
        if self.fillColor is not None or self.borderColor is not None:
            self.box.draw()

        # Draw sub-elements if in debug mode
        if debug:
            self.contentBox.draw()
            self.boundingBox.draw()

        if self.container is not None or self.scrollbar is not None:
            self._placeOverflow()

        if self.overflow in ("scroll",):
            tightH = self._tightSize.pix[1]
            areaH = self.contentBox._size.pix[1]
            offset = 0
            if tightH > areaH:
                # Draw scrollbar
                self.scrollbar.draw()
                # Scroll
                if self._alignY == "top":
                    # Top aligned means scroll between 1 and 0, and no adjust for line height
                    adjMulti = (-self.scrollbar.markerPos + 1) / 2
                    adjAdd = -self.glFont.descender
                elif self._alignY == "bottom":
                    # Top aligned means scroll between -1 and 0, and adjust for line height
                    adjMulti = (-self.scrollbar.markerPos - 1) / 2
                    adjAdd = -self.glFont.descender
                else:
                    # Center aligned means scroll between -0.5 and 0.5, and 50% adjust for line height
                    adjMulti = -self.scrollbar.markerPos / 2
                    adjAdd = 0
                offset = (tightH - areaH) * adjMulti + adjAdd
            # move the content box from where it rests, along the text's own
            # vertical axis (and back to rest once the text fits)
            scrolled = self._contentRestPix + np.dot((0, offset), self._rotationMatrix)
            if not np.array_equal(self.contentBox._pos.pix, scrolled):
                self.contentBox._pos.pix = scrolled
                self._needVertexUpdate = True

        if self.overflow in ("hidden", "scroll"):
            # Activate aperture
            self.container.enable()

        # `win.blendMode` can be changed at runtime, and `self.win` may have
        # been swapped since the last draw, so re-check which shader we need
        self._setShader()

        if self.win.USE_LEGACY_GL:
            self._drawLegacyGL()
        else:
            self._selectWindow(self.win)

            self.win.setScale('pix')
            self.win.setOrthographicView()

            gl.glActiveTexture(gl.GL_TEXTURE0)
            gl.glBindTexture(gl.GL_TEXTURE_2D, self.glFont.textureID)
            gl.glEnable(gl.GL_TEXTURE_2D)
            gl.glDisable(gl.GL_DEPTH_TEST)

            # (its sampler is set to unit 0 by `_setShader`, and its uniforms
            # are looked up once, see `Window._getUniformLocation`)
            prog = self.shader.handle
            gt.useProgram(prog)
            gt.setUniformValue(
                prog,
                self.win._getUniformLocation(prog, b'uColor'),
                self._glyphColor)
            gt.setUniformMatrix(
                prog,
                self.win._getUniformLocation(prog, b'uModelViewMatrix'),
                self.win._getPixViewMatrix(),
                transpose=True)
            gt.setUniformMatrix(
                prog,
                self.win._getUniformLocation(prog, b'uProjectionMatrix'),
                self.win._projectionMatrix,
                transpose=True)

            # (the attribute pointers are those of no vertex array object)
            gl.glBindVertexArray(0)
            nVerts = self._bindGlyphBuffer()
            if nVerts:
                for attrib, size, offset in _GLYPH_ATTRIBS:
                    gl.glEnableVertexAttribArray(attrib)
                    gl.glVertexAttribPointer(
                        attrib, size, gl.GL_FLOAT, gl.GL_FALSE,
                        _GLYPH_STRIDE, offset)
                gl.glDrawArrays(gl.GL_QUADS, 0, nVerts)
                for attrib, _, _ in _GLYPH_ATTRIBS:
                    gl.glDisableVertexAttribArray(attrib)
            gl.glBindBuffer(gl.GL_ARRAY_BUFFER, 0)

            gt.useProgram(None)

            gl.glActiveTexture(gl.GL_TEXTURE0)
            gl.glBindTexture(gl.GL_TEXTURE_2D, 0)
            gl.glDisable(gl.GL_TEXTURE_2D)

            if self.hasFocus:  # draw caret line
                self.caret.draw()

        # Draw placeholder if blank
        if self.editable and len(self.text) == 0:
            self._getPlaceholder().draw()

        if self.container is not None:
            self.container.disable()

    def _placeOverflow(self):
        """Put the aperture which clips overflowing text on the content box,
        and the scrollbar just past the box's right side, both in the box's
        (rotated) frame and turned with it, if the box has changed since they
        were last placed.
        """
        rest = self._contentRestPix
        boxSize = np.array(self._size.pix, float)
        contentSize = np.array(self.contentBox._size.pix, float)
        key = (tuple(rest), tuple(boxSize), tuple(contentSize), self.ori)
        if key == self._overflowKey:
            return
        self._overflowKey = key
        if self.container is not None:
            aperture = self.container
            # each setter redraws the aperture's mask unless told not to, so
            # tell the first two not to
            aperture._needReset = False
            aperture.pos = layout.Position(rest, units='pix', win=self.win)
            aperture._needReset = False
            aperture.size = layout.Size(contentSize, units='pix', win=self.win)
            aperture.ori = self.ori
            # (redrawing the mask turns it on, but it's only wanted for the text)
            aperture.disable()
        if self.scrollbar is not None:
            offset = np.dot((boxSize[0] * 1.05 / 2, 0), self._rotationMatrix)
            self.scrollbar.place(
                pos=layout.Position(rest + offset, units='pix', win=self.win),
                size=layout.Size((boxSize[0] * 0.05, boxSize[1] / 1.2), units='pix', win=self.win),
                ori=self.ori)

    def reset(self):
        """Resets the TextBox2 to hold **whatever it was given on initialisation**"""
        # Reset contents
        self.text = self.startText

    def clear(self):
        """Resets the TextBox2 to a blank string"""
        # Clear contents
        self.text = ""

    def contains(self, x, y=None, units=None, tight=False):
        """Returns True if a point x,y is inside the stimulus' border.

        Can accept variety of input options:
            + two separate args, x and y
            + one arg (list, tuple or array) containing two vals (x,y)
            + an object with a getPos() method that returns x,y, such
                as a :class:`~psychopy.event.Mouse`.

        Returns `True` if the point is within the area defined either by its
        `border` attribute (if one defined), or its `vertices` attribute if
        there is no .border. This method handles
        complex shapes, including concavities and self-crossings.

        Note that, if your stimulus uses a mask (such as a Gaussian) then
        this is not accounted for by the `contains` method; the extent of the
        stimulus is determined purely by the size, position (pos), and
        orientation (ori) settings (and by the vertices for shape stimuli).

        See Coder demos: shapeContains.py
        See Coder demos: shapeContains.py
        """
        if tight:
            # (`boundingBox` is brought up to date with any changes first)
            return self.boundingBox.contains(x, y, units)
        else:
            return self.box.contains(x, y, units)

    def overlaps(self, polygon, tight=False):
        """Returns `True` if this stimulus intersects another one.

        If `polygon` is another stimulus instance, then the vertices
        and location of that stimulus will be used as the polygon.
        Overlap detection is typically very good, but it
        can fail with very pointy shapes in a crossed-swords configuration.

        Note that, if your stimulus uses a mask (such as a Gaussian blob)
        then this is not accounted for by the `overlaps` method; the extent
        of the stimulus is determined purely by the size, pos, and
        orientation settings (and by the vertices for shape stimuli).

        Parameters

        See coder demo, shapeContains.py
        """
        if tight:
            # (`boundingBox` is brought up to date with any changes first)
            return self.boundingBox.overlaps(polygon)
        else:
            return self.box.overlaps(polygon)

    def _addRenderOnlyChar(self, x, y, vertices, glyph, alphaCorrection=1):
        """
        Add a character which is drawn but not actually part of the text (e.g.
        a hyphen where a word is broken), after the characters of the text so
        that theirs are still found by their index in the text
        """
        # Get coordinates of glyph texture
        self._texcoords = np.vstack([
            self._texcoords,
            [glyph.texcoords[0], glyph.texcoords[1]],
            [glyph.texcoords[0], glyph.texcoords[3]],
            [glyph.texcoords[2], glyph.texcoords[3]],
            [glyph.texcoords[2], glyph.texcoords[1]],
        ])
        # Get coords of box corners
        top = y + glyph.offset[1]
        bot = top - glyph.size[1]
        mid = x + glyph.offset[0] + glyph.size[0] * alphaCorrection / 2
        left = mid - glyph.size[0] * alphaCorrection / 2
        right = mid + glyph.size[0] * alphaCorrection / 2
        vertices = np.vstack([
            vertices,
            [left, top],
            [left, bot],
            [right, bot],
            [right, top],
        ])
        # Make same colour as other text
        self._colors = np.vstack([
            self._colors,
            self._glyphColor,
            self._glyphColor,
            self._glyphColor,
            self._glyphColor,
        ])

        return vertices

    @property
    def boundingBox(self):
        """A :class:`~psychopy.visual.Rect` wrapped tightly around the text
        (in 'pix' units, and turned with it), up to date with any changes.
        Only drawn in debug mode.
        """
        self._ensureLayout()
        if self._needVertexUpdate:
            self._updateVertices()
        if '_boundingBox' not in self.__dict__:
            # made the first time it's asked for, as most textboxes never need it
            self._boundingBox = Rect(
                self.win,
                units='pix', pos=(0, 0), size=(0, 0),
                colorSpace=self.colorSpace, lineColor='blue', fillColor=None,
                lineWidth=1, opacity=int(debug),
                autoLog=False
            )
        box = self._boundingBox
        box.win = self.win
        box.size = self._tightSize.pix
        box.pos = self._tightPos.pix
        box.ori = self._tightOri
        return box

    def _updateVertices(self):
        """Sets Stim.verticesPix and ._borderPix from pos, size, ori,
        flipVert, flipHoriz
        """
        self._ensureLayout()
        # check whether stimulus needs flipping in either direction
        flip = np.array([1, 1])
        if hasattr(self, 'flipHoriz') and self.flipHoriz:
            flip[0] = -1  # True=(-1), False->(+1)
        if hasattr(self, 'flipVert') and self.flipVert:
            flip[1] = -1  # True=(-1), False->(+1)

        verts = self._vertices.pix
        self.__dict__['verticesPix'] = verts
        self._glyphBufferStale = True

        # tight bounding box, around the glyphs in the text's own frame so that
        # it turns with the text (see `boundingBox`)
        if len(verts):
            if self.ori % 360 == 0:
                lo, hi = verts.min(axis=0), verts.max(axis=0)
                mid = (lo + hi) / 2
                tightOri = self.ori
            else:
                # glyphs are drawn at (laid out).dot(rotation) * flip + centre
                # (see `_layout` and `layout.Vertices.getas`), so undo that
                glyphFlip = self._vertices._flip[0]
                rot = self._rotationMatrix
                centre = self._vertices.pos.pix + np.multiply(
                    self._vertices.anchorAdjust, self._vertices.size.pix)
                own = ((verts - centre) * glyphFlip).dot(rot.T)
                lo, hi = own.min(axis=0), own.max(axis=0)
                mid = ((lo + hi) / 2).dot(rot) * glyphFlip + centre
                # flipping one axis turns the text the other way
                tightOri = -self.ori if glyphFlip[0] * glyphFlip[1] < 0 else self.ori
            self._tightSize.pix = hi - lo
            self._tightPos.pix = mid
            self._tightOri = tightOri
        else:
            self._tightSize.pix = (0, 0)
            self._tightPos.pix = self._pos.pix
            self._tightOri = self.ori
        # box (larger than bounding box) needs anchor offest adding
        self.box.pos = self.pos
        self.box.size = self.size  # this might have changed from _requested

        self._needVertexUpdate = False

    def _onText(self, chr):
        """Called by the window when characters are received"""
        if chr == '\t':
            self.win.nextEditable()
            return
        if chr == '\r':  # make it newline not Carriage Return
            chr = '\n'
        self.addCharAtCaret(chr)
        if self.onTextCallback:
            self.onTextCallback()

    def _onCursorKeys(self, key):
        """Called by the window when cursor/del/backspace... are received"""
        if key == 'MOTION_UP':
            self.caret.row -= 1
        elif key == 'MOTION_DOWN':
            self.caret.row += 1
        elif key == 'MOTION_RIGHT':
            self.caret.char += 1
        elif key == 'MOTION_LEFT':
            self.caret.char -= 1
        elif key == 'MOTION_BACKSPACE':
            self.deleteCaretLeft()
        elif key == 'MOTION_DELETE':
            self.deleteCaretRight()
        elif key == 'MOTION_NEXT_WORD':
            pass
        elif key == 'MOTION_PREVIOUS_WORD':
            pass
        elif key == 'MOTION_BEGINNING_OF_LINE':
            self.caret.char = 0
        elif key == 'MOTION_END_OF_LINE':
            self.caret.char = END_OF_THIS_LINE
        elif key == 'MOTION_NEXT_PAGE':
            pass
        elif key == 'MOTION_PREVIOUS_PAGE':
            pass
        elif key == 'MOTION_BEGINNING_OF_FILE':
            pass
        elif key == 'MOTION_END_OF_FILE':
            pass
        else:
            print("Received unhandled cursor motion type: ", key)

    def getCharAtPos(self, pos):
        """Get the character index at a given position.
        
        This can be used to determine what character is under the specified 
        position in the stimulus.

        Parameters
        ----------
        pos : list, tuple
            Position in stimulus units.

        Returns
        -------
        int or None
            Index of character at the given position. Returns None if no 
            character is at the given position or if the position is outside
            the stimulus bounds.
            
        """
        px, py = pos[0] * 2.0, pos[1] * 2.0   # why x2?

        # read verticies in blocks of 4 (only the text's characters, which come
        # before any which are only drawn, such as hyphens)
        for i in range(0, len(self._text) * 4, 4):
            # get the four corners of the character
            charVertices = self.vertices[i:i + 4]
            
            x0, y0 = charVertices[0]  # top-left
            x1, y1 = charVertices[2]  # bottom-right

            # check if the mouse is within the bounds of the character
            if x0 <= px <= x1 and y0 >= py >= y1:
                toReturn = i // 4
                return toReturn

        return None

    def _onMouse(self):
        """Called by the window when the mouse is inside the stimulus.
        """

        if not self.editable:
            return

        # get button state
        buttons = self.mouse.getPressed()
        leftMbDn, middleMbDn, rightMbDn = buttons
        if leftMbDn:
            # get the character index at the given position
            charIdxAtPointer = self.getCharAtPos(self.mouse.getPos())

            if charIdxAtPointer:
                self.caret.index = charIdxAtPointer

    @property
    def hasFocus(self):
        if self.win and self.win.currentEditable == self:
            return True
        return False

    @hasFocus.setter
    def hasFocus(self, focus):
        if focus is False and self.hasFocus:
            # If focus is being set to False, tell window to
            # give focus to next editable.
            if self.win:
                self.win.nextEditable()
                # if there's no other to give it to, focus comes back to
                # this one, so take it away from all of them
                if self.win.currentEditable is self:
                    self.win.currentEditable = None
        elif focus is True and self.hasFocus is False:
            # If focus is being set True, set textbox instance to be
            # window.currentEditable.
            if self.win:
                self.win.currentEditable=self
        return False

    def getText(self):
        """Returns the current text in the box, including formatting tokens."""
        return self.text

    @property
    def visibleText(self):
        """Returns the current visible text in the box"""
        return self._text

    def getVisibleText(self):
        """Returns the current visible text in the box"""
        return self.visibleText

    def setText(self, text=None, log=None):
        """Usually you can use 'stim.attribute = value' syntax instead,
        but use this method if you need to suppress the log message.
        """
        setAttribute(self, 'text', text, log)

    def setHeight(self, height, log=None):
        """Usually you can use 'stim.attribute = value' syntax instead,
        but use this method if you need to suppress the log message. """
        setAttribute(self, 'height', height, log)

    def setFont(self, font, log=None):
        """Usually you can use 'stim.attribute = value' syntax instead,
        but use this method if you need to suppress the log message.
        """
        setAttribute(self, 'font', font, log)

    @attributeSetter
    def placeholder(self, value):
        """
        Text to display when textbox is editable and has no content.
        """
        # Store value
        self.__dict__['placeholder'] = value
        # Set placeholder object text
        if hasattr(self, "_placeholder"):
            self._placeholder.text = value

    def setPlaceholder(self, value, log=False):
        """
        Set text to display when textbox is editable and has no content.
        """
        self.placeholder = value

    def _getPlaceholder(self):
        """The box which shows the placeholder text, made the first time it's
        needed: most text boxes are never both editable and empty, and making
        one costs about as much as making the text box itself."""
        if '_placeholder' not in self.__dict__:
            self._placeholder = PlaceholderText(self, self.placeholder)
        else:
            # settings which aren't passed on to it when they're set
            self._placeholder.follow(self)
        return self._placeholder

    def _placeholderSize(self):
        """The size of the box showing the placeholder text: the content
        box's, with None in the dimensions this textbox fits its text in, so
        the placeholder fits its own text likewise."""
        size = list(getattr(self.contentBox._size, self.contentBox.units))
        for i, fits in enumerate(self.__dict__.get('_sizeFits', (False, False))):
            if fits:
                size[i] = None
        return size

    @staticmethod
    def _noneDims(value):
        """Which dimensions of a size are given as None, i.e. fit the text
        (a size of None as a whole is the default size, which doesn't)."""
        if isinstance(value, (list, tuple)) or (
                isinstance(value, np.ndarray) and value.dtype == object):
            if len(value) == 2:
                return tuple(v is None for v in value)
        return (False, False)

    def _fitToText(self, textSize):
        """Size the textbox to fit its text (plus padding), in the dimensions
        given as None, keeping it at its anchor point. An empty editable
        textbox fits its placeholder text instead.

        Parameters
        ----------
        textSize : tuple
            Width (of the widest line) and height of the text, in pix.

        Returns
        -------
        bool
            Whether the size changed.
        """
        fits = self._sizeFits
        # (read as set, as this can be laid out before it's been set)
        placeholder = self.__dict__.get('placeholder')
        if not self._text and self.__dict__.get('_editable') and placeholder:
            placeholder = self._getPlaceholder()
            placeholder._ensureLayout()
            textSize = placeholder.contentBox._size.pix
        contentSize = np.array(self.contentBox._size.pix, float)
        for i in range(2):
            if fits[i]:
                # (at least a pixel, as the text is laid out relative to it)
                contentSize[i] = max(float(textSize[i]), 1.0)
        if np.array_equal(contentSize, self.contentBox._size.pix):
            return False
        self._size = layout.Size(
            contentSize + 2 * np.array(self._padding.pix, float), units='pix',
            win=self.win)
        self.box.size = self._size
        self.contentBox.size = layout.Size(contentSize, units='pix', win=self.win)
        if hasattr(self, "_placeholder"):
            self._placeholder.size = self._placeholderSize()
        self._placeContent()
        return True


class Caret(ColorMixin):
    """
    Class to handle the caret (cursor) within a textbox. Do **not** call without a textbox.

    Parameters
    ----------
    textbox : psychopy.visual.TextBox2
        Textbox which caret corresponds to
    color : list, tuple, str
        Caret colour
    width : int, float
        Width of caret line
    colorSpace : str
        Sets the colorspace, changing how values passed to `color` are
        interpreted.

    Attributes
    ----------
    visible : bool
        Whether the caret is visible
    row : int
        Textbox row which caret is on
    char : int
        Text character within row which caret is on
    index : int
        Index of character which caret is on
    vertices : list, tuple
        Coordinates of each corner of caret
    """

    def __init__(self, textbox, color, width, colorSpace='rgb'):
        self.textbox = textbox
        self.index = len(textbox._text)  # start off at the end
        self.autoLog = False
        self.width = width
        self.units = textbox.units
        self.colorSpace = colorSpace
        self.color = color

    @property
    def textbox(self):
        """Textbox which caret corresponds to, or `None` if it has since been
        deleted.

        Only a weak reference to it is kept, as the textbox holds its caret and
        a strong reference back would form a reference cycle, keeping deleted
        textboxes (and their textures etc.) alive until the cyclic garbage
        collector happens to run, see
        https://github.com/psychopy/psychopy/issues/7459.
        """
        return self._textboxRef()

    @textbox.setter
    def textbox(self, value):
        self._textboxRef = weakref.ref(value)

    def _drawLegacyGL(self):
        """Legacy drawing code for older GL versions.
        """
        # If no override and conditions are met, or override is True, draw
        gl.glLineWidth(self.width * self.textbox.win.pixScaleFactor)
        gl.glColor4f(
            *self._foreColor.rgba1
        )
        gl.glBegin(gl.GL_LINES)
        gl.glVertex2f(self.vertices[0, 0], self.vertices[0, 1])
        gl.glVertex2f(self.vertices[1, 0], self.vertices[1, 1])
        gl.glEnd()

    def draw(self, override=None):
        """
        Draw the caret

        Parameters
        ==========
        override : bool or None
            Set to True to always draw the caret, to False to never draw the caret, or leave as None to
            draw only according to the usual conditions (being visible and within the correct timeframe
            for the flashing effect)
        """
        if override is None:
            # If no override, draw only if conditions are met
            if not self.visible:
                return
            # Flash every other second
            if core.getTime() % 1 > 0.6:
                return
        elif not override:
            # If override is False, never draw
            return
        
        if USE_LEGACY_GL:
            self._drawLegacyGL()
            return

        # If no override and conditions are met, or override is True, draw
        prog = self.win._progSignedFrag
        gt.useProgram(prog)
        gt.setLineWidth(self.width)
        gt.setUniformValue(prog, 'uColor', self._foreColor.rgba1)
        gt.setUniformMatrix(
            prog, 
            b'uProjectionMatrix', 
            self.win.projectionMatrix,
            transpose=True)
        gt.setUniformMatrix(
            prog, 
            b'uModelViewMatrix', 
            self.win._getPixViewMatrix(),
            transpose=True)
        gt.drawClientArrays({
            'gl_Vertex': self.vertices}, 'lines')
        gt.useProgram(None)

    @property
    def visible(self):
        return self.textbox.hasFocus

    @property
    def row(self):
        """What row is caret on?"""
        self.textbox._ensureLayout()
        # Check that index is with range of all character indices
        if len(self.textbox._lineNs) == 0:  # no chars at all
            return 0
        elif self.index > len(self.textbox._lineNs):
            self.index = len(self.textbox._lineNs)
        # Get line of index
        if self.index >= len(self.textbox._lineNs):
            if len(self.textbox._lineBottomsRel) - 1 > self.textbox._lineNs[-1]:
                return len(self.textbox._lineBottomsRel) - 1
            return self.textbox._lineNs[-1]
        else:
            return self.textbox._lineNs[self.index]

    @row.setter
    def row(self, value):
        """Use line to index conversion to set index according to row value"""
        self.textbox._ensureLayout()
        # Figure out how many characters into previous row the cursor was
        charsIn = self.char
        nRows = len(self.textbox._lineLenChars)
        # If new row is more than total number of rows, move to end of last row
        if value >= nRows:
            value = nRows
            charsIn = self.textbox._lineLenChars[-1]
        # If new row is less than 0, move to beginning of first row
        elif value < 0:
            value = 0
            charsIn = 0
        elif value == nRows-1 and charsIn > self.textbox._lineLenChars[value]:
            # last row last char
            charsIn = self.textbox._lineLenChars[value]
        elif charsIn > self.textbox._lineLenChars[value]-1:
            # end of a middle row (account for the newline)
            charsIn = self.textbox._lineLenChars[value]-1
        # Set new index in new row
        self.index = sum(self.textbox._lineLenChars[:value]) + charsIn

    @property
    def char(self):
        """What character within current line is caret on?"""
        self.textbox._ensureLayout()
        # Check that index is with range of all character indices
        self.index = min(self.index, len(self.textbox._lineNs))
        self.index = max(self.index, 0)
        # Get first index of line, subtract from index to get char
        return self.index - sum(self.textbox._lineLenChars[:self.row])
    @char.setter
    def char(self, value):
        """Set character within row"""
        self.textbox._ensureLayout()
        # If setting char to less than 0, move to last char on previous line
        row = self.row
        if value < 0:
            if row == 0:
                value = 0
            else:
                row -= 1
                value = self.textbox._lineLenChars[row]-1  # end of that row
        elif row >= len(self.textbox._lineLenChars)-1 and \
                value >= self.textbox._lineLenChars[-1]:
            # this is the last row
            row = len(self.textbox._lineLenChars)-1
            value = self.textbox._lineLenChars[-1]
        elif value == END_OF_THIS_LINE:
            value = self.textbox._lineLenChars[row]-1
        elif value >= self.textbox._lineLenChars[row]:
            # end of this row (not the last) so go to next
            row += 1
            value = 0
        # then calculate index
        if row:  # if not on first row
            self.index = sum(self.textbox._lineLenChars[:row]) + value
        else:
            self.index = value

    @property
    def vertices(self):
        textbox = self.textbox
        textbox._ensureLayout()
        # check we have a caret index
        if self.index is None or self.index > len(textbox._text):
            self.index = len(textbox._text)
        if self.index < 0:
            self.index = 0
        # Get vertices of caret based on characters and index
        ii = self.index
        if textbox.vertices.shape[0] == 0:
            # If there are no chars, put caret at start position (determined by alignment)
            if textbox.alignment[1] == "bottom":
                bottom = min(textbox.contentBox._vertices.pix[:, 1])
            elif textbox.alignment[1] == "center":
                bottom = (min(textbox.contentBox._vertices.pix[:, 1]) + max(textbox.contentBox._vertices.pix[:, 1]) - textbox.glFont.ascender - textbox.glFont.descender) / 2
            else:
                bottom = max(textbox.contentBox._vertices.pix[:, 1]) - textbox.glFont.ascender
            if textbox.alignment[0] == "right":
                x = max(textbox.contentBox._vertices.pix[:, 0])
            elif textbox.alignment[0] == "center":
                x = (min(textbox.contentBox._vertices.pix[:, 0]) + max(textbox.contentBox._vertices.pix[:, 0])) / 2
            else:
                x = min(textbox.contentBox._vertices.pix[:, 0])
        else:
            # Otherwise, get caret position from character vertices
            if self.index >= len(textbox._lineNs):
                if len(textbox._lineBottomsRel) - 1 > textbox._lineNs[-1]:
                    x = textbox._lineWidths[len(textbox._lineBottomsRel) - 1]
                else:
                    # If the caret is after the last char, position it to the right
                    chrVerts = textbox._vertices.pix[range((ii-1) * 4, (ii-1) * 4 + 4)]
                    x = chrVerts[2, 0]  # x-coord of left edge (of final char)
            else:
                # Otherwise, position it to the left
                chrVerts = textbox._vertices.pix[range(ii * 4, ii * 4 + 4)]
                x = chrVerts[1, 0]  # x-coord of right edge
            # Get top of this line
            bottom = textbox._lineBottoms[self.row]
        # Top will always be line bottom + font height
        if self.textbox.flipVert:
            top = bottom - self.textbox.glFont.size
        else:
            top = bottom + self.textbox.glFont.size
        return np.array([
            [x, bottom],
            [x, top]
        ])


class Styling:
    """
    Handles styling for a block of text.

    Parameters
    ----------
    text : str
        Raw text from which to generate visible text and styling arrays
    syntax : str
        Syntax to use for styling, one of...
            - "md": Markdown, recommended for local experiments.
            - "html": For (limited) compatibility with online experiments. Not recommended for local experiments.
            - "raw": No formatting, text is presented as-is.
    languageStyle : str
        One of...
            - "LTR": Text reads left-to-right (e.g. as in English)
            - "RTL": Text reads right-to-left (e.g. as in Hebrew)
            - "arabic": Text is arabic (same as RTL but with additional transformations specific to arabic)
    """

    def __init__(self, text, syntax="md", languageStyle="LTR"):
        self.text = text
        # rolling tally of characters substituted when filtering for visible text
        self.subadj = 0
        self.adjustments = []
        # maps indices in visible text to styles
        self.indices = []
        # do we need arabic or bidi transformation?
        self.needsBidi = languageStyle.lower() in ("rtl", "arabic")
        self.needsArabic = languageStyle.lower() == "arabic"
        # define regex patterns according to syntax
        self.patterns = {}
        self.escapes = []
        if syntax == "md":
            # regex patterns for formatting markdown-style
            if self.needsBidi:
                self.patterns = {
                    'color': r"\[colou?r\/\](?P<content>.+?)\[colou?r *= *(?P<color>.+?)(?: +space *= *(?P<space>.+?))?\]", 
                    'bolditalic': r"(?<![\*\\])\*\*\*(?P<content>[^\*]+?)\*\*\*(?!\*)",
                    'bold': r"(?<![\*\\])\*\*(?P<content>[^\*]+?)\*\*(?!\*)",
                    'italic': r"(?<![\*\\])\*(?P<content>[^\*]+?)\*(?!\*)"
                }
            else:
                self.patterns = {
                    'color': r"\[colou?r *= *(?P<color>.+?)(?: +space *= *(?P<space>.+?))?\](?P<content>.+?)\[\/colou?r\]", 
                    'bolditalic': r"(?<![\*\\])\*\*\*(?P<content>[^\*]+?)\*\*\*(?!\*)",
                    'bold': r"(?<![\*\\])\*\*(?P<content>[^\*]+?)\*\*(?!\*)",
                    'italic': r"(?<![\*\\])\*(?P<content>[^\*]+?)\*(?!\*)"
                }
            # escape patterns for formatting-relevant characters
            self.escapes = [
                r"\\(?P<content>\*)"
            ]
        elif syntax == "html":
            # regex patterns for formatting html-style
            if self.needsBidi:
                self.patterns = {
                    'color': r"<span\/>(?P<content>.+?)<span +style=[\"']color: *(?P<color>[^\"';]+?) *;?[\"']>", 
                    'bolditalic': r"(?:<b\/><i\/>|<i\/><b\/>)(?P<content>.+?)(?:<b><i>|<i><b>)",
                    'italic': r"(?<!<b\/>)<i\/>(?P<content>.+?)<i>(?!<b>)",
                    'bold': r"(?<!<i\/>)<b\/>(?P<content>.+?)<b>(?!<i>)"
                }
                # hide all other HTML tags
                self.escapes = [
                    r"<.+?\/>(?P<content>.*?)<(?!(?:\/|b|i|span)).+?>"
                ]
            else:
                self.patterns = {
                    'color': r"<span +style=[\"']color: *(?P<color>[^\"';]+?) *;?[\"']>(?P<content>.+?)<\/span>", 
                    'bolditalic': r"(?:<b><i>|<i><b>)(?P<content>.+?)(?:<\/b><\/i>|<\/i><\/b>)",
                    'bold': r"(?<!<i>)<b>(?!<i>)(?P<content>.+?)(?<!<\/i>)<\/b>(?!<\/i>)",
                    'italic': r"(?<!<b>)<i>(?!<b>)(?P<content>.+?)(?<!<\/b>)<\/i>(?!<\/b>)"
                }
                # hide all other HTML tags
                self.escapes = [
                    r"<(?!(?:\/|b|i|span)).+?>(?P<content>.*?)<\/.+?>"  
                ]

    @property
    def arabicReshaper(self):
        """Reshaper used to transform arabic text (`ArabicReshaper`). This is
        shared by all `Styling` objects and built the first time it's needed.
        """
        return _getArabicReshaper()

    def raw2visible(self, index):
        """
        Convert an index in the raw text string to the same index in the visible text string

        Parameters
        ----------
        index : int
            Index to convert
        """
        # start off with index as is
        target = index
        # iterate through points where indices change
        for thisAdj in self.adjustments:
            if thisAdj[0] <= index:
                target -= thisAdj[2]
            else:
                break

        return target
    
    def visible2raw(self, index):
        """
        Convert an index in the visible text string to the same index in the raw text string

        Parameters
        ----------
        index : int
            Index to convert
        """
        # start off with index as is
        target = index
        # iterate through points where indices change
        for thisAdj in self.adjustments:
            if thisAdj[1] < index:
                target += thisAdj[2]
            else:
                break

        return target

    
    def getVisibleTextAndStyling(self):
        """
        Get the visible text and matching styling arrays for this object's text..

        Returns
        -------
        str
            Visible text, with styling tags removed
        dict[str:np.ndarray]
            Dict of numpy arrays, each with an entry per character in visible text, indicating the 
            state of that style for that character
        """
        # reset indices and adjustment
        self.subadj = 0
        self.indices = []
        self.adjustments = []
        # start with raw text
        visibleText = transformedText = self.text
        # reshape text using bidi
        if self.needsArabic:
            visibleText = transformedText = self.arabicReshaper.reshape(transformedText)
        if self.needsBidi:
            visibleText = transformedText = bidi.get_display(transformedText)
        # get matches for all patterns
        matches = []
        for style, pattern in self.patterns.items():
            for match in re.finditer(
                pattern=pattern,
                string=transformedText
            ):
                # store their start index, style and the match object
                matches.append(
                    (match.start(), style, match)
                )
            # strip syntax
            visibleText = re.sub(
                pattern=pattern,
                repl=r"\g<content>",
                string=visibleText
            )
        # substitute escaped characters
        for escape in self.escapes:
            for match in re.finditer(
                pattern=escape,
                string=transformedText
            ):
                # store as with patterns, but with style as "escape"
                matches.append(
                    (match.start(), "escape", match)
                )
            # do substitution
            visibleText = re.sub(
                pattern=escape,
                repl=r"\g<content>",
                string=visibleText
            )
        # sort matches chronologically
        matches.sort(
            key=lambda item: item[0]
        )
        # map styles to index in visible text array
        for _, style, match in matches:
            self._processMatchIndices(style, match)
        # create by-character arrays for each style
        styling = {
            style: [None] * len(visibleText)
            for style in self.patterns
        }
        # apply relevant information to arrays from indices
        for item in self.indices:
            for i in range(item['start'], item['end']):
                if "color" in item:
                    # create color object
                    if "space" in item:
                        col = Color(item['color'], item['space'])
                    else:
                        col = Color(item['color'], "named")
                    # get value in rgb255
                    styling[item['style']][i] = col.render('rgba1')
                else:
                    # otherwise apply boolean
                    styling[item['style']][i] = True
        
        return visibleText, styling
    
    def _processMatchIndices(self, style, match):
        """
        Mark a region of text as needing a given styling

        Parameters
        ----------
        style : string
            Styling to apply to range, allowed values are:
                - "color": A given color
                - "bolditalic": Bold and italic
                - "bold": Bold
                - "italic": Italic
                - "escape": No style, just apply index adjustment (for when an escaped char was subtituted)
        match : re.Match
            Regex match for the target area, including the syntax identifying it (e.g. 
            "[color=red]some red text[/color]", not just "some red text")
        """
        # store style
        item = {
            'style': style
        }
        # get span of content within matched string
        span = match.span("content")
        start = match.start()
        end = match.end()
        # store where the match will be in visible text string
        item['start'] = start + self.subadj
        item['end'] = item['start'] + span[1] - span[0]
        # adjust for characters removed from start
        self.adjustments.append(
            (span[0], item['start'], span[0] - start)
        )
        self.subadj -= span[0] - start
        # adjust for characters removed from end
        self.adjustments.append(
            (end, item['end'], end - span[1])
        )
        self.subadj -= end - span[1]
        # if adjusting for an escaped char, we're done now
        if style == "escape":
            return
        # if we have a color, store it
        try:
            item['color'] = match.group("color")
        except IndexError:
            pass
        # if we have a color space, store it
        try:
            item['space'] = match.group("space")
        except IndexError:
            pass
        # store
        self.indices.append(item)


class PlaceholderText(TextBox2):
    """
    Subclass of TextBox2 used only for presenting placeholder text, should never be called outside of TextBox2's init
    method.
    """
    def __init__(self, parent, text):
        # Should only ever be called from a textbox, make sure parent is a textbox
        assert isinstance(parent, TextBox2), "Parent of PlaceholderText object must be of type visual.TextBox2"
        # colour settings, which `follow` compares against the parent's
        self._followedColor = self._parentColor(parent)
        # Create textbox sdfs df
        TextBox2.__init__(
            self, parent.win, text,
            # the parent's font as it is, so it's at the same size, bold,
            # italic and line spacing (and the same if it was given ready-made)
            font=parent.glFont,
            units=parent.contentBox.units, anchor=parent.contentBox.anchor,
            pos=parent.contentBox.pos,  size=parent._placeholderSize(),
            ori=parent.ori,
            letterHeight=parent.letterHeight,
            # the parent's colour as rgb, as its `color` has its contrast
            # applied, which would then be applied again
            color=self._followedColor[0], colorSpace='rgb',
            contrast=parent.contrast,
            fillColor=None,
            borderColor=None,
            opacity=self._followedColor[1],
            padding=0,  # gap between box and text
            alignment=parent.alignment,
            letterSpacing=parent.letterSpacing,
            hyphenate=parent.hyphenate,
            flipHoriz=parent.flipHoriz,
            flipVert=parent.flipVert,
            languageStyle=parent.languageStyle,
            editable=False,
            overflow=parent.overflow,
            lineBreaking=parent._lineBreaking,
            autoLog=False, autoDraw=False
        )

    @staticmethod
    def _parentColor(parent):
        """The parent's text colour (as rgb), the opacity to show placeholder
        text at (half the parent's) and the parent's contrast."""
        opacity = parent.opacity
        if opacity is None:
            opacity = 1
        return (tuple(np.ravel(parent._foreColor.rgb)), 0.5 * opacity,
                parent.contrast)

    def follow(self, parent):
        """Take on any of the parent's settings which have changed since this
        was made or last followed them, other than those its setters pass on
        as they're set (position, size, units, orientation, letter height,
        alignment, language style and the text).

        Parameters
        ----------
        parent : TextBox2
            The text box this shows the placeholder text of.
        """
        # font (which has the parent's size, bold, italic and line spacing)
        if self.glFont is not parent.glFont:
            self.font = parent.glFont
        # colour
        color = self._parentColor(parent)
        if color != self._followedColor:
            self._followedColor = color
            self.color = color[0]
            self.contrast = color[2]
            self.opacity = color[1]
        # layout
        for name in ('flipHoriz', 'flipVert', 'overflow', 'letterSpacing',
                     'hyphenate'):
            value = getattr(parent, name)
            if getattr(self, name) != value:
                setattr(self, name, value)

