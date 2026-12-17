import ast

import pytest

from psychopy import experiment
from psychopy.experiment import utils as exp_utils
from psychopy.experiment.components.text import TextComponent
from psychopy.experiment.exports import IndentingBuffer
from psychopy.experiment.routines import Routine
from psychopy.experiment.routines.visualValidator import (
    ScreenBufferVisualValidatorBackend,
    VisualValidatorRoutine,
)


@pytest.fixture(autouse=True)
def _isolate_script_target(monkeypatch):
    """Ensure Param string formatting targets PsychoPy without leaking state."""
    monkeypatch.setattr(exp_utils, "scriptTarget", "PsychoPy")


def _extract_add_data_columns(code):
    """Parse generated Python code and return column names passed to thisExp.addData."""
    tree = ast.parse(code)
    columns = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "addData"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            columns.append(node.args[0].value)
    return columns


def test_screen_buffer_backend_multiple_devices_valid_syntax():
    """Writing two screen-buffer light sensor devices must close both addDevice calls."""
    buff = IndentingBuffer(target="PsychoPy")

    for label in ("sensorA", "sensorB"):
        backend = ScreenBufferVisualValidatorBackend(profile={"deviceName": label})
        backend.params["name"].val = label
        backend.writeDeviceCode(buff)

    code = buff.getvalue()
    # Both deviceManager.addDevice(...) calls must be closed so the script parses cleanly.
    tree = ast.parse(code)
    add_device_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "addDevice"
    ]
    assert len(add_device_calls) == 2
    for call, expected_label in zip(add_device_calls, ("sensorA", "sensorB")):
        kw_names = {kw.arg: kw.value for kw in call.keywords}
        assert "deviceName" in kw_names
        assert isinstance(kw_names["deviceName"], ast.Constant)
        assert kw_names["deviceName"].value == expected_label
        assert "win" in kw_names


@pytest.mark.parametrize("save_start_stop", [True, False])
def test_routine_start_validation_code_no_duplicate_reset_and_consistent_columns(save_start_stop):
    """Routine-start validation code should reset the timer once and match each-frame columns."""
    exp = experiment.Experiment()
    validator = VisualValidatorRoutine(exp=exp, name="visVal")
    stim = TextComponent(exp=exp, parentName="trial", name="targetStim")
    stim.params["saveStartStop"].val = save_start_stop
    stim.params["syncScreenRefresh"].val = True

    start_buff = IndentingBuffer(target="PsychoPy")
    validator.writeRoutineStartValidationCode(start_buff, stim)
    start_code = start_buff.getvalue()

    frame_buff = IndentingBuffer(target="PsychoPy")
    validator.writeEachFrameValidationCode(frame_buff, stim)
    frame_code = frame_buff.getvalue()

    # Both snippets must be syntactically valid Python.
    ast.parse(start_code)
    ast.parse(frame_code)

    # Status reset and timer sync must be emitted exactly once, regardless of saveStartStop.
    assert start_code.count("visVal.status = NOT_STARTED") == 1
    assert start_code.count("visVal.resetTimer(clock=globalClock)") == 1

    start_cols = _extract_add_data_columns(start_code)
    frame_cols = _extract_add_data_columns(frame_code)

    if save_start_stop:
        expected_cols = [
            "targetStim.visVal.started",
            "targetStim.visVal.startDelay",
            "targetStim.visVal.stopped",
            "targetStim.visVal.stopDelay",
        ]
        assert start_cols == expected_cols
        assert frame_cols == expected_cols
    else:
        assert start_cols == []
        assert frame_cols == []


def test_visual_validator_forwards_device_label():
    """Passing deviceLabel to VisualValidatorRoutine.__init__ should populate the param."""
    exp = experiment.Experiment()
    rt = VisualValidatorRoutine(exp=exp, name="visVal", deviceLabel="labSensor")
    assert rt.params["deviceLabel"].val == "labSensor"

    default_rt = VisualValidatorRoutine(exp=exp, name="visValDefault")
    assert default_rt.params["deviceLabel"].val == ""


def test_visual_validator_connected_experiment_compiles_valid_python():
    """An experiment connecting a visual stimulus to VisualValidatorRoutine compiles cleanly."""
    exp = experiment.Experiment()
    validator = VisualValidatorRoutine(exp=exp, name="visVal", deviceLabel="labSensor")
    exp.addStandaloneRoutine("visVal", validator)
    exp.flow.addRoutine(validator, 0)

    trial = Routine("trial", exp)
    stim = TextComponent(exp=exp, parentName="trial", name="targetStim")
    stim.params["saveStartStop"].val = True
    stim.params["validator"].val = "visVal"
    trial.addComponent(stim)
    exp.addRoutine("trial", trial)
    exp.flow.addRoutine(trial, 1)

    script = exp.writeScript(target="PsychoPy")
    ast.parse(script)
    assert script.count("visVal.resetTimer(") == 1
    assert "thisExp.addData('targetStim.visVal.startDelay', None)" in script
    assert "thisExp.addData('targetStim.visVal.stopDelay', None)" in script
