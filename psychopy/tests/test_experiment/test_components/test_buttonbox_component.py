"""Regression tests for ButtonBoxComponent RT logging and channel 0 handling."""

import ast
from types import SimpleNamespace

from psychopy import constants
from psychopy.experiment import Experiment
from psychopy.experiment.components.buttonBox import ButtonBoxComponent
from psychopy.experiment.exports import IndentingBuffer


class _FakeClock:
    def getTime(self):
        return 0.0


class _FakeWindow:
    def callOnFlip(self, fn, *args, **kwargs):
        fn(*args, **kwargs)

    def timeOnFlip(self, obj, attr):
        setattr(obj, attr, 0.0)


class _FakeExp:
    def __init__(self):
        self.data = {}

    def addData(self, name, value):
        self.data[name] = value

    def timestampOnFlip(self, win, name):
        self.data[name] = 0.0


class _FakeButtonBox:
    def __init__(self, frames_responses):
        self.status = constants.NOT_STARTED
        self.buttons = []
        self.times = []
        self.rt = []
        self.corr = []
        self.responses = []
        self._frames = list(frames_responses)

    def resetTimer(self, clock):
        pass

    def clearResponses(self):
        self.responses = []

    def getResponses(self, state=None, channel=None, clear=True):
        if self._frames:
            return self._frames.pop(0)
        return []


def _make_buttonbox_component(**param_overrides):
    """Create a ButtonBoxComponent inside a minimal Experiment and Routine."""
    exp = Experiment()
    rt = exp.addRoutine("trial")
    exp.flow.addRoutine(rt, 0)
    comp = ButtonBoxComponent(
        exp=exp,
        parentName="trial",
        name="buttonBox",
        startVal=0.0,
        stopVal=2.0,
        forceEndRoutine=False,
    )
    for key, val in param_overrides.items():
        comp.params[key].val = val
    rt.addComponent(comp)
    return comp, exp


def _render_component_sections(comp):
    """Render routine start, frame, and routine end Python code and verify syntax."""
    sections = {}
    for key, writer in (
        ("start", comp.writeRoutineStartCode),
        ("frame", comp.writeFrameCode),
        ("end", comp.writeRoutineEndCode),
    ):
        buff = IndentingBuffer(target="PsychoPy")
        writer(buff)
        code = buff.getvalue()
        ast.parse(code)
        sections[key] = code
    return sections


def _run_simulated_trial(comp, frames_responses):
    """Execute generated start, frame, and end code across simulated frames."""
    sections = _render_component_sections(comp)
    bbox = _FakeButtonBox(frames_responses)
    this_exp = _FakeExp()
    ns = {
        "buttonBox": bbox,
        "thisExp": this_exp,
        "win": _FakeWindow(),
        "core": SimpleNamespace(Clock=_FakeClock),
        "NOT_STARTED": constants.NOT_STARTED,
        "STARTED": constants.STARTED,
        "FINISHED": constants.FINISHED,
        "continueRoutine": True,
        "frameTolerance": 0.001,
    }

    exec(sections["start"], ns)
    for idx in range(len(frames_responses)):
        ns["frameN"] = idx
        ns["t"] = idx * 0.1
        ns["tThisFlip"] = idx * 0.1
        ns["tThisFlipGlobal"] = idx * 0.1
        exec(sections["frame"], ns)
    exec(sections["end"], ns)
    return bbox, this_exp, sections


def test_routine_end_logs_rt_attribute_not_times():
    """writeRoutineEndCode() must record buttonBox.rt rather than buttonBox.times."""
    comp, exp = _make_buttonbox_component(store="first")
    sections = _render_component_sections(comp)

    assert "thisExp.addData('buttonBox.rt', buttonBox.rt)" in sections["end"]
    assert "buttonBox.times" not in sections["end"]
    ast.parse(exp.writeScript(target="PsychoPy"))


def test_store_first_preserves_channel_zero_response_and_logs_rt():
    """Channel 0 is falsy and must not be overwritten by later button presses."""
    comp, _ = _make_buttonbox_component(
        store="first",
        storeCorrect=True,
        correctAns="[0]",
    )
    first_press = SimpleNamespace(channel=0, t=0.25)
    second_press = SimpleNamespace(channel=1, t=0.50)
    third_press = SimpleNamespace(channel=2, t=0.75)

    # Test both same-frame and subsequent-frame presses after channel 0.
    bbox, this_exp, _ = _run_simulated_trial(
        comp,
        [[first_press, second_press], [third_press]],
    )

    assert bbox.buttons == 0
    assert bbox.rt == 0.25
    assert bbox.corr == 1
    assert this_exp.data["buttonBox.buttons"] == 0
    assert this_exp.data["buttonBox.rt"] == 0.25
    assert this_exp.data["buttonBox.corr"] == 1


def test_store_last_and_all_log_recorded_rts():
    """store='last' and store='all' must log their recorded RTs to thisExp."""
    first_press = SimpleNamespace(channel=0, t=0.25)
    second_press = SimpleNamespace(channel=1, t=0.50)

    comp_last, _ = _make_buttonbox_component(store="last")
    bbox_last, exp_last, _ = _run_simulated_trial(
        comp_last,
        [[first_press], [second_press]],
    )
    assert bbox_last.buttons == 1
    assert bbox_last.rt == 0.50
    assert exp_last.data["buttonBox.buttons"] == 1
    assert exp_last.data["buttonBox.rt"] == 0.50

    comp_all, _ = _make_buttonbox_component(store="all")
    bbox_all, exp_all, _ = _run_simulated_trial(
        comp_all,
        [[first_press], [second_press]],
    )
    assert bbox_all.buttons == [0, 1]
    assert bbox_all.rt == [0.25, 0.50]
    assert exp_all.data["buttonBox.buttons"] == [0, 1]
    assert exp_all.data["buttonBox.rt"] == [0.25, 0.50]
