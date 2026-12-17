from .. import BaseDeviceRoutine
from psychopy.localization import _translate
from psychopy.experiment.eyetracking import (
    MouseGazeEyetrackerDeviceBackend, getEyetrackerDeviceCode
)
from psychopy.experiment import Param
from pathlib import Path
from psychopy.alerts import alert


class EyetrackerCalibrationRoutine(BaseDeviceRoutine):
    categories = ['Eyetracking']
    targets = ["PsychoPy"]
    version = "2021.2.0"
    iconFile = Path(__file__).parent / "eyetracker_calib.png"
    iconSVG = Path(__file__).parent / 'EyetrackerCalibrationRoutine.svg'
    tooltip = _translate("Run a Routine which calibrates an eyetracker")
    beta = True

    def __init__(self, exp, name='calibration',
                 progressMode="time", targetDur=1.5, expandDur=1, expandScale=1.5,
                 movementAnimation=True, movementDur=1.0, targetDelay=1.0,
                 useCustom=False, customTarget="",
                 innerFillColor='green', innerBorderColor='black', innerBorderWidth=2, innerRadius=0.0035,
                 fillColor='', borderColor="black", borderWidth=2, outerRadius=0.01,
                 colorSpace="rgb", initialSize=0.1, units='from exp settings',
                 targetLayout="NINE_POINTS", randomisePos=True, textColor='white',
                 deviceLabel="",
                 disabled=False
                 ):
        # Initialise base routine
        BaseDeviceRoutine.__init__(
            self, exp, name=name, deviceLabel=deviceLabel, disabled=disabled
        )
        self.params['deviceLabel'].hint = _translate(
            "The eyetracker from Device Manager to calibrate. Leave blank to use the eyetracker "
            "set in Experiment Settings."
        )
        self.url = "https://psychopy.org/builder/components/eyetracker_calibration.html"

        self.exp.requirePsychopyLibs(['iohub', 'hardware', 'visual'])
        self.exp.requireImport(
            importName="EyetrackerCalibration",
            importFrom="psychopy.hardware.eyetracker"
        )

        # Basic params
        self.order += [
            "targetLayout",
            "randomisePos",
            "textColor"
        ]

        del self.params['stopVal']
        del self.params['stopType']

        self.params['targetLayout'] = Param(targetLayout,
                                            valType='str', inputType="choice", categ='Basic',
                                            allowedVals=['THREE_POINTS', 'FIVE_POINTS', 'NINE_POINTS', "THIRTEEN_POINTS"],
                                            hint=_translate("How many targets do you want to be presented for calibration? Points will be displayed in a grid."),
                                            label=_translate("Target layout"))

        self.params['randomisePos'] = Param(randomisePos,
                                            valType='bool', inputType="bool", categ='Basic',
                                            hint=_translate("Should the order of target positions be randomised?"),
                                            label=_translate("Randomise target positions"))
        self.params['textColor'] = Param(textColor,
                                     valType='color', inputType="color", categ='Basic',
                                     hint=_translate("Text foreground color"),
                                     label=_translate("Text color"))
        # Target Params
        self.order += [
            "useCustom",
            "customTarget",
            "targetStyle",
            "fillColor",
            "borderColor",
            "innerFillColor",
            "innerBorderColor",
            "colorSpace",
            "borderWidth",
            "innerBorderWidth",
            "outerRadius",
            "innerRadius",
        ]

        self.params['useCustom'] = Param(
            useCustom, valType="code", inputType="bool", categ="Target",
            label=_translate("Use custom?"),
            hint=_translate(
                "Check this box to use a custom stimulus as a calibration target, rather than "
                "creating one from params."
            ),
            direct=False
        )

        self.params['customTarget'] = Param(
            customTarget, 
            valType="str", 
            inputType="file", 
            categ="Target",
            label=_translate("Custom target"),
            hint=_translate(
                "Image file, video file, or the name of a visual Component to use as a calibration target"
            ),
            direct=False
        )
        self.params['initialSize'] = Param(
            initialSize,
            valType='list', 
            inputType="single", 
            categ='Target',
            updates='constant', 
            allowedTypes=[],
            allowedUpdates=['constant', 'set every repeat', 'set every frame'],
            label=_translate("Size [w,h]"),
            hint=_translate(
                "Base size of the target, it will shrink or grow according to your chosen animation"
            ),
            direct=False
        )
        # hide all custom params if not using custom
        for thisParam in (
            "customTarget",
            "size"
        ):
            self.depends.append({
                "dependsOn": 'useCustom',  # if...
                "condition": "",  # meets...
                "param": thisParam,  # then...
                "true": "show",  # should...
                "false": "hide",  # otherwise...
            })

        self.params['innerFillColor'] = Param(innerFillColor,
                                     valType='color', inputType="color", categ='Target',
                                     hint=_translate("Fill color of the inner part of the target"),
                                     label=_translate("Inner fill color"))

        self.params['innerBorderColor'] = Param(innerBorderColor,
                                           valType='color', inputType="color", categ='Target',
                                           hint=_translate("Border color of the inner part of the target"),
                                           label=_translate("Inner border color"))

        self.params['fillColor'] = Param(fillColor,
                                         valType='color', inputType="color", categ='Target',
                                         hint=_translate("Fill color of the outer part of the target"),
                                         label=_translate("Outer fill color"))

        self.params['borderColor'] = Param(borderColor,
                                           valType='color', inputType="color", categ='Target',
                                           hint=_translate("Border color of the outer part of the target"),
                                           label=_translate("Outer border color"))

        self.params['colorSpace'] = Param(colorSpace,
                                          valType='str', inputType="choice", categ='Target',
                                          allowedVals=['named', 'hex', 'rgb', 'dkl', 'lms', 'hsv'],
                                          hint=_translate(
                                              "In what format (color space) have you specified the colors? (rgb, dkl, lms, hsv)"),
                                          label=_translate("Color space"))

        self.params['borderWidth'] = Param(borderWidth,
                                           valType='num', inputType="single", categ='Target',
                                           hint=_translate("Width of the line around the outer part of the target"),
                                           label=_translate("Outer border width"))

        self.params['innerBorderWidth'] = Param(innerBorderWidth,
                                           valType='num', inputType="single", categ='Target',
                                           hint=_translate("Width of the line around the inner part of the target"),
                                           label=_translate("Inner border width"))

        self.params['outerRadius'] = Param(outerRadius,
                                           valType='num', inputType="single", categ='Target',
                                           hint=_translate("Size (radius) of the outer part of the target"),
                                           label=_translate("Outer radius"))

        self.params['innerRadius'] = Param(innerRadius,
                                           valType='num', inputType="single", categ='Target',
                                           hint=_translate("Size (radius) of the inner part of the target"),
                                           label=_translate("Inner radius"))
        # hide all target params if using custom
        for thisParam in (
            "targetStyle",
            "fillColor",
            "borderColor",
            "innerFillColor",
            "innerBorderColor",
            "colorSpace",
            "borderWidth",
            "innerBorderWidth",
            "outerRadius",
            "innerRadius",
        ):
            self.depends.append({
                "dependsOn": 'useCustom',  # if...
                "condition": "==False",  # meets...
                "param": thisParam,  # then...
                "true": "show",  # should...
                "false": "hide",  # otherwise...
            })

        self.params['units'] = Param(
            units,
            valType='str', 
            inputType="choice", 
            categ='Target',
            allowedVals=['from exp settings'], 
            direct=False,
            hint=_translate("Units of dimensions for this stimulus"),
            label=_translate("Spatial units")
        )

        # Animation Params
        self.order += [
            "progressMode",
            "targetDur",
            "expandDur",
            "expandScale",
            "movementAnimation",
            "movementDur",
            "targetDelay"
        ]

        self.params['progressMode'] = Param(progressMode,
                                            valType="str", inputType="choice", categ="Animation",
                                            allowedVals=["space key", "time"],
                                            hint=_translate("Should the target move to the next position after a "
                                                            "keypress or after an amount of time?"),
                                            label=_translate("Progress mode"))

        self.depends.append(
            {"dependsOn": "progressMode",  # must be param name
             "condition": "in ['time', 'either']",  # val to check for
             "param": "targetDur",  # param property to alter
             "true": "show",  # what to do with param if condition is True
             "false": "hide",  # permitted: hide, show, enable, disable
             }
        )

        self.params['targetDur'] = Param(targetDur,
                                         valType='num', inputType="single", categ='Animation',
                                         hint=_translate(
                                             "Time limit (s) after which progress to next position"),
                                         label=_translate("Target duration"))

        self.depends.append(
            {"dependsOn": "progressMode",  # must be param name
             "condition": "in ['space key', 'either']",  # val to check for
             "param": "expandDur",  # param property to alter
             "true": "show",  # what to do with param if condition is True
             "false": "hide",  # permitted: hide, show, enable, disable
             }
        )

        self.params['expandDur'] = Param(expandDur,
                                         valType='num', inputType="single", categ='Animation',
                                         hint=_translate(
                                             "Duration of the target expand/contract animation"),
                                         label=_translate("Expand / contract duration"))

        self.params['expandScale'] = Param(expandScale,
                                           valType='num', inputType="single", categ='Animation',
                                           hint=_translate("How many times bigger than its size the target grows"),
                                           label=_translate("Expand scale"))

        self.params['movementAnimation'] = Param(movementAnimation,
                                                 valType='bool', inputType="bool", categ='Animation',
                                                 hint=_translate(
                                                     "Enable / disable animations as target stim changes position"),
                                                 label=_translate("Animate position changes"))

        self.depends.append(
            {"dependsOn": "movementAnimation",  # must be param name
             "condition": "== True",  # val to check for
             "param": "movementDur",  # param property to alter
             "true": "show",  # what to do with param if condition is True
             "false": "hide",  # permitted: hide, show, enable, disable
             }
        )

        self.params['movementDur'] = Param(movementDur,
                                           valType='num', inputType="single", categ='Animation',
                                           hint=_translate(
                                               "Duration of the animation during position changes."),
                                           label=_translate("Movement duration"))

        self.depends.append(
            {"dependsOn": "movementAnimation",  # must be param name
             "condition": "== False",  # val to check for
             "param": "targetDelay",  # param property to alter
             "true": "show",  # what to do with param if condition is True
             "false": "hide",  # permitted: hide, show, enable, disable
             }
        )

        self.params['targetDelay'] = Param(targetDelay,
                                           valType='num', inputType="single", categ='Animation',
                                           hint=_translate(
                                               "Duration of the delay between positions."),
                                           label=_translate("Target delay"))

    def writeMainCode(self, buff):
        # Alert user if eyetracking isn't setup
        if not self.exp.usesEyetracker(self):
            alert(code=4505, obj=self)
        # Get inits
        inits = self.params
        # Code-ify 'from exp settings'
        if self.params['units'].val == 'from exp settings':
            inits['units'].val = None
        # Synonymise expand dur and target dur
        if inits['progressMode'].val == 'time':
            inits['expandDur'] = inits['targetDur']
        if inits['progressMode'].val == 'space key':
            inits['targetDur'] = inits['expandDur']
        # Synonymise movement dur and target delay
        if inits['movementAnimation'].val:
            inits['targetDelay'] = inits['movementDur']
        else:
            inits['movementDur'] = inits['targetDelay']

        BaseDeviceRoutine.writeMainCode(self, buff)

        # legacy: Make sure customTarget is type string (prior to 2027.1 it was code, which now breaks)
        if (self.params['customTarget'].valType == "code"):
            self.params['customTarget'].valType = "str"
        # make target
        code = (
            "# define target for %(name)s\n"
        )
        if self.params['useCustom']:
            # start off with the target as given, make stimuli if relevant
            code += (
                "%(name)sTarget = %(customTarget)s\n"
                "# if %(name)sTarget is a filepath, make a stimulus from it\n"
                "if isinstance(%(name)sTarget, str):\n"
                "    if os.path.splitext(%(name)sTarget)[1] in ['.mp4', '.mov', '.mkv', '.avi', '.wmv']:\n"
                "        # these filetypes suggest a movie file\n"
                "        %(name)sTarget = visual.MovieStim(\n"
                "            win=win,\n"
                "            movie=os.path.abspath(%(name)sTarget)\n"
                "        )\n"
                "    else:\n"
                "        # any other filetype, assume it's an image\n"
                "        %(name)sTarget = visual.ImageStim(\n"
                "            win=win,\n"
                "            image=os.path.abspath(%(name)sTarget)\n"
                "        )\n"
                "# set size\n"
                "if hasattr(%(name)sTarget, 'units'):\n"
                "    %(name)sTarget.units = %(units)s\n"
                "if hasattr(%(name)sTarget, 'size'):\n"
                "    %(name)sTarget.size = %(initialSize)s\n"
            )
        else:
            code += (
                "%(name)sTarget = visual.TargetStim(win, \n"
                "    name='%(name)sTarget',\n"
                "    radius=%(outerRadius)s, \n"
                "    fillColor=%(fillColor)s, \n"
                "    borderColor=%(borderColor)s, \n"
                "    lineWidth=%(borderWidth)s, \n"
                "    innerRadius=%(innerRadius)s, \n"
                "    innerFillColor=%(innerFillColor)s, \n"
                "    innerBorderColor=%(innerBorderColor)s, \n"
                "    innerLineWidth=%(innerBorderWidth)s,\n"
                "    colorSpace=%(colorSpace)s, \n"
                "    units=%(units)s\n"
                ")\n"
            )
        buff.writeIndentedLines(code % inits)
        # Make config object
        code = (
            "# define parameters for %(name)s\n"
            "%(name)s = EyetrackerCalibration(win, \n"
        )
        buff.writeIndentedLines(code % inits)
        buff.setIndentLevel(1, relative=True)
        code = (
                "%(tracker)s, %(name)sTarget,\n"
                "units=%(units)s, colorSpace=%(colorSpace)s,\n"
                "progressMode=%(progressMode)s, targetDur=%(targetDur)s, expandScale=%(expandScale)s,\n"
                "targetLayout=%(targetLayout)s, randomisePos=%(randomisePos)s, textColor=%(textColor)s,\n"
                "movementAnimation=%(movementAnimation)s, targetDelay=%(targetDelay)s\n"
        )
        buff.writeIndentedLines(code % dict(
            inits, tracker=getEyetrackerDeviceCode(self.params['deviceLabel'])
        ))
        buff.setIndentLevel(-1, relative=True)
        code = (
            ")\n"
            "# run calibration\n"
            "%(name)s.run()\n"
            "# clear any keypresses from during %(name)s so they don't interfere with the experiment\n"
            "defaultKeyboard.clearEvents()\n"
        )
        buff.writeIndentedLines(code % inits)


EyetrackerCalibrationRoutine.registerBackend(MouseGazeEyetrackerDeviceBackend)
