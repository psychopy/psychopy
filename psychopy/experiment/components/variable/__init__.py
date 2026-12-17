#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
Part of the PsychoPy library
Copyright (C) 2015 Jonathan Peirce
Distributed under the terms of the GNU General Public License (GPL).
"""

from pathlib import Path
from psychopy.experiment.components import BaseComponent, Param, _translate
import numpy as np


class VariableComponent(BaseComponent):
    """An class for creating variables in builder."""

    categories = ['Custom']
    targets = ['PsychoPy']
    iconFile = Path(__file__).parent / 'variable.png'
    iconSVG = Path(__file__).parent / 'VariableComponent.svg'
    tooltip = _translate("Store a value in a variable (for coding)")

    def __init__(self, exp, parentName,
                 name='var1', startExpValue = '',
                 startRoutineValue='',
                 startFrameValue=''):

        super().__init__(exp, parentName, name)

        categories = ['Custom']
        self.type = 'Variable'
        self.url = "https://www.psychopy.org/builder/components/variable.html"
        self.order += ['startExpValue', 'saveStartExp', 'startRoutineValue',  # Basic tab
                       'saveStartRoutine', 'startFrameValue', 'saveFrameValue', 'saveEndRoutine', 'saveEndExp',  # Data tab
                       ]

        # set parameters
        hnt = _translate("The start value. A variable can be set to any value.")
        self.params['startExpValue'] = Param(
            startExpValue, valType='code', inputType="single", allowedTypes=[], updates='constant', categ='Basic',
            hint=hnt,
            label=_translate("Experiment start value"))
        hnt = _translate("Set the value for the beginning of each Routine.")
        self.params['startRoutineValue'] = Param(
            startRoutineValue, valType='code', inputType="single", allowedTypes=[], updates='constant', categ='Basic',
            hint=hnt,
            label=_translate("Routine start value"))
        hnt = _translate("Set the value for the beginning of every screen refresh.")
        self.params['startFrameValue'] = Param(
            startFrameValue, valType='code', inputType="single", allowedTypes=[], categ='Basic',
            hint=hnt,
            label=_translate("Frame start value"))
        # Save options
        hnt = _translate("Save the experiment start value in data file.")
        self.params['saveStartExp'] = Param(
            False, valType='bool', inputType="bool", categ='Data',
            updates='constant',
            hint=hnt,
            label=_translate("Save exp start value"))
        hnt = _translate("Save the experiment end value in data file.")
        self.params['saveEndExp'] = Param(
            False, valType='bool', inputType="bool", categ='Data',
            updates='constant',
            hint=hnt,
            label=_translate("Save exp end value"))
        hnt = _translate("Save the Routine start value in data file.")
        self.params['saveStartRoutine'] = Param(
            False, valType='bool', inputType="bool", categ='Data',
            updates='constant',
            hint=hnt,
            label=_translate("Save Routine start value"))
        hnt = _translate("Save the Routine end value in data file.")
        self.params['saveEndRoutine'] = Param(
            True, valType='bool', inputType="bool", categ='Data',
            updates='constant',
            hint=hnt,
            label=_translate("Save Routine end value"))
        hnt = _translate("Save choice of frame value in data file.")
        self.params['saveFrameValue'] = Param(
            'never', valType='str', inputType="choice", categ='Data',
            allowedVals=['first', 'last', 'all', 'never'],
            updates='constant', direct=False,
            hint=hnt,
            label=_translate("Save frame value"))

    def writeInitCode(self, buff):
        """Write variable initialisation code."""
        code = ("# Set experiment start values for variable component %(name)s\n")
        if self.params['startExpValue'] == '':
            code += ("%(name)s = ''\n")
        else:
            code += ("%(name)s = %(startExpValue)s\n")
        # Create variable container
        code += ("%(name)sContainer = []\n")
        buff.writeIndented(code % self.params)
    #
    def writeRoutineStartCode(self, buff):
        """Write the code that will be called at the start of the Routine."""
        if not self.params['startRoutineValue'] == '':
            code = ("%(name)s = %(startRoutineValue)s  # Set Routine start values for %(name)s\n")
            if self.params['saveStartRoutine'] == True:
                code += ("thisExp.addData('%(name)s.routineStartVal', %(name)s)  # Save exp start value\n")
            buff.writeIndentedLines(code % self.params)

    def writeFrameCode(self, buff):
        """Write the code that will be called at the start of the frame."""
        if not self.params['startFrameValue'] == '':
            params = self.params.copy()
            # Map timing modes to the corresponding runtime variable names
            timeTypeDict = {
                'time (s)': 't',
                'frame N': 'frameN',
                'condition': params['startVal'].val,
                'duration (s)': 't',
                'duration (frames)': 'frameN',
            }
            # Useful values for string creation
            startType = timeTypeDict[params['startType'].val]
            endType = timeTypeDict[params['stopType'].val]
            code = ''
            # Create default string
            frameCode = ("%(name)s = %(startFrameValue)s  # Set frame start values for %(name)s\n" % params)
            if str(params['saveFrameValue'].val).lower() != 'never':
                frameCode += ("%(name)sContainer.append(%(name)s)  # Save frame values\n" % params)

            startVal = params['startVal'].val
            stopVal = params['stopVal'].val
            startBlank = startVal is None or (isinstance(startVal, str) and not startVal.strip())
            stopBlank = stopVal is None or (isinstance(stopVal, str) and not stopVal.strip())

            # Check for start or end values, and commence conditional timing string creation
            if not startBlank or not stopBlank:
                if startBlank:
                    params['startVal'] = params['startVal'].copy()
                    if params['startType'].val == 'time (s)':
                        params['startVal'].val = '0.0'
                    elif params['startType'].val == 'frame N':
                        params['startVal'].val = '0'
                    elif params['startType'].val == 'condition':
                        params['startVal'].val = 'True'

                # Begin string construction for start values
                if params['startType'].val == 'condition':
                    code = ('if bool(%(startVal)s)' % params)
                elif startType in ('t', 'frameN'):
                    code = (('if ' + startType + ' >= %(startVal)s') % params)

                # Begin string construction for end values
                if stopBlank:
                    code += ':\n'
                elif params['stopType'].val == 'condition':
                    code += (' and not bool(%(stopVal)s):\n' % params)
                # Duration types must be calculated
                elif 'duration' in params['stopType'].val:
                    if ('frame' in params['startType'].val and 'frame' in params['stopType'].val
                            or '(s)' in params['startType'].val and '(s)' in params['stopType'].val):
                        try:
                            endTime = str(float(params['startVal'].val) + float(params['stopVal'].val))
                        except (ValueError, TypeError):
                            endTime = f"({params['startVal']} + {params['stopVal']})"
                    else:  # do not add mismatching value types
                        endTime = str(params['stopVal'])
                    code += f' and {endType} <= {endTime}:\n'
                elif endType in ('t', 'frameN'):
                    code += (' and ' + endType + ' <= %(stopVal)s:\n' % params)
                code += ''.join(['    ' + lines + '\n' for lines in frameCode.splitlines()])
            else:
                code = frameCode
            buff.writeIndentedLines(code)

    def writeRoutineEndCode(self, buff):
        """Write the code that will be called at the end of the Routine."""
        code = ''
        if self.params['saveStartExp'] == True and not self.params['startExpValue'] == '':
            code = ("thisExp.addData('%(name)s.expStartVal', %(startExpValue)s)  # Save exp start value\n")
        if self.params['saveEndRoutine'] == True and not self.params['startRoutineValue'] == '':
            code += ("thisExp.addData('%(name)s.routineEndVal', %(name)s)  # Save end Routine value\n")
        if not self.params['startFrameValue'] == '':
            if self.params['saveFrameValue'] == 'last':
                code += ("thisExp.addData('%(name)s.frameEndVal', %(name)sContainer[-1])  # Save end frame value\n")
            elif self.params['saveFrameValue'] == 'first':
                code += ("thisExp.addData('%(name)s.frameStartVal', %(name)sContainer[0])  # Save start frame value\n")
            elif self.params['saveFrameValue'] == 'all':
                code += ("thisExp.addData('%(name)s.allFrameVal', %(name)sContainer)  # Save all frame value\n")
        buff.writeIndentedLines(code % self.params)

    def writeExperimentEndCode(self, buff):
        """Write the code that will be called at the end of the experiment."""
        code=''
        writeData = []
        # For saveEndExp, check whether any values were initiated.
        for vals in ['startExpValue', 'startRoutineValue', 'startFrameValue']:
            if not self.params[vals] == '':
                writeData.append(True)
        # Write values to file if requested, and if any variables defined
        if self.params['saveEndExp'] == True and np.any(writeData):
            code = ("thisExp.addData('%(name)s.endExpVal', %(name)s)  # Save end experiment value\n")
        buff.writeIndentedLines(code % self.params)
