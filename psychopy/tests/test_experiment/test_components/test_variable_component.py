"""Regression tests for VariableComponent code generation."""

import ast

import pytest

from psychopy.experiment import Experiment
from psychopy.experiment.components.variable import VariableComponent
from psychopy.experiment.exports import IndentingBuffer


def _make_variable_component(**param_overrides):
    """Create a VariableComponent inside a minimal Experiment and Routine."""
    exp = Experiment()
    rt = exp.addRoutine("trial")
    exp.flow.addRoutine(rt, 0)
    comp = VariableComponent(exp=exp, parentName="trial", name="var1")
    for key, val in param_overrides.items():
        comp.params[key].val = val
    rt.addComponent(comp)
    return comp, exp


def _render_frame_code(comp):
    """Render VariableComponent.writeFrameCode() and assert valid Python syntax."""
    buff = IndentingBuffer(target="PsychoPy")
    comp.writeFrameCode(buff)
    code = buff.getvalue()
    ast.parse(code)
    return code


def test_save_frame_value_never_skips_container_append():
    """Default saveFrameValue='never' must not append to Container each frame."""
    comp, exp = _make_variable_component(startFrameValue="frameN")
    assert comp.params["saveFrameValue"].val == "never"

    code = _render_frame_code(comp)
    assert "var1 = frameN" in code
    assert "var1Container.append(" not in code

    # Full experiment script compiles cleanly as well.
    ast.parse(exp.writeScript(target="PsychoPy"))


@pytest.mark.parametrize("save_mode", ["first", "last", "all"])
def test_save_frame_value_active_modes_append_to_container(save_mode):
    """Non-'never' saveFrameValue modes must still append frame values."""
    comp, _ = _make_variable_component(
        startFrameValue="frameN",
        saveFrameValue=save_mode,
    )
    code = _render_frame_code(comp)
    assert "var1Container.append(var1)" in code


def test_numeric_stop_val_with_mismatched_duration_types():
    """Numeric stopVal must be stringified when start/stop duration units mismatch."""
    comp, _ = _make_variable_component(
        startFrameValue="frameN",
        startType="frame N",
        startVal=5,
        stopType="duration (s)",
        stopVal=1.5,
    )
    code = _render_frame_code(comp)
    assert "if frameN >= 5 and t <= 1.5:" in code


def test_numeric_stop_val_with_condition_start_and_duration_stop():
    """Numeric stopVal with condition startType and duration stopType must not crash."""
    comp, _ = _make_variable_component(
        startFrameValue="1",
        startType="condition",
        startVal="is_ready",
        stopType="duration (s)",
        stopVal=2.0,
    )
    code = _render_frame_code(comp)
    assert "if bool(is_ready) and t <= 2.0:" in code


def test_blank_start_val_with_frame_n_defaults_to_zero():
    """Blank startVal with startType='frame N' must default to frame 0."""
    comp_dur, _ = _make_variable_component(
        startFrameValue="frameN",
        startType="frame N",
        startVal="",
        stopType="duration (frames)",
        stopVal="10",
    )
    code_dur = _render_frame_code(comp_dur)
    assert "if frameN >= 0 and frameN <= 10.0:" in code_dur

    comp_end, _ = _make_variable_component(
        startFrameValue="frameN",
        startType="frame N",
        startVal="",
        stopType="frame N",
        stopVal="10",
    )
    code_end = _render_frame_code(comp_end)
    assert "if frameN >= 0 and frameN <= 10:" in code_end


def test_stop_type_condition_updates_until_condition_is_true():
    """stopType='condition' must run while stop condition is False and stop when True."""
    comp, _ = _make_variable_component(
        startFrameValue="var1 + 1",
        startType="time (s)",
        startVal="0.0",
        stopType="condition",
        stopVal="stop_now",
    )
    code = _render_frame_code(comp)
    assert "and not bool(stop_now):" in code

    # Execute generated snippet to verify runtime behavior.
    ns = {"var1": 0, "t": 0.5, "stop_now": False}
    exec(code, ns)
    assert ns["var1"] == 1

    ns["stop_now"] = True
    exec(code, ns)
    assert ns["var1"] == 1
