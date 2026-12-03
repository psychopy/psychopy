#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
Part of the PsychoPy library
Copyright (C) 2002-2018 Jonathan Peirce (C) 2019-2025 Open Science Tools Ltd.
Distributed under the terms of the GNU General Public License (GPL).
"""

from pathlib import Path
from psychopy.alerts._alerts import alert
from psychopy.experiment.components import BaseDeviceComponent, Param, getInitVals, \
    _translate
from psychopy.experiment.devices import DeviceBackend
from psychopy.experiment.utils import canBeNumeric


class SoundComponent(BaseDeviceComponent):
    """An event class for presenting sound stimuli"""
    categories = ['Stimuli']
    targets = ['PsychoPy', 'PsychoJS']
    iconFile = Path(__file__).parent / 'sound.png'
    iconSVG = Path(__file__).parent / 'SoundComponent.svg'
    tooltip = _translate("Play audio from a file, data array or musical note")
    deviceClasses = ["psychopy.hardware.speaker.SpeakerDevice"]
    validatorClasses = ["AudioValidatorRoutine"]
    legacyParams = [
        # old device setup params, no longer needed as this is handled by DeviceManager
        "speakerIndex",
        "resample",
        "latencyClass",
    ]

    def __init__(
        self,
        exp, parentName,
        # basic
        name='sound_1',
        sound='A',
        startType='time (s)', startVal='0.0',
        stopType='duration (s)', stopVal='1.0',
        startEstim='', durationEstim='',
        syncScreenRefresh=True,
        # device
        deviceLabel="",
        speakerIndex=-1,
        resample=True,
        latencyClass=1,
        # playback
        volume=1,
        stopWithRoutine=True,
        forceEndRoutine=False,
        # testing
        validator="",
        disabled=False,
    ):
        super(SoundComponent, self).__init__(
            exp, parentName, name,
            startType=startType, startVal=startVal,
            stopType=stopType, stopVal=stopVal,
            startEstim=startEstim, durationEstim=durationEstim,
            deviceLabel=deviceLabel,
            disabled=disabled
        )
        self.type = 'Sound'
        self.url = "https://www.psychopy.org/builder/components/sound.html"
        self.exp.requirePsychopyLibs(['sound'])
        self.exp.requireImport(
            importName='psychopy.hardware.speaker'
        )

        # --- Basic params ---
        self.order += [
            "sound",  
            "syncScreenRefresh",
        ]

        hnt = _translate("When does the Component end? (blank to use the "
                         "duration of the media)")
        self.params['stopVal'].hint = hnt

        hnt = _translate("A sound can be a note name (e.g. A or Bf), a number"
                         " to specify Hz (e.g. 440) or a filename")
        self.params['sound'] = Param(
            sound, valType='str', inputType="soundFile", allowedTypes=[], updates='set every repeat', categ='Basic',
            allowedUpdates=['set every repeat'],
            hint=hnt,
            label=_translate("Sound"))
        _allowed = ['constant', 'set every repeat', 'set every frame']
        msg = _translate(
            "A reaction time to a sound stimulus should be based on when "
            "the screen flipped")
        self.params['syncScreenRefresh'] = Param(
            syncScreenRefresh, valType='bool', inputType="bool", categ='Basic',
            updates='constant',
            hint=msg,
            label=_translate("Sync start with screen"))

        # --- Playback params ---
        self.order += [
            "volume", 
            "hamming", 
            "stopWithRoutine", 
            "forceEndRoutine",
        ]
        self.params['volume'] = Param(
            volume, valType='num', inputType="single", allowedTypes=[], updates='constant', categ='Playback',
            allowedUpdates=_allowed[:],  # use a copy
            hint=_translate("The volume (in range 0 to 1)"),
            label=_translate("Volume")
        )
        self.params['hamming'] = Param(
            True, valType='bool', inputType="bool", updates='constant', categ='Playback',
            hint=_translate(
                  "For tones we can apply a hamming window to prevent 'clicks' that "
                  "are caused by a sudden onset. This delays onset by roughly 1ms."),
            label=_translate("Hamming window"))
        self.params['stopWithRoutine'] = Param(
            stopWithRoutine, valType='bool', inputType="bool", updates='constant', categ='Playback',
            hint=_translate(
                "Should playback cease when the Routine ends? Untick to continue playing "
                "after the Routine has finished."),
            label=_translate('Stop with Routine?'))
        self.params['forceEndRoutine'] = Param(
            forceEndRoutine, valType="bool", inputType="bool", updates="constant", categ="Playback",
            hint=_translate(
                "Should the end of the sound cause the end of the Routine (e.g. trial)?"
            ),
            label=_translate("Force end of Routine"))

        # --- Testing ---
        self.params['validator'] = Param(
            validator, valType="code", inputType="validator", categ="Testing",
            allowedVals=self.validatorClasses,
            label=_translate("Validate with..."),
            hint=_translate(
                "Name of validator Component/Routine to use to check the timing of this stimulus."
            )
        )

    @staticmethod
    def _getSecs(stopVal):
        """Value to give a Sound's `secs` for this Component's duration.

        A short numeric duration (2 s or less) is passed on, so that a tone is
        generated at that length and fades out rather than being cut off by
        `stop()`. Anything else (blank, a variable or a longer duration) gives
        -1: the sound plays until the Component stops it (the whole clip for
        files and arrays).
        """
        val = getattr(stopVal, 'val', stopVal)
        if val in ['', None, 'None'] or not canBeNumeric(val) or float(val) > 2:
            return -1
        return val

    def writeParamUpdate(
        self, 
        buff, 
        compName, 
        paramName, 
        val, 
        updateType,
        params=None, 
        target="PsychoPy"
    ):
        # updating sound param is something of a special case
        if paramName == "sound":
            # same secs as the init code, so a new sound gets the same duration
            secs = self._getSecs(self.params['stopVal'])
            # in Python, needs to have hamming specified
            if target == "PsychoPy":
                code = (
                    f"%(name)s.setSound(%(sound)s, secs={secs}, hamming=%(hamming)s"
                )
                if updateType == 'set every frame':
                    code += ", log=False"
                code += ")\n"
                buff.writeIndentedLines(code % self.params)
            # in JS, the resource needs to be fetched
            if target == "PsychoJS":
                code = (
                    "%(name)s.setSound(%(sound)s);\n"
                    f"%(name)s.secs = {secs};\n"
                )
                buff.writeIndentedLines(code % self.params)
        else:
            BaseDeviceComponent.writeParamUpdate(
                self, 
                buff, 
                compName, 
                paramName, 
                val, 
                updateType,
                params, 
                target
            )

    def writePreCode(self, buff):
        backend = self.exp.settings.params['Audio lib'].val
        # figure out backend
        if backend == "use prefs":
            # get from prefs if requested
            code = (
                "# set audio backend\n"
                "sound.Sound.backend = prefs.hardware['audioLib']\n"
                "hardware.speaker.SpeakerDevice.backend = prefs.hardware['audioLib']\n"
            )
        else:
            # otherwise use exp settings
            code = (
                f"# set audio backend\n"
                f"sound.Sound.backend = '{backend}'\n"
                f"hardware.speaker.SpeakerDevice.backend = '{backend}'\n"
            )
        # set backend (only once per exp)
        buff.writeOnceIndentedLines(code)

    def writeInitCode(self, buff):
        # replaces variable params with sensible defaults
        inits = getInitVals(self.params)
        inits['stopVal'].val = self._getSecs(inits['stopVal'])
        # are we forcing stereo?
        inits['forceStereo'] = self.exp.settings.params['Force stereo']
        # write init code
        code = (
            "%(name)s = sound.Sound(\n"
            "    %(sound)s, \n"
            "    secs=%(stopVal)s, \n"
            "    stereo=%(forceStereo)s, \n"
            "    hamming=%(hamming)s, \n"
            "    speaker=%(deviceLabel)s,"
            "    name='%(name)s'\n"
            ")\n"
        )
        buff.writeIndentedLines(code % inits)
        buff.writeIndented("%(name)s.setVolume(%(volume)s)\n" % inits)

    def writeRoutineStartCode(self, buff):
        # do param updates
        BaseDeviceComponent.writeRoutineStartCode(self, buff)
        # seek back to start
        code = (
            "%(name)s.seek(0)\n"
        )
        buff.writeIndentedLines(code % self.params)

    def writeInitCodeJS(self, buff):
        # replaces variable params with sensible defaults
        inits = getInitVals(self.params)
        inits['stopVal'].val = self._getSecs(inits['stopVal'])
        buff.writeIndented("%s = new sound.Sound({\n"
                           "    win: psychoJS.window,\n"
                           "    value: %s,\n"
                           "    secs: %s,\n"
                           "    });\n" % (inits['name'],
                                          inits['sound'],
                                          inits['stopVal']))
        buff.writeIndented("%(name)s.setVolume(%(volume)s);\n" % (inits))
        # until isFinished and isPlaying are added in JS, we can immitate them here
        code = (
            "%(name)s.isPlaying = false;\n"
            "%(name)s.isFinished = false;\n"
        )
        buff.writeIndentedLines(code % self.params)

    def writeRoutineStartCodeJS(self, buff):
        # do param updates
        BaseDeviceComponent.writeRoutineStartCodeJS(self, buff)        
        # never start a Routine marked as finished
        code = (
            "%(name)s.isFinished = false;"
        )
        buff.writeIndentedLines(code % self.params)  

    def writeFrameCode(self, buff):
        """Write the code that will be called every frame
        """
        # Write start code to update parameters. Unlike BaseVisualComponents, which
        # inserts writeActiveTestCode() after the start code, we need to insert it
        # here before the start code to provide the correct parameters for calling
        # the play() method.

        buff.writeIndented("\n")
        buff.writeIndented(f"# *{self.params['name']}* updates\n")
        self.writeParamUpdates(buff, 'set every frame')

        # write code for starting
        indented = self.writeStartTestCode(buff)
        if indented:
            if self.params['syncScreenRefresh'].val:
                code = ("%(name)s.play(when=win)  # sync with win flip\n")
            else:
                code = "%(name)s.play()  # start the sound (it finishes automatically)\n"
            buff.writeIndentedLines(code % self.params)
        buff.setIndentLevel(-indented, relative=True)

        # write code for stopping
        indented = self.writeStopTestCode(buff, extra=" or %(name)s.isFinished")
        if indented:
            # stop playback
            code = (
                "%(name)s.stop()\n"
            )
            buff.writeIndentedLines(code % self.params)
            # force end of Routine if asked
            if self.params['forceEndRoutine']:
                code = (
                    "# %(name)s has finished playback, so force end Routine\n"
                    "continueRoutine = False\n"
                )
                buff.writeIndentedLines(code % self.params)
        # because of the 'if' statement of the time test
        buff.setIndentLevel(-indented, relative=True)

    def writeFrameCodeJS(self, buff):
        """Write the code that will be called every frame
        """
        # until isFinished and isPlaying are added in JS, we can immitate them here
        code = (
            "if (%(name)s.status === STARTED) {\n"
            "    %(name)s.isPlaying = true;\n"
            "    if (t >= (%(name)s.getDuration() + %(name)s.tStart)) {\n"
            "        %(name)s.isFinished = true;\n"
            "    }\n"
            "}\n"
        )
        buff.writeIndentedLines(code % self.params)

        # the sound object is unusual, because it is controlling the playback stream
        buff.writeIndented("// start/stop %(name)s\n" % (self.params))
        # do this EVERY frame, even before/after playing?
        self.writeParamUpdates(buff, 'set every frame', target="PsychoJS")
        # no start test is written (and nothing plays) if the start is blank, so
        # close only the if statement(s) actually opened
        indented = self.writeStartTestCodeJS(buff)
        if indented:
            if self.params['syncScreenRefresh'].val:
                code = ("psychoJS.window.callOnFlip(function(){ %(name)s.play(); });  // screen flip\n")
            else:
                code = "%(name)s.play();  // start the sound (it finishes automatically)\n"
            code += "%(name)s.status = PsychoJS.Status.STARTED;\n"
            buff.writeIndentedLines(code % self.params)
        for n in range(indented):
            buff.setIndentLevel(-1, relative=True)
            buff.writeIndentedLines('}\n')

        # are we stopping this frame?
        indented = self.writeStopTestCodeJS(buff, extra=" || %(name)s.isFinished")
        if indented:
            # stop playback
            code = (
                "// stop playback\n"
                "%(name)s.stop();\n"
            )
            buff.writeIndentedLines(code % self.params)
            # end Routine if asked
            if self.params['forceEndRoutine']:
                code = (
                    "// %(name)s has finished playback, so force end Routine\n"
                    "continueRoutine = false;\n"
                )
                buff.writeIndentedLines(code % self.params)
            # exit if statement(s)
            for n in range(indented):
                buff.setIndentLevel(-1, relative=True)
                buff.writeIndentedLines("}\n")

    def writeRoutineEndCode(self, buff):
        if self.params['stopWithRoutine']:
            # stop at the end of the Routine, if requested
            code = (
                "%(name)s.pause()  # ensure sound has stopped at end of Routine\n"
            )
            buff.writeIndentedLines(code % self.params)
        if self.params['saveStartStop']:
            # store when the sound actually started, according to the audio
            # driver, which can be later than it was scheduled to
            code = (
                "thisExp.addData(\n"
                "    '%(name)s.startedActual', getattr(%(name)s, 'tStartActual', None)\n"
                ")\n"
            )
            buff.writeIndentedLines(code % self.params)
        # get parent to write code too (e.g. store onset/offset times)
        super().writeRoutineEndCode(buff)  # noinspection

    def writeRoutineEndCodeJS(self, buff):
        if self.params['stopWithRoutine']:
            # stop at the end of the Routine, if requested
            code = (
                "%(name)s.stop();  // ensure sound has stopped at end of Routine\n"
            )
            buff.writeIndentedLines(code % self.params)


class SpeakerDeviceBackend(DeviceBackend):
    # name of this backend to display in Device Manager
    backendLabel = "Speaker"
    # class of the device which this backend corresponds to
    deviceClass = "psychopy.hardware.speaker.SpeakerDevice"
    # icon to show in device manager
    icon = "light/sound.png"

    def __init__(self, profile):
        # init parent class
        DeviceBackend.__init__(self, profile)

        # add params
        self.order += [
            "latencyClass",
            "resample",
            "latencyBias",
        ]
        self.params['latencyClass'] = Param(
            1, valType="code", inputType="choice",
            allowedVals=[0, 1, 2, 3, 4],
            allowedLabels=[
                _translate("Shared"), 
                _translate("Shared low-latency (recommended)"), 
                _translate("Exclusive low-latency"),
                _translate("Exclusive aggressive low-latency (with fallback)"),
                _translate("Exclusive aggressive low-latency (no fallback)"),
            ],
            label=_translate("Latency/exclusivity mode"),
            hint=_translate(
                "How should PsychoPy handle latency? Some options will result in other apps being "
                "denied access to the speaker while your experiment is running."
            )
        )
        self.params['resample'] = Param(
            True, valType="str", inputType="bool",
            label=_translate("Resample"),
            hint=_translate(
                "If the sample rate of a clip doesn't match the sample rate of the speaker, should "
                "we resample it to match?"
            )
        )
        self.params['latencyBias'] = Param(
            0, valType="code", inputType="single",
            label=_translate("Latency bias (s)"),
            hint=_translate(
                "Output latency of the speaker in seconds, on top of what its driver reports, as "
                "measured e.g. with a sound sensor. Sounds are started this much earlier to reach "
                "the speaker on time."
            )
        )

    def writeDeviceCode(self, buff):
        """
        Code to setup a device with this backend.

        Parameters
        ----------
        buff : io.StringIO
            Text buffer to write code to.
        """
        # alert user to inefficient configuration
        if self.params['resample'] and self.params['latencyClass'] == 2:
            alert(3210, obj=self, strFields={'deviceName': self.params['deviceLabel']})
        # write basic code
        self.writeBaseDeviceCode(buff, close=False)
        # add exclusive param and close
        code = (
            "    resample=%(resample)s,\n"
            "    latencyClass=%(latencyClass)s,\n"
        )
        # only given if set, as speakers of plugin backends may not take it
        if str(self.params['latencyBias'].val).strip() not in ("", "0", "0.0", "None"):
            code += "    latencyBias=%(latencyBias)s,\n"
        code += ")\n"
        buff.writeIndentedLines(code % self.params)


# register backend with Component
SoundComponent.registerBackend(SpeakerDeviceBackend)
