import ast

import pytest

from psychopy import experiment
from psychopy.experiment import utils as exp_utils
from psychopy.experiment.components.sound import SoundComponent
from psychopy.experiment.exports import IndentingBuffer
from psychopy.experiment.routines import Routine
from psychopy.experiment.routines.audioValidator import AudioValidatorRoutine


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


@pytest.mark.parametrize("save_start_stop", [True, False])
def test_routine_start_validation_code_no_duplicate_reset_and_consistent_columns(save_start_stop):
    """Routine-start validation code should reset the timer once and match each-frame columns."""
    exp = experiment.Experiment()
    validator = AudioValidatorRoutine(exp=exp, name="audVal")
    stim = SoundComponent(exp=exp, parentName="trial", name="beepStim")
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
    assert start_code.count("audVal.status = NOT_STARTED") == 1
    assert start_code.count("audVal.resetTimer(clock=globalClock)") == 1

    start_cols = _extract_add_data_columns(start_code)
    frame_cols = _extract_add_data_columns(frame_code)

    if save_start_stop:
        expected_cols = [
            "beepStim.audVal.started",
            "beepStim.audVal.startDelay",
            "beepStim.audVal.stopped",
            "beepStim.audVal.stopDelay",
        ]
        assert start_cols == expected_cols
        assert frame_cols == expected_cols
    else:
        assert start_cols == []
        assert frame_cols == []


def test_audio_validator_forwards_device_label():
    """Passing deviceLabel to AudioValidatorRoutine.__init__ should populate the param."""
    exp = experiment.Experiment()
    rt = AudioValidatorRoutine(exp=exp, name="audVal", deviceLabel="labMic")
    assert rt.params["deviceLabel"].val == "labMic"

    default_rt = AudioValidatorRoutine(exp=exp, name="audValDefault")
    assert default_rt.params["deviceLabel"].val == ""


def test_audio_validator_connected_experiment_compiles_valid_python():
    """An experiment connecting a sound stimulus to AudioValidatorRoutine compiles cleanly."""
    exp = experiment.Experiment()
    validator = AudioValidatorRoutine(exp=exp, name="audVal", deviceLabel="labMic")
    exp.addStandaloneRoutine("audVal", validator)
    exp.flow.addRoutine(validator, 0)

    trial = Routine("trial", exp)
    stim = SoundComponent(exp=exp, parentName="trial", name="beepStim")
    stim.params["saveStartStop"].val = True
    stim.params["validator"].val = "audVal"
    trial.addComponent(stim)
    exp.addRoutine("trial", trial)
    exp.flow.addRoutine(trial, 1)

    script = exp.writeScript(target="PsychoPy")
    ast.parse(script)
    assert script.count("audVal.resetTimer(") == 1
    assert "thisExp.addData('beepStim.audVal.startDelay', None)" in script
    assert "thisExp.addData('beepStim.audVal.stopDelay', None)" in script
