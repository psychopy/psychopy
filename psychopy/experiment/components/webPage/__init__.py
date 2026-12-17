#!/usr/bin/env python
# -*- coding: utf-8 -*-

# Part of the PsychoPy library
# Copyright (C) 2002-2018 Jonathan Peirce (C) 2019-2025 Open Science Tools Ltd.
# Distributed under the terms of the GNU General Public License (GPL).

from pathlib import Path

from psychopy.experiment.components import BaseVisualComponent, Param, getInitVals, _translate


# the default HTML should contain the basics to show the user how to talk to PsychoPy
defaultHTML = """<script>
    function doSubmit(event) {
        // get data
        let data = Object.fromEntries(
            new FormData(event.target)
        );
        // send data
        psychopy.send({
            data: data
        })
        // mark finished
        psychopy.send({
            status: "FINISHED"
        })
    }
</script>

<form onsubmit="doSubmit(event)">
    <input type=submit />
</form>"""


class WebPageComponent(BaseVisualComponent):
    """
    Show a web page, which participants can use with the mouse and keyboard. Pages can send data
    to the experiment with `psychopy.send(data)` in JavaScript, which is saved at the end of the
    Routine.
    """
    categories = ['Stimuli', 'Responses']
    targets = ['PsychoPy']
    version = "2027.1.0"
    iconFile = Path(__file__).parent / 'webpage.png'
    iconSVG = Path(__file__).parent / 'WebPageComponent.svg'
    tooltip = _translate("Show an interactive web page")
    beta = True

    def __init__(
        self,
        exp,
        parentName,
        name='webpage',
        startType='time (s)',
        startVal=0,
        stopType='duration (s)',
        stopVal='',
        startEstim='',
        durationEstim='',
        sourceType="url",
        url="https://www.psychopy.org",
        file="",
        html=defaultHTML,
        interactive=True,
        forceEndRoutine=True,
        saveData="last",
        newWindowPolicy='same',
        transparent=False,
        muted=False,
        permissions=[],
        opacity=1,
        customResolution=False,
        resolution=(1024, 768),
        zoom="None",
        pos=(0, 0),
        size=(0.5, 0.5),
        anchor='center',
        units='from exp settings',
        ori=0,
        disabled=False,
    ):
        super(WebPageComponent, self).__init__(
            exp,
            parentName,
            name=name,
            units=units,
            opacity=opacity,
            pos=pos,
            size=size,
            ori=ori,
            startType=startType,
            startVal=startVal,
            stopType=stopType,
            stopVal=stopVal,
            startEstim=startEstim,
            durationEstim=durationEstim,
            disabled=disabled,
        )
        self.type = 'WebPage'
        self.url = "https://www.psychopy.org/builder/components/webPage.html"

        # these are normally added but we don't want them for a web page
        del self.params['color']
        del self.params['colorSpace']
        del self.params['fillColor']
        del self.params['borderColor']
        del self.params['contrast']

        # --- Basic ---
        self.order += [
            "sourceType",
            "url",
            "file",
            "html",
            "forceEndRoutine",
        ]
        self.params['sourceType'] = Param(
            sourceType,
            valType='str',
            inputType="choice",
            categ='Basic',
            allowedVals=[
                "url",
                "file",
                "html",
            ],
            allowedLabels=[
                _translate("URL"),
                _translate("File"),
                _translate("HTML"),
            ],
            updates='constant',
            hint=_translate("Where should the page come from?"),
            label=_translate("Source type"),
        )
        self.params['url'] = Param(
            url,
            valType='str',
            inputType="single",
            categ='Basic',
            updates='constant',
            allowedUpdates=['constant', 'set every repeat'],
            hint=_translate("Address of the web page to show."),
            label=_translate("URL"),
        )
        self.params['file'] = Param(
            file,
            valType='file',
            inputType="file",
            categ='Basic',
            updates='constant',
            allowedUpdates=['constant', 'set every repeat'],
            hint=_translate("HTML file of the page to show."),
            label=_translate("File"),
        )
        self.params['html'] = Param(
            html,
            valType='extendedStr',
            allowedVals="html",
            inputType="code",
            categ='Basic',
            updates='constant',
            allowedUpdates=['constant', 'set every repeat'],
            hint=_translate("HTML of the page to show."),
            label=_translate("HTML"),
        )
        # only show the param for the chosen source type
        for thisSourceType in ("url", "file", "html"):
            self.depends.append(
                {
                    "dependsOn": "sourceType",
                    "condition": f"=='{thisSourceType}'",
                    "param": thisSourceType,
                    "true": "show",
                    "false": "hide",
                }
            )
        self.params['forceEndRoutine'] = Param(
            forceEndRoutine,
            valType='bool',
            inputType="bool",
            categ='Basic',
            updates='constant',
            hint=_translate(
                "Should the page finishing force the end of the Routine (e.g end the trial)?"
            ),
            label=_translate("Force end of Routine"),
        )

        # --- Page ---
        self.order += [
            "interactive",
            "newWindowPolicy",
            "muted",
            "permissions",
        ]
        self.params['interactive'] = Param(
            interactive,
            valType='bool',
            inputType="bool",
            categ='Page',
            updates='constant',
            hint=_translate(
                "Should mouse and keyboard input be passed to the page? Untick to only show it."
            ),
            label=_translate("Interactive"),
        )
        self.params['newWindowPolicy'] = Param(
            newWindowPolicy,
            valType='str',
            inputType="choice",
            categ='Page',
            allowedVals=[
                'same',
                'block',
            ],
            allowedLabels=[
                _translate("Open in same page"),
                _translate("Block"),
            ],
            updates='constant',
            hint=_translate("What to do with links which would open a new window."),
            label=_translate("New windows"),
        )
        self.params['permissions'] = Param(
            permissions,
            valType='list',
            inputType="multiChoice",
            categ='Page',
            allowedVals=[
                "microphone",
                "camera",
            ],
            allowedLabels=[
                _translate("Microphone"),
                _translate("Camera"),
            ],
            updates='constant',
            hint=_translate("Which devices should the page be allowed to use?"),
            label=_translate("Permissions"),
        )
        self.params['muted'] = Param(
            muted,
            valType='bool',
            inputType="bool",
            categ='Page',
            updates='constant',
            hint=_translate("Should the page's audio be muted?"),
            label=_translate("Muted"),
        )

        # --- Appearance ---
        self.order += [
            "zoom",
            "customResolution",
            "transparent",
            "resolution",
        ]
        self.params['transparent'] = Param(
            transparent,
            valType='bool',
            inputType="bool",
            categ='Appearance',
            updates='constant',
            hint=_translate(
                "Should parts of the page without a background be transparent, rather than white?"
            ),
            label=_translate("Transparent"),
        )
        self.params['customResolution'] = Param(
            customResolution,
            valType='bool',
            inputType="bool",
            categ='Appearance',
            updates='constant',
            hint=_translate(
                "Should the page be rendered at a set resolution? Untick to use the size it is "
                "drawn at on screen, so it is as sharp as possible."
            ),
            label=_translate("Custom resolution"),
        )
        self.params['resolution'] = Param(
            resolution,
            valType='list',
            inputType="single",
            categ='Appearance',
            updates='constant',
            allowedTypes=[],
            hint=_translate("Size (w, h) of the page in pixels."),
            label=_translate("Resolution [w,h]"),
        )
        self.depends.append(
            {
                "dependsOn": "customResolution",
                "condition": "==True",
                "param": "resolution",
                "true": "show",
                "false": "hide",
            }
        )
        self.params['zoom'] = Param(
            zoom,
            valType='code',
            inputType="single",
            categ='Appearance',
            updates='constant',
            hint=_translate(
                "How much the page is zoomed. None matches the screen's pixel scaling."
            ),
            label=_translate("Zoom"),
        )

        # --- Layout ---
        self.order += [
            "anchor",
        ]
        self.params['anchor'] = Param(
            anchor,
            valType='str',
            inputType="choice",
            categ='Layout',
            allowedVals=[
                'center',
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
            label=_translate("Anchor"),
        )

        # --- Data ---
        self.order += [
            "saveData",
        ]
        self.params['saveData'] = Param(
            saveData,
            valType='str',
            inputType="choice",
            categ='Data',
            allowedVals=[
                "none",
                "all",
                "first",
                "last",
            ],
            allowedLabels=[
                _translate("None"),
                _translate("All"),
                _translate("First"),
                _translate("Last"),
            ],
            updates='constant',
            hint=_translate(
                "Which of the data the page sent with `psychopy.send(data)` should be saved at "
                "the end of the Routine?"
            ),
            label=_translate("Save messages"),
        )

    def writeInitCode(self, buff):
        # get inits
        inits = getInitVals(self.params, target="PsychoPy")
        inits['depth'] = -self.getPosInRoutine()
        # without a custom resolution, use the size drawn at on screen
        if not self.params['customResolution']:
            inits['resolution'] = "'auto'"
        # source is the value of whichever param matches the source type
        inits['source'] = inits[self.params['sourceType'].val]
        # create object
        code = (
            "%(name)s = visual.WebPageStim(\n"
            "    win,\n"
            "    name='%(name)s',\n"
            "    sourceType=%(sourceType)s,\n"
            "    source=%(source)s,\n"
            "    interactive=%(interactive)s,\n"
            "    javascript=True,\n"
            "    newWindowPolicy=%(newWindowPolicy)s,\n"
            "    muted=%(muted)s,\n"
            "    permissions=%(permissions)s,\n"
            "    transparent=%(transparent)s,\n"
            "    resolution=%(resolution)s,\n"
            "    zoom=%(zoom)s,\n"
            "    pos=%(pos)s,\n"
            "    size=%(size)s,\n"
            "    anchor=%(anchor)s,\n"
            "    units=%(units)s,\n"
            "    ori=%(ori)s,\n"
            "    opacity=%(opacity)s,\n"
            "    depth=%(depth)s,\n"
            ")\n"
        )
        buff.writeIndentedLines(code % inits)
        # handle data storage
        if self.params['saveData'] == "all":
            code = (
                "%(name)s.data = []\n"
            )
            buff.writeIndentedLines(code % inits)
        elif self.params['saveData'] in ["first", "last"]:
            code = (
                "%(name)s.data = None\n"
            )
            buff.writeIndentedLines(code % inits)

    def writeRoutineStartCode(self, buff):
        super().writeRoutineStartCode(buff)
        # reset stored page messages at the start of each routine repeat
        if self.params['saveData'] == "all":
            code = (
                "%(name)s.data = []\n"
            )
            buff.writeIndentedLines(code % self.params)
        elif self.params['saveData'] in ["first", "last"]:
            code = (
                "%(name)s.data = None\n"
            )
            buff.writeIndentedLines(code % self.params)

    def writeFrameCode(self, buff):
        code = (
            "\n"
            "# *%(name)s* updates\n"
        )
        buff.writeIndentedLines(code % self.params)

        # if starting this frame...
        indented = self.writeStartTestCode(buff)
        if indented:
            code = (
                "%(name)s.setAutoDraw(True)"
            )
            buff.writeIndentedLines(code % self.params)
            # to get out of the if statement
            buff.setIndentLevel(-indented, relative=True)

        # if active this frame...
        indented = self.writeActiveTestCode(buff)
        if indented:
            # iterate through messages and update status accordingly
            code = (
                f"# check whether we've received a message to update %(name)s's status\n"
                f"for msg in %(name)s.getMessages(clear=True):\n"
                f"    # skip unrelated messages\n"
                f"    if not isinstance(msg, dict):\n"
                f"        continue\n"
                f"    # update status if requested\n"
                f"    if 'status' in msg:\n"
                f"        if msg['status'] in globals():\n"
                f"            # accept a name as the equivalent status, e.g. FINISHED as -1\n"
                f"            %(name)s.status = globals()[msg['status']]\n"
                f"        else:\n"
                f"            %(name)s.status = msg['status']\n"
                f"    # {'discard' if self.params['saveData'] == 'none' else 'update'} data\n"
                f"    if 'data' in msg:\n"
            )
            buff.writeIndentedLines(code % self.params)
            # store data
            buff.setIndentLevel(2, relative=True)
            if self.params['saveData'] == "all":
                code = (
                        "%(name)s.data.append(msg['data'])\n"
                )
            elif self.params['saveData'] == "first":
                code = (
                        "if %(name)s.data is None:\n"
                        "    %(name)s.data = msg['data']\n"
                )
            elif self.params['saveData'] == "last":
                code = (
                        "%(name)s.data = msg['data']\n"
                )
            else:
                code = (
                        "pass\n"
                )
            buff.writeIndentedLines(code % self.params)
            buff.setIndentLevel(-2, relative=True)
            # to get out of the if statement
            buff.setIndentLevel(-indented, relative=True)

        # if stopping this frame...
        indented = self.writeStopTestCode(buff)
        if indented:
            code = (
                "%(name)s.setAutoDraw(False)"
            )
            buff.writeIndentedLines(code % self.params)
            # to get out of the if statement
            buff.setIndentLevel(-indented, relative=True)
        # force end Routine on completion, if requested
        if self.params['forceEndRoutine']:
            code = (
                "if %(name)s.status == FINISHED:\n"
                "    %(name)s.setAutoDraw(False)\n"
                "    continueRoutine = False\n"
            )
            buff.writeIndentedLines(code % self.params)

    def writeRoutineEndCode(self, buff):
        # save any messages the page sent
        if self.params['saveData'] != "none":
            code = (
                "# save data from %(name)s\n"
                "thisExp.addData('%(name)s.data', %(name)s.data)\n"
            )
            buff.writeIndentedLines(code % self.params)
        # do base class routine end code (e.g. save start/stop)
        BaseVisualComponent.writeRoutineEndCode(self, buff)

    def writeParamUpdates(
        self, 
        buff, 
        updateType, 
        paramNames=None,
        target="PsychoPy"
    ):
        # get param names
        if paramNames is None:
            paramNames = list(self.params.keys())
        # exclude params not indicated by source type selection
        sourceType = self.params['sourceType'].val
        paramNames = [
            name for name in paramNames
            if name not in ("url", "file", "html") or name == sourceType
        ]
        # do usual param updates
        super().writeParamUpdates(
            buff, updateType, paramNames=paramNames, target=target
        )
