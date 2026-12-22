#!/usr/bin/env python
# -*- coding: utf-8 -*-

# Part of the PsychoPy library
# Copyright (C) 2002-2018 Jonathan Peirce (C) 2019-2025 Open Science Tools Ltd.
# Distributed under the terms of the GNU General Public License (GPL).

from pathlib import Path
import copy

from psychopy.experiment.components import BaseVisualComponent, BaseDeviceComponent, getInitVals, Param, _translate
from psychopy.experiment.components.sound import SpeakerDeviceBackend

# Backends which can decode movies with hardware, as
# `psychopy.visual.movies.hardwareDecodingBackends()` gives them (which isn't
# imported, as that would import `psychopy.visual`), for which the option is
# shown and written
HARDWARE_DECODING_BACKENDS = ('pyav',)

# Backends whose audio PsychoPy plays itself, rather than the decoder, for
# which the option to extract the audio track rather than stream it is shown
# and written (see `MovieStim(extractAudioTrack=...)`)
AUDIO_TRACK_BACKENDS = ('pyav', 'opencv')


class MovieComponent(BaseVisualComponent, BaseDeviceComponent):
    """An event class for presenting movie-based stimuli"""

    categories = ['Stimuli']
    targets = ['PsychoPy', 'PsychoJS']
    iconFile = Path(__file__).parent / 'movie.png'
    iconSVG = Path(__file__).parent / 'MovieComponent.svg'
    tooltip = _translate("Play a movie file")

    def __init__(self, exp, parentName, name='movie', movie='',
                 units='from exp settings',
                 pos=(0, 0), size=(0.5, 0.5), anchor="center", ori=0,
                 startType='time (s)', startVal=0.0,
                 stopType='duration (s)', stopVal=1.0,
                 startEstim='', durationEstim='',
                 forceEndRoutine=False, backend='pyav',
                 loop=False, volume=1, noAudio=False,
                 stopWithRoutine=True, hardwareDecoding=False,
                 extractAudioTrack=False
                 ):
        super(MovieComponent, self).__init__(
            exp, parentName, name=name, units=units,
            pos=pos, size=size, ori=ori,
            startType=startType, startVal=startVal,
            stopType=stopType, stopVal=stopVal,
            startEstim=startEstim, durationEstim=durationEstim)

        self.type = 'Movie'
        self.url = "https://www.psychopy.org/builder/components/movie.html"
        # comes immediately after name and timing params
        self.order += ['movie', 'forceEndRoutine', # Basic tab
                       'loop', 'No audio', 'backend', 'hardwareDecoding',
                       'extractAudioTrack',
                       ]

        # params
        self.params['stopVal'].hint = _translate(
            "When does the Component end? (blank to use the duration of "
            "the media)")

        msg = _translate("A filename for the movie (including path)")
        self.params['movie'] = Param(
            movie, valType='file', inputType="file", allowedTypes=[], categ='Basic',
            updates='constant', allowedUpdates=['constant', 'set every repeat'],
            hint=msg,
            label=_translate("Movie file"))

        msg = _translate("What underlying lib to use for loading movies")
        self.params['backend'] = Param(
            backend, valType='str', inputType="choice", categ='Playback',
            allowedVals=['pyav', 'ffpyplayer', 'moviepy', 'opencv', 'vlc'],
            hint=msg, direct=False,
            label=_translate("Backend"))

        msg = _translate(
            "Decode the movie on the graphics card's video decoder rather "
            "than the CPU, where there is one that can, leaving the CPU free "
            "for the experiment. Worthwhile for high resolution (e.g. 4K) "
            "movies, or on computers with few CPU cores. Otherwise the movie "
            "is decoded on the CPU as usual.")
        self.params['hardwareDecoding'] = Param(
            hardwareDecoding, valType='bool', inputType="bool",
            categ='Playback', updates='constant', hint=msg,
            label=_translate("Hardware decoding"))
        # only shown for the backends which decode with hardware
        self.depends.append(
            {"dependsOn": "backend",
             "condition": "in {!r}".format(list(HARDWARE_DECODING_BACKENDS)),
             "param": "hardwareDecoding",
             "true": "show",
             "false": "hide",
             }
        )

        msg = _translate("Prevent the movie's audio from being loaded or "
               "played")
        self.params["No audio"] = Param(
            noAudio, valType='bool', inputType="bool", categ='Playback',
            hint=msg,
            label=_translate("No audio"))

        self.depends.append(
            {"dependsOn": "No audio",  # must be param name
             "condition": "==False",  # val to check for
             "param": "volume",  # param property to alter
             "true": "show",  # what to do with param if condition is True
             "false": "hide",  # permitted: hide, show, enable, disable
             }
        )

        msg = _translate(
            "Load the movie's whole audio track into memory when the movie "
            "loads, rather than reading it from the movie file a little at a "
            "time as the movie plays. Takes longer to load and more memory "
            "for long movies, but leaves less to do while the movie plays.")
        self.params['extractAudioTrack'] = Param(
            extractAudioTrack, valType='bool', inputType="bool",
            categ='Playback', updates='constant', hint=msg,
            label=_translate("Extract audio track"))
        # only shown for the backends whose audio PsychoPy plays itself...
        self.depends.append(
            {"dependsOn": "backend",
             "condition": "in {!r}".format(list(AUDIO_TRACK_BACKENDS)),
             "param": "extractAudioTrack",
             "true": "show",
             "false": "hide",
             }
        )
        # ...and only of use with audio
        self.depends.append(
            {"dependsOn": "No audio",
             "condition": "==False",
             "param": "extractAudioTrack",
             "true": "enable",
             "false": "disable",
             }
        )

        msg = _translate("How loud should audio be played?")
        self.params["volume"] = Param(
            volume, valType='num', inputType="single", categ='Playback',
            hint=msg,
            label=_translate("Volume"))

        msg = _translate("Should the end of the movie cause the end of "
                         "the Routine (e.g. trial)?")
        self.params['forceEndRoutine'] = Param(
            forceEndRoutine, valType='bool', inputType="bool", allowedTypes=[], categ='Basic',
            updates='constant', allowedUpdates=[],
            hint=msg,
            label=_translate("Force end of Routine"))

        msg = _translate("Whether the movie should loop back to the beginning "
                         "on completion.")
        self.params['loop'] = Param(
            loop, valType='bool', inputType="bool", categ='Playback',
            hint=msg,
            label=_translate("Loop playback"))
        self.params['stopWithRoutine'] = Param(
            stopWithRoutine, valType='bool', inputType="bool", updates='constant', categ='Playback',
            hint=_translate(
                "Should playback cease when the Routine ends? Untick to continue playing "
                "after the Routine has finished."),
            label=_translate('Stop with Routine?'))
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

        self.addDeviceParams()
        self.params['deviceLabel'].label = _translate("Speaker device")

        # these are normally added but we don't want them for a movie
        del self.params['color']
        del self.params['colorSpace']
        del self.params['fillColor']
        del self.params['borderColor']

    def _writeCreationCode(self, buff, useInits):
        # This will be called by either self.writeInitCode() or
        # self.writeRoutineStartCode()
        #
        # The reason for this is that moviestim is actually created fresh each
        # time the movie is loaded.
        #
        # leave units blank if not needed
        if self.params['units'].val == 'from exp settings':
            unitsStr = "units=''"
        else:
            unitsStr = "units=%(units)s" % self.params

        # If we're in writeInitCode then we need to convert params to initVals
        # because some (variable) params haven't been created yet.
        if useInits:
            params = getInitVals(self.params)
        else:
            params = self.params

        # only the old backends get here, see `writeInitCode`
        if self.params['backend'].val == 'moviepy':
            code = ("%s = visual.MovieStim3(\n" % params['name'] +
                    "    win=win, name='%s', %s,\n" % (
                        params['name'], unitsStr) +
                    "    noAudio = %(No audio)s,\n" % params)
        else:  # avbin
            code = ("%s = visual.MovieStim(\n" % params['name'] +
                    "    win=win, name='%s', %s,\n" % (
                        params['name'], unitsStr))

        code += ("    filename=%(movie)s,\n"
                 "    ori=%(ori)s, pos=%(pos)s, opacity=%(opacity)s,\n"
                 "    loop=%(loop)s, anchor=%(anchor)s,\n"
                 % params)

        buff.writeIndentedLines(code)

        if self.params['size'].val != '':
            buff.writeIndented("    size=%(size)s,\n" % params)

        depth = -self.getPosInRoutine()
        code = ("    depth=%.1f,\n"
                "    )\n")
        buff.writeIndentedLines(code % depth)

    def writeInitCode(self, buff):
        # Get init values
        params = getInitVals(self.params)
        params['depth'] = -self.getPosInRoutine()

        # synonymise "from experiment settings" with None
        if params["units"].val.lower() == "from exp settings":
            params["units"].valType = "code"
            params["units"].val = None

        # Handle old backends
        if self.params['backend'].val in ('moviepy', 'avbin'):
            if self.params['movie'].updates == 'constant':
                # create the code using init vals
                self._writeCreationCode(buff, useInits=True)
            else:
                # ensure name is bound before Routine(..., components=[...])
                buff.writeIndented("%(name)s = None\n" % params)
            return

        code = (
            "%(name)s = visual.MovieStim(\n"
        )
        buff.writeIndentedLines(code % params)
        buff.setIndentLevel(+1, relative=True)
        code = (
            "win, name='%(name)s',\n"
            "filename=%(movie)s, movieLib=%(backend)s,\n"
            "loop=%(loop)s, volume=%(volume)s, noAudio=%(No audio)s,\n"
            "pos=%(pos)s, size=%(size)s, units=%(units)s,\n"
            "ori=%(ori)s, anchor=%(anchor)s,"
            "opacity=%(opacity)s, contrast=%(contrast)s,\n"
            "audioDevice=%(deviceLabel)s,"
            "depth=%(depth)s"
        )
        # Only for backends which decode with hardware, as it's only shown for
        # those (it would be decoded in software with a warning otherwise)
        if self.params['backend'].val in HARDWARE_DECODING_BACKENDS and \
                self.params['hardwareDecoding']:
            code += ", hardwareDecoding=%(hardwareDecoding)s"
        # Likewise only for backends whose audio PsychoPy plays itself, and
        # only when there's audio to play
        if self.params['backend'].val in AUDIO_TRACK_BACKENDS and \
                self.params['extractAudioTrack'] and \
                not self.params['No audio']:
            code += ", extractAudioTrack=%(extractAudioTrack)s"
        buff.writeIndentedLines((code + "\n") % params)
        buff.setIndentLevel(-1, relative=True)
        code = (
            ")\n"
        )
        buff.writeIndentedLines(code % params)

    def writeInitCodeJS(self, buff):
        # get init values
        inits = getInitVals(self.params)
        inits['depth'] = -self.getPosInRoutine()
        # choose a movie attribute
        if "youtube.com/watch" in str(inits['movie'].val):
            inits['movieAttr'] = "youtubeUrl"
        else:
            inits['movieAttr'] = "movie"
        # create a movie stim
        code = (
            "%(name)sClock = new util.Clock();\n"
            "%(name)s = new visual.MovieStim({\n"
            "  win: psychoJS.window,\n"
            "  %(movieAttr)s: %(movie)s,\n"
            "  name: '%(name)s',\n"
            "  units: %(units)s,\n"
            "  pos: %(pos)s,\n"
            "  anchor: %(anchor)s,\n"
            "  size: %(size)s,\n"
            "  ori: %(ori)s,\n"
            "  opacity: %(opacity)s,\n"
            "  loop: %(loop)s,\n"
            "  noAudio: %(No audio)s,\n"
            "  depth: %(depth)s\n"
            "})\n"
        )
        buff.writeIndentedLines(code % inits)

    def writeRoutineStartCode(self, buff):
        if (
            self.params['backend'].val in ('moviepy', 'avbin')
            and self.params['movie'].updates != 'constant'
        ):
            # create the stimulus fresh each repeat using current params
            self._writeCreationCode(buff, useInits=False)
            routine = self.exp.routines.get(self.parentName)
            if routine is not None:
                comps = [
                    c for c in routine
                    if 'startType' in c.params and c.type != 'Variable'
                ]
                if self in comps:
                    idx = comps.index(self)
                    buff.writeIndented(
                        f"{self.parentName}.components[{idx}] = {self.params['name']}\n"
                    )
            # update any other parameters set every repeat (skipping 'movie',
            # which was already passed to the constructor)
            otherParams = [p for p in self.params if p != 'movie']
            self.writeParamUpdates(
                buff, 'set every repeat', paramNames=otherParams
            )
            return
        super().writeRoutineStartCode(buff)

    def writeFrameCode(self, buff):
        """Write the code that will be called every frame
        """
        buff.writeIndented("\n")
        buff.writeIndented("# *%s* updates\n" % self.params['name'])

        # set parameters that need updating every frame
        # do any params need updating? (this method inherited from _base)
        if self.checkNeedToUpdate('set every frame'):
            code = "if %(name)s.status == STARTED:  # only update if being drawn\n" % self.params
            buff.writeIndented(code)

            buff.setIndentLevel(+1, relative=True)  # to enter the if block
            self.writeParamUpdates(buff, 'set every frame')
            buff.setIndentLevel(-1, relative=True)  # to exit the if block

        # writes an if statement to determine whether to draw etc
        indented = self.writeStartTestCode(buff)
        if indented:
            code = (
                "%(name)s.setAutoDraw(True)\n"
            )
            if self.params['backend'].val not in ('moviepy', 'avbin'):
                code += "%(name)s.play()\n"
            buff.writeIndentedLines(code % self.params)
        # because of the 'if' statement of the time test
        buff.setIndentLevel(-indented, relative=True)

        # write code for stopping
        indented = self.writeStopTestCode(buff, extra=" or %(name)s.isFinished")
        if indented:
            code = (
                "%(name)s.setAutoDraw(False)\n"
            )
            buff.writeIndentedLines(code % self.params)
        # to get out of the if statement
        buff.setIndentLevel(-indented, relative=True)

        # do force end of trial code
        if self.params['forceEndRoutine'].val is True:
            code = ("if %s.status == FINISHED:  # force-end the Routine\n"
                    "    continueRoutine = False\n" %
                    self.params['name'])
            buff.writeIndentedLines(code)

    def writeFrameCodeJS(self, buff):
        """Write the code that will be called every frame
        """
        buff.writeIndented("\n")
        buff.writeIndented("// *{name}* updates\n".format(**self.params))
        # writes an if statement to determine whether to draw etc
        self.writeStartTestCodeJS(buff)

        buff.writeIndentedLines("{name}.setAutoDraw(true);\n".format(**self.params))
        buff.writeIndentedLines("{name}.play();\n".format(**self.params))
        # because of the 'if' statement of the time test
        buff.setIndentLevel(-1, relative=True)
        buff.writeIndented("}\n\n")
        if self.params['stopVal'].val not in ['', None, -1, 'None']:
            # writes an if statement to determine whether to draw etc
            self.writeStopTestCodeJS(buff)
            buff.writeIndentedLines("{name}.setAutoDraw(false);\n".format(**self.params))
            # to get out of the if statement
            buff.setIndentLevel(-1, relative=True)
            buff.writeIndented("}\n\n")
        # set parameters that need updating every frame
        # do any params need updating? (this method inherited from _base)
        if self.checkNeedToUpdate('set every frame'):
            code = ("if ({name}.status === PsychoJS.Status.STARTED)  {{"
                    "  // only update if being drawn\n").format(**self.params)
            buff.writeIndentedLines(code)

            buff.setIndentLevel(+1, relative=True)  # to enter the if block
            self.writeParamUpdatesJS(buff, 'set every frame')
            buff.setIndentLevel(-1, relative=True)  # to exit the if block
            buff.writeIndentedLines("}\n")
        # do force end of trial code
        if self.params['forceEndRoutine'].val is True:
            code = ("if ({name}.status === PsychoJS.Status.FINISHED) {{  // force-end the Routine\n"
                    "    continueRoutine = false;\n"
                    "}}\n".format(**self.params))
            buff.writeIndentedLines(code)

    def writeRoutineEndCode(self, buff):
        if self.params['stopWithRoutine']:
            # stop at the end of the Routine, if requested
            code = (
                "%(name)s.setAutoDraw(False)\n"
                "%(name)s.stop()  # ensure movie has stopped at end of Routine\n"
            )
            buff.writeIndentedLines(code % self.params)

    def writeRoutineEndCodeJS(self, buff):
        if self.params['stopWithRoutine']:
            # stop at the end of the Routine, if requested
            code = (
                "%(name)s.stop();  // ensure movie has stopped at end of Routine\n"
            )
            buff.writeIndentedLines(code % self.params)


# register backend with Component
MovieComponent.registerBackend(SpeakerDeviceBackend)
