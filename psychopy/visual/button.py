#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Creates a button"""

# Part of the PsychoPy library
# Copyright (C) 2002-2018 Jonathan Peirce (C) 2019-2025 Open Science Tools Ltd.
# Distributed under the terms of the GNU General Public License (GPL).
import numpy as np

from psychopy import event, core, layout
from psychopy.tools.attributetools import attributeSetter
from psychopy.visual import TextBox2
from psychopy.visual.shape import ShapeStim
from psychopy.constants import (NOT_STARTED, STARTED, PLAYING, PAUSED, STOPPED, FINISHED, PRESSED, RELEASED, FOREVER)

__author__ = 'Anthony Haffey & Todd Parsons'


class ButtonStim(TextBox2):
    """
    A class for putting a button into your experiment. A button is essentially a TextBox with a Mouse component
    contained within it, making it easy to check whether it has been clicked on.
    """

    def __init__(self, win, text, font='Arvo',
                 pos=(0, 0), size=None, ori=0, padding=None, anchor='center', units=None,
                 color='white', fillColor='darkgrey', borderColor=None, borderWidth=0, colorSpace='rgb', opacity=None,
                 letterHeight=None, bold=True, italic=False,
                 name="", depth=0, autoLog=None,
                 ):
        # Initialise TextBox
        TextBox2.__init__(self, win, text, font, name=name,
                                 pos=pos, size=size, ori=ori, padding=padding, anchor=anchor, units=units,
                                 color=color, fillColor=fillColor, borderColor=borderColor, borderWidth=borderWidth, colorSpace=colorSpace, opacity=opacity,
                                 letterHeight=letterHeight, bold=bold, italic=italic,
                                 alignment='center', editable=False, depth=depth, autoLog=None)
        self.listener = event.Mouse(win=win)
        self.buttonClock = core.Clock()
        # Snapshot global click counts so prior clicks are ignored and quick
        # press+release clicks within a single frame are detected.
        self._lastClickCounts = list(event._mouseClickCounts)
        self._lastClickWasTransient = False
        self._sawFalseClickRead = False
        self._midFrameTransientClick = False
        self._pendingTransientClick = False
        # Attribute to save whether button was previously clicked
        self._wasClicked = False
        # Arrays to store times of clicks on and off
        self.timesOn = []
        self.timesOff = []

    @property
    def numClicks(self):
        """How many times has this button been clicked on?"""
        return len(self.timesOn)

    @property
    def wasClicked(self):
        """Was this button being held down on the previous frame?"""
        return getattr(self, '_wasClicked', False)

    @wasClicked.setter
    def wasClicked(self, value):
        # For a rapid press+release click, the mouse button is already up so
        # wasClicked stays False. Only re-queue the click for the next frame
        # when it arrived mid-frame after an earlier False read (Builder's
        # `wasClicked = btn.isClicked and btn.status == STARTED` pattern).
        sawTransient = getattr(self, '_lastClickWasTransient', False)
        sawMidFrame = getattr(self, '_midFrameTransientClick', False)
        self._lastClickWasTransient = False
        self._midFrameTransientClick = False
        self._sawFalseClickRead = False
        if value and sawTransient:
            if sawMidFrame:
                self._pendingTransientClick = True
            self._wasClicked = False
        else:
            self._wasClicked = bool(value)

    @property
    def isClicked(self):
        """Is this button currently being clicked on?"""
        # Update vertices
        if self._needVertexUpdate:
            self._updateVertices()
        # Poll live button press first so backend mouse events are dispatched.
        pressedIn = bool(self.listener.isPressedIn(self))
        currentCounts = list(event._mouseClickCounts)
        lastCounts = getattr(self, '_lastClickCounts', currentCounts)
        newClick = any(
            curr > prev for curr, prev in zip(currentCounts, lastCounts)
        )
        self._lastClickCounts = currentCounts
        if pressedIn:
            self._lastClickWasTransient = False
            self._sawFalseClickRead = False
            self._midFrameTransientClick = False
            self._pendingTransientClick = False
            return True
        if getattr(self, '_pendingTransientClick', False):
            self._pendingTransientClick = False
            self._midFrameTransientClick = False
            self._sawFalseClickRead = False
            self._lastClickWasTransient = True
            return True
        if newClick and bool(self.contains(self.listener)):
            self._midFrameTransientClick = getattr(self, '_sawFalseClickRead', False)
            self._sawFalseClickRead = False
            self._lastClickWasTransient = True
            return True
        self._lastClickWasTransient = False
        self._midFrameTransientClick = False
        self._sawFalseClickRead = True
        return False

    def reset(self):
        """
        Clear previously stored times on / off and check current click state.

        In Builder, this is called at the start of each routine.
        """
        # Flush queued backend events before snapshotting click counts so rapid
        # clicks from earlier routines do not trigger or set wasClicked.
        pressedIn = bool(self.listener.isPressedIn(self))
        self._lastClickCounts = list(event._mouseClickCounts)
        self._pendingTransientClick = False
        self._lastClickWasTransient = False
        self._midFrameTransientClick = False
        self._sawFalseClickRead = False
        # Update wasClicked (so continued holds at routine start are considered)
        self.wasClicked = pressedIn
        # Clear on/off times
        self.timesOn = []
        self.timesOff = []


