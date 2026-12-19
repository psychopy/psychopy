"""Regression tests for SoundSensorComponent first-response storage and t=0 handling."""

import ast
from types import SimpleNamespace

from psychopy import constants
from psychopy.experiment import Experiment
from psychopy.experiment.components.soundsensor import SoundSensorComponent
from psychopy.experiment.exports import IndentingBuffer


class _FakeWindow:
    def timeOnFlip(self, obj, attr):
        setattr(obj, attr, 0.0)


class _FakeExp:
    def __init__(self):
        self.data = {}

    def addData(self, name, value):
        self.data[name] = value

    def timestampOnFlip(self, win, name):
        self.data[name] = 0.0


class _FakeSoundSensor:
    def __init__(self, frames_responses):
        self.status = constants.NOT_STARTED
        self.buttons = []
        self.times = []
        self.corr = []
        self.responses = []
        self._frames = list(frames_responses)

    def resetTimer(self, clock=None):
        pass

    def clearResponses(self):
        self.responses = []

    def getResponses(self, state=None, clear=True):
        if self._frames:
            return self._frames.pop(0)
        return []


def _make_soundsensor_component(**param_overrides):
    """Create a SoundSensorComponent inside a minimal Experiment and Routine."""
    exp = Experiment()
    rt = exp.addRoutine("trial")
    exp.flow.addRoutine(rt, 0)
    comp = SoundSensorComponent(
        exp=exp,
        parentName="trial",
        name="soundSensor",
        startVal=0.0,
        stopVal=2.0,
        forceEndRoutine=False,
    )
    for key, val in param_overrides.items():
        comp.params[key].val = val
    rt.addComponent(comp)
    return comp, exp


def _render_sections(comp):
    """Render routine start, frame, and routine end Python snippets and check syntax."""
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
    sections = _render_sections(comp)
    sensor = _FakeSoundSensor(frames_responses)
    this_exp = _FakeExp()
    ns = {
        "soundSensor": sensor,
        "thisExp": this_exp,
        "win": _FakeWindow(),
        "routineTimer": object(),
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
    return sensor, this_exp, ns, sections


def test_store_first_checks_times_not_buttons():
    """store='first' frame code must check soundSensor.times rather than soundSensor.buttons."""
    comp, exp = _make_soundsensor_component(store="first")
    sections = _render_sections(comp)

    assert "soundSensor.buttons" not in sections["frame"]
    assert "if soundSensor.times in (None, []):" in sections["frame"]
    ast.parse(exp.writeScript(target="PsychoPy"))


def test_store_first_preserves_first_response_across_subsequent_responses():
    """store='first' must keep the first response timestamp and correctness score."""
    comp, _ = _make_soundsensor_component(
        store="first",
        storeCorrect=True,
        correctAns="True",
    )
    first_resp = SimpleNamespace(t=0.25, value=True)
    second_resp = SimpleNamespace(t=0.60, value=False)
    third_resp = SimpleNamespace(t=0.90, value=False)

    sensor, this_exp, _, _ = _run_simulated_trial(
        comp,
        [[first_resp, second_resp], [third_resp]],
    )

    assert sensor.times == 0.25
    assert sensor.corr == 1
    assert this_exp.data["soundSensor.times"] == 0.25
    assert this_exp.data["soundSensor.corr"] == 1


def test_store_first_and_force_end_handle_zero_timestamp():
    """A first response at t=0.0 must not be overwritten and must trigger forceEndRoutine."""
    comp, _ = _make_soundsensor_component(
        store="first",
        forceEndRoutine=True,
    )
    zero_resp = SimpleNamespace(t=0.0, value=True)
    later_resp = SimpleNamespace(t=0.50, value=True)

    sensor, this_exp, ns, _ = _run_simulated_trial(
        comp,
        [[zero_resp, later_resp]],
    )

    assert sensor.times == 0.0
    assert this_exp.data["soundSensor.times"] == 0.0
    assert ns["continueRoutine"] is False


def test_store_last_and_all_record_expected_times():
    """store='last' and store='all' must continue storing last or all timestamps."""
    first_resp = SimpleNamespace(t=0.25, value=True)
    second_resp = SimpleNamespace(t=0.60, value=True)

    comp_last, _ = _make_soundsensor_component(store="last")
    sensor_last, exp_last, _, _ = _run_simulated_trial(
        comp_last,
        [[first_resp], [second_resp]],
    )
    assert sensor_last.times == 0.60
    assert exp_last.data["soundSensor.times"] == 0.60

    comp_all, _ = _make_soundsensor_component(store="all")
    sensor_all, exp_all, _, _ = _run_simulated_trial(
        comp_all,
        [[first_resp], [second_resp]],
    )
    assert sensor_all.times == [0.25, 0.60]
    assert exp_all.data["soundSensor.times"] == [0.25, 0.60]
