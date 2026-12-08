#!/usr/bin/env python
# -*- coding: utf-8 -*-

# Part of the PsychoPy library
# Copyright (C) 2002-2018 Jonathan Peirce (C) 2019-2025 Open Science Tools Ltd.
# Distributed under the terms of the GNU General Public License (GPL).

"""The scrollbar of a scrolling TextBox2, which turns with its box"""

import numpy as np

from psychopy import layout
from ..basevisual import WindowMixin
from ..slider import Slider


class TextBoxScrollbar(Slider):
    """A Slider laid out in its own frame, then turned by `ori` about its `pos`,
    so that it can turn with the TextBox2 it scrolls.

    A plain Slider uses `ori` only to swap its width and height on screen, and
    keeps its parts upright. Here `size` is the bar's own (width, length) at
    any `ori`, and the line, marker and click area are all turned, as is the
    mapping between the mouse and the rating.
    """

    @property
    def extent(self):
        # laid out unturned, so its extent is just its size
        return tuple(self.size)

    @extent.setter
    def extent(self, value):
        self._extent = layout.Size(self.extent, self.units, self.win)

    def place(self, pos, size, ori):
        """Put the bar's centre at `pos`, give it its own `size` (width, length)
        and turn it by `ori` (degrees clockwise), laying it out once.
        """
        self.ori = ori
        WindowMixin.pos.fset(self, pos)
        WindowMixin.size.fset(self, size)
        self._layout()

    def _turn(self, pix, inverse=False):
        """Turn points (in pix) about the bar's centre by its `ori`, or back"""
        radians = np.radians(self.ori)
        rotation = np.array([[np.cos(radians), -np.sin(radians)],
                             [np.sin(radians), np.cos(radians)]])
        if inverse:
            rotation = rotation.T
        centre = np.array(self._pos.pix, float)
        return (np.asarray(pix, float) - centre).dot(rotation) + centre

    def _ratingToPos(self, rating):
        pos = Slider._ratingToPos(self, rating)
        pix = layout.Position(pos, units=self.units, win=self.win).pix
        turned = layout.Position(self._turn(pix), units='pix', win=self.win)
        return getattr(turned, self.units)

    def _posToRating(self, pos):
        pix = layout.Position(pos, units=self.win.units, win=self.win).pix
        upright = layout.Position(self._turn(pix, inverse=True), units='pix', win=self.win)
        return Slider._posToRating(self, getattr(upright, self.win.units))

    def _layout(self):
        Slider._layout(self)
        for stim in (self.line, self.marker, self.validArea):
            stim.ori = self.ori
        # laying out puts the marker at the rating (or the middle, if there's
        # none yet), so put it back at markerPos when next drawn
        self._updateMarkerPos = True