class CheckBoxStim(ShapeStim):
    def __init__(self, win, name="", startVal=False,
                 shape="circle",
                 pos=(0, 0), size=(0.1, 0.1), padding=(0.02, 0.02), anchor='center', units=None,
                 color='white', fillColor=None,
                 borderColor="white", borderWidth=4,
                 colorSpace='rgb', opacity=None,
                 autoLog=None):
        ShapeStim.__init__(self, win, name=name,
                                  vertices=shape,
                                  pos=pos, size=size, anchor=anchor, units=units,
                                  fillColor=fillColor,
                                  lineColor=borderColor, lineWidth=borderWidth,
                                  colorSpace=colorSpace, opacity=opacity,
                                  autoLog=autoLog)

        # Make marker
        self.marker = ShapeStim(win, name=name + "Marker",
                                       vertices=shape, anchor="center", units=units,
                                       fillColor=color, lineColor=None,
                                       colorSpace=colorSpace, autoLog=False)
        # Set size and padding to layout marker
        self.padding = padding
        self.size = size
        # Set value
        self.checked = startVal

    @attributeSetter
    def checked(self, value):
        # Store as bool
        value = bool(value)
        self.__dict__['checked'] = value
        # Show/hide marker according to check value
        if value:
            self.marker.opacity = self._borderColor.alpha
        else:
            self.marker.opacity = 0

    def setChecked(self, value):
        self.checked = value

    @attributeSetter
    def value(self, value):
        self.checked = value

    def setValue(self, value):
        self.checked = value

    def toggle(self):
        self.checked = not self.checked

    @attributeSetter
    def padding(self, value):
        self.__dict__['padding'] = value
        # None = default = 1/5 of size
        if value is None:
            value = self._size / 5
        # Create unit agnostic object
        self._padding = layout.Size(value, self.units, self.win) * 2

    @property
    def pos(self):
        return ShapeStim.pos.fget(self)

    @pos.setter
    def pos(self, value):
        # Do base setting
        ShapeStim.pos.fset(self, value)
        if hasattr(self, "marker"):
            # Adjust marker pos so it is centered within self
            corners = getattr(self._vertices, self.units)
            midpoint = np.mean(corners, axis=0)
            # Set marker pos
            self.marker.pos = midpoint

    @property
    def size(self):
        return ShapeStim.size.fget(self)

    @size.setter
    def size(self, value):
        # Do base setting
        ShapeStim.size.fset(self, value)
        if hasattr(self, "marker"):
            # Adjust according to padding
            self.marker.size = self._size - self._padding
            # Set pos to refresh marker pos
            self.pos = self.pos

    @property
    def units(self):
        return ShapeStim.units.fget(self)

    @units.setter
    def units(self, value):
        ShapeStim.units.fset(self, value)
        if hasattr(self, "marker"):
            self.marker.units = value

    @property
    def foreColor(self):
        # Return marker color
        return self.marker.fillColor

    @foreColor.setter
    def foreColor(self, value):
        # Set marker color
        self.marker.fillColor = value

    @property
    def color(self):
        return self.foreColor

    @color.setter
    def color(self, value):
        self.foreColor = value

    def draw(self, win=None, keepMatrix=False):
        # Draw self
        ShapeStim.draw(self, win=win, keepMatrix=keepMatrix)
        # Draw marker
        self.marker.draw(win=win, keepMatrix=keepMatrix)
