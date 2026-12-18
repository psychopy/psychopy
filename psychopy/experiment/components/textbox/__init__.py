#!/usr/bin/env python
# -*- coding: utf-8 -*-

# Part of the PsychoPy library
# Copyright (C) 2002-2018 Jonathan Peirce (C) 2019-2025 Open Science Tools Ltd.
# Distributed under the terms of the GNU General Public License (GPL).

from pathlib import Path
from psychopy.alerts import alerttools, alert
from psychopy.experiment.components import BaseVisualComponent, Param, getInitVals, _translate
from ..keyboard import KeyboardComponent


class TextboxComponent(BaseVisualComponent):
    """An event class for presenting text-based stimuli
    """
    categories = ['Stimuli', 'Responses']
    targets = ['PsychoPy', 'PsychoJS']
    version = "2020.2.0"
    iconFile = Path(__file__).parent / 'textbox.png'
    iconSVG = Path(__file__).parent / 'TextboxComponent.svg'
    tooltip = _translate("Show text inside a bounding box and collect typed responses")
    beta = False

    def __init__(self, exp, parentName, name='textbox',
                 # effectively just a display-value
                 text=_translate('Text can be **bold**, *italic*, ***bold italic*** or [color=red]colorful[/color]. To use a regular asterisk, remember to \\*escape\\* it.\n\nLine breaks are allowed!'),
                 placeholder=_translate("Type here..."),
                 font='Arial', units='from exp settings', bold=False, italic=False,
                 hyphenate=True,
                 color='white', colorSpace='rgb', opacity="",
                 pos=(0, 0), size=(0.5, 0.5), letterHeight=0.05, ori=0,
                 speechPoint="", draggable=False,
                 anchor='center', alignment='center',
                 lineSpacing=1.0, padding=0,  # gap between box and text
                 startType='time (s)', startVal=0.0,
                 stopType='duration (s)', stopVal=1.0,
                 startEstim='', durationEstim='',
                 overflow="visible", languageStyle='LTR', formattingSyntax="md", fillColor="None",
                 borderColor="None", borderWidth=2,
                 flipHoriz=False,
                 flipVert=False,
                 editable=False, autoLog=True):
        super(TextboxComponent, self).__init__(exp, parentName, name,
                                            units=units,
                                            color=color, fillColor=fillColor, borderColor=borderColor,
                                            colorSpace=colorSpace,
                                            pos=pos,
                                            ori=ori,
                                            size=size,
                                            startType=startType,
                                            startVal=startVal,
                                            stopType=stopType,
                                            stopVal=stopVal,
                                            startEstim=startEstim,
                                            durationEstim=durationEstim)
        self.type = 'Textbox'
        self.url = "https://www.psychopy.org/builder/components/textbox.html"
        self.order += [  # controls order of params within tabs
            "editable", "text", "usePlaceholder", "placeholder",  # Basic tab
            "borderWidth", "opacity",  # Appearance tab
            "font", "letterHeight", "lineSpacing", "bold", "italic",  # Formatting tab
            ]
        self.order.insert(self.order.index("units"), "padding") # Add "padding" just before spatial units
        # params
        _allow3 = ['constant', 'set every repeat', 'set every frame']  # list
        self.params['color'].label = _translate("Text color")

        self.params['text'] = Param(
            text, valType='str', inputType="multi", allowedTypes=[], categ='Basic',
            updates='constant', allowedUpdates=_allow3[:],  # copy the list
            hint=_translate("The text to be displayed"),
            canBePath=False,
            label=_translate("Text"))
        self.depends.append(
            {
                "dependsOn": "editable",  # if...
                "condition": "==True",  # meets...
                "param": "placeholder",  # then...
                "true": "show",  # should...
                "false": "hide",  # otherwise...
            }
        )
        self.params['placeholder'] = Param(
            placeholder, valType='str', inputType="single", categ='Basic',
            updates='constant', allowedUpdates=_allow3[:],
            hint=_translate("Placeholder text to show when there is no text contents."),
            label=_translate("Placeholder text"))
        self.params['font'] = Param(
            font, valType='str', inputType="font", allowedTypes=[], categ='Formatting',
            updates='constant', allowedUpdates=_allow3[:],  # copy the list
            hint=_translate("The font name (e.g. Comic Sans)"),
            label=_translate("Font"))
        self.params['letterHeight'] = Param(
            letterHeight, valType='num', inputType="single", allowedTypes=[], categ='Formatting',
            updates='constant', allowedUpdates=_allow3[:],  # copy the list
            hint=_translate("Size of the font: its em size, as font sizes are"
                            " given in typography. Letters are smaller than"
                            " this: in most fonts capitals are about 0.7 of it"
                            " tall"),
            label=_translate("Letter height"))
        self.params['flipHoriz'] = Param(
            flipHoriz, valType='bool', inputType="bool", allowedTypes=[], categ='Layout',
            updates='constant',
            hint=_translate("horiz = left-right reversed; vert = up-down"
                            " reversed; $var = variable"),
            label=_translate("Flip horizontal"))
        self.params['flipVert'] = Param(
            flipVert, valType='bool', inputType="bool", allowedTypes=[], categ='Layout',
            updates='constant',
            hint=_translate("horiz = left-right reversed; vert = up-down"
                            " reversed; $var = variable"),
            label=_translate("Flip vertical"))
        self.params['draggable'] = Param(
            draggable, valType="code", inputType="bool", categ="Layout",
            updates="constant",
            label=_translate("Draggable?"),
            hint=_translate(
                "Should this stimulus be moveble by clicking and dragging?"
            )
        )
        self.params['languageStyle'] = Param(
            languageStyle, valType='str', inputType="choice", categ='Formatting',
            allowedVals=['LTR', 'RTL', 'Arabic'],
            hint=_translate("Handle right-to-left (RTL) languages and Arabic reshaping"),
            label=_translate("Language style"))
        self.params['formattingSyntax'] = Param(
            formattingSyntax, valType='str', inputType="choice", categ='Formatting',
            allowedVals=['md', 'html', 'raw'],
            allowedLabels=['Markdown', 'HTML (online only)', 'No formatting'],
            hint=_translate("Syntax to use for inline text formatting"),
            label=_translate("Formatting style")
        )
        self.params['italic'] = Param(
            italic, valType='bool', inputType="bool", allowedTypes=[], categ='Formatting',
            updates='constant',
            hint=_translate("Should text be italic?"),
            label=_translate("Italic"))
        self.params['bold'] = Param(
            bold, valType='bool', inputType="bool", allowedTypes=[], categ='Formatting',
            updates='constant',
            hint=_translate("Should text be bold?"),
            label=_translate("Bold"))
        self.params['hyphenate'] = Param(
            hyphenate, valType='bool', inputType="bool", categ='Formatting',
            updates='constant',
            hint=_translate("Add a hyphen when text wraps in the middle of a word"),
            label=_translate("Hyphenate")
        )
        self.params['lineSpacing'] = Param(
            lineSpacing, valType='num', inputType="single", allowedTypes=[], categ='Formatting',
            updates='constant',
            hint=_translate("Defines the space between lines"),
            label=_translate("Line spacing"))
        self.params['padding'] = Param(
            padding, valType='num', inputType="single", allowedTypes=[], categ='Layout',
            updates='constant', allowedUpdates=_allow3[:],
            hint=_translate("Defines the space between text and the textbox border"),
            label=_translate("Padding"))
        self.params['anchor'] = Param(
            anchor, valType='str', inputType="choice", categ='Layout',
            allowedVals=['center',
                         'top-center',
                         'bottom-center',
                         'center-left',
                         'center-right',
                         'top-left',
                         'top-right',
                         'bottom-left',
                         'bottom-right',
                         ],
            updates='constant',
            hint=_translate("Which point on the stimulus should be anchored to its exact position?"),
            label=_translate("Anchor"))
        self.params['alignment'] = Param(
            alignment, valType='str', inputType="choice", categ='Formatting',
            allowedVals=['center',
                         'top-center',
                         'bottom-center',
                         'center-left',
                         'center-right',
                         'top-left',
                         'top-right',
                         'bottom-left',
                         'bottom-right',
                         ],
            updates='constant',
            hint=_translate("How should text be laid out within the box?"),
            label=_translate("Alignment"))
        self.params['overflow'] = Param(
            overflow, valType='str', inputType="choice", categ='Layout',
            allowedVals=['visible',
                         'scroll',
                         'hidden',
                         ],
            updates='constant',
            hint=_translate("If the text is bigger than the textbox, how should it behave?"),
            label=_translate("Overflow"))
        self.params['speechPoint'] = Param(
            speechPoint, valType='list', inputType="single", categ='Appearance',
            updates='constant', allowedUpdates=_allow3[:], direct=False,
            hint=_translate("If specified, adds a speech bubble tail going to that point on screen."),
            label=_translate("Speech point [x,y]")
        )
        self.params['borderWidth'] = Param(
            borderWidth, valType='num', inputType="single", allowedTypes=[], categ='Appearance',
            updates='constant', allowedUpdates=_allow3[:],
            hint=_translate("Textbox border width"),
            label=_translate("Border width"))
        self.params['editable'] = Param(
            editable, valType='bool', inputType="bool", allowedTypes=[], categ='Basic',
            updates='constant',
            hint=_translate("Should textbox be editable?"),
            label=_translate("Editable?"))
        self.params['autoLog'] = Param(
            autoLog, valType='bool', inputType="bool", allowedTypes=[], categ='Data',
            updates='constant',
            hint=_translate(
                    'Automatically record all changes to this in the log file'),
            label=_translate("Auto log"))

    def writeInitCode(self, buff):
        from psychopy.tools.fontmanager import FontManager, FontFinder
        # look for installed fonts
        fontManager = FontManager()
        fontFound = fontManager.getFontsMatching(
            self.params['font'].val,
            bold=bool(self.params['bold']),
            italic=bool(self.params['italic']),
            fallback=False
        )
        # look for fonts in experiment folder too
        try:
            for font in FontFinder.getFolderFonts(
                folder=Path(self.exp.filename).parent / "fonts"
            ).get(self.params['font'].val, []):
                if fontManager.booleansFromStyleName(font.style) == (
                    700 if self.params['bold'] else 400,
                    bool(self.params['italic'])
                ):
                    fontFound = font
        except:
            pass
        # alert for font not found
        if not fontFound:
            alert(4325, self, {
                'font': self.params['font'].val,
                'weight': "bold" if self.params['bold'] else "regular",
                'style': " italic" if self.params['italic'] else "",
                'name': self.name
            })
        # do we need units code?
        if self.params['units'].val == 'from exp settings':
            unitsStr = ""
        else:
            unitsStr = "units=%(units)s," % self.params
        # do writing of init
        # replaces variable params with sensible defaults
        inits = getInitVals(self.params, 'PsychoPy')
        inits['depth'] = -self.getPosInRoutine()
        code = (
            "%(name)s = visual.TextBox2(\n"
            "     win, text=%(text)s, placeholder=%(placeholder)s, font=%(font)s,\n"
            "     ori=%(ori)s, pos=%(pos)s, draggable=%(draggable)s, " + unitsStr +
            "     letterHeight=%(letterHeight)s,\n"
            "     size=%(size)s, borderWidth=%(borderWidth)s,\n"
            "     color=%(color)s, colorSpace=%(colorSpace)s,\n"
            "     opacity=%(opacity)s,\n"
            "     bold=%(bold)s, italic=%(italic)s,\n"
            "     hyphenate=%(hyphenate)s,\n"
            "     lineSpacing=%(lineSpacing)s, speechPoint=%(speechPoint)s,\n"
            "     padding=%(padding)s, alignment=%(alignment)s,\n"
            "     anchor=%(anchor)s, overflow=%(overflow)s,\n"
            "     fillColor=%(fillColor)s, borderColor=%(borderColor)s,\n"
            "     flipHoriz=%(flipHoriz)s, flipVert=%(flipVert)s, \n"
            "     languageStyle=%(languageStyle)s,\n"
            "     formattingSyntax=%(formattingSyntax)s,\n"
            "     editable=%(editable)s,\n"
            "     name='%(name)s',\n"
            "     depth=%(depth)s, autoLog=%(autoLog)s,\n"
            ")\n"
        )
        buff.writeIndentedLines(code % inits)

    def writeInitCodeJS(self, buff):
        # do we need units code?
        if self.params['units'].val == 'from exp settings':
            unitsStr = "  units: undefined, \n"
        else:
            unitsStr = "  units: %(units)s, \n" % self.params
        # do writing of init
        # replaces variable params with sensible defaults
        inits = getInitVals(self.params, 'PsychoJS')

        # check for NoneTypes
        for param in inits:
            if inits[param] in [None, 'None', '']:
                inits[param].val = 'undefined'
                if param == 'text':
                    inits[param].val = ""

        code = ("%(name)s = new visual.TextBox({\n"
                "  win: psychoJS.window,\n"
                "  name: '%(name)s',\n"
                "  text: %(text)s,\n"
                "  placeholder: %(placeholder)s,\n"
                "  font: %(font)s,\n" 
                "  pos: %(pos)s, \n"
                "  draggable: %(draggable)s,\n"
                "  letterHeight: %(letterHeight)s,\n"
                "  lineSpacing: %(lineSpacing)s,\n"
                "  size: %(size)s," + unitsStr +
                "  ori: %(ori)s,\n"
                "  color: %(color)s, colorSpace: %(colorSpace)s,\n"
                "  fillColor: %(fillColor)s, borderColor: %(borderColor)s,\n"
                "  languageStyle: %(languageStyle)s,\n"
                "  formattingSyntax: %(formattingSyntax)s,\n"
                "  bold: %(bold)s, italic: %(italic)s,\n"
                "  opacity: %(opacity)s,\n"
                "  padding: %(padding)s,\n"
                "  alignment: %(alignment)s,\n"
                "  overflow: %(overflow)s,\n"
                "  editable: %(editable)s,\n"
                "  multiline: true,\n"
                "  anchor: %(anchor)s,\n")
        buff.writeIndentedLines(code % inits)

        depth = -self.getPosInRoutine()
        code = ("  depth: %.1f \n"
                "});\n\n" % (depth))
        buff.writeIndentedLines(code)
        depth = -self.getPosInRoutine()

    def writeRoutineStartCode(self, buff):
        # Give alert if in the same routine as a Keyboard component
        if self.params['editable'].val:
            routine = self.exp.routines[self.parentName]
            for sibling in routine:
                if isinstance(sibling, KeyboardComponent):
                    alert(4405, obj=self, strFields={'textbox': self.params['name'], 'keyboard': sibling.params['name']})

        code = (
            "%(name)s.reset()"
        )
        buff.writeIndentedLines(code % self.params)
        BaseVisualComponent.writeRoutineStartCode(self, buff)

    def writeRoutineStartCodeJS(self, buff):
        if self.params['editable']:
            # replaces variable params with sensible defaults
            inits = getInitVals(self.params, 'PsychoJS')
            # check for NoneTypes
            for param in inits:
                if inits[param] in [None, 'None', '']:
                    inits[param].val = 'undefined'
                    if param == 'text':
                        inits[param].val = ""

            code = (
                "%(name)s.setText(%(text)s);\n"
                "%(name)s.refresh();\n"
            )
            buff.writeIndentedLines(code % inits)
        BaseVisualComponent.writeRoutineStartCodeJS(self, buff)

    def writeRoutineEndCode(self, buff):
        name = self.params['name']
        if len(self.exp.flow._loopList):
            currLoop = self.exp.flow._loopList[-1]  # last (outer-most) loop
        else:
            currLoop = self.exp._expHandler
        if self.params['editable']:
            buff.writeIndentedLines(f"{currLoop.params['name']}.addData('{name}.text',{name}.text)\n")
        # get parent to write code too (e.g. store onset/offset times)
        super().writeRoutineEndCode(buff)

    def writeRoutineEndCodeJS(self, buff):
        name = self.params['name']
        if len(self.exp.flow._loopList):
            currLoop = self.exp.flow._loopList[-1]  # last (outer-most) loop
        else:
            currLoop = self.exp._expHandler
        if self.params['editable']:
            buff.writeIndentedLines(f"psychoJS.experiment.addData('{name}.text',{name}.text)\n")
        # get parent to write code too (e.g. store onset/offset times)
        super().writeRoutineEndCodeJS(buff)
