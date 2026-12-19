"""Regression tests for FormComponent routine-end autoDraw code generation."""

import ast

from psychopy import experiment
from psychopy.experiment.components.form import FormComponent
from psychopy.experiment.exports import IndentingBuffer


def test_form_routine_end_uses_correct_autodraw_casing():
    """FormComponent.writeRoutineEndCode must set autoDraw (not lowercase autodraw)."""
    exp = experiment.Experiment()
    comp = FormComponent(exp=exp, parentName="trial", name="surveyForm")

    prev_target = experiment.utils.scriptTarget
    experiment.utils.scriptTarget = "PsychoPy"
    try:
        buff = IndentingBuffer(target="PsychoPy")
        comp.writeRoutineEndCode(buff)
        py_end = buff.getvalue()
    finally:
        experiment.utils.scriptTarget = prev_target

    assert "surveyForm.addDataToExp(thisExp, 'rows')" in py_end
    assert "surveyForm.autoDraw = False" in py_end
    assert "autodraw" not in py_end


def test_form_compiled_python_script_uses_correct_autodraw_casing():
    """Full compiled Python experiment script must parse and set form.autoDraw = False."""
    exp = experiment.Experiment()
    rt = experiment.routines.Routine(name="trial", exp=exp)
    exp.addRoutine("trial", rt)
    comp = FormComponent(exp=exp, parentName="trial", name="form")
    rt.addComponent(comp)
    exp.flow.addRoutine(rt, 0)

    prev_target = experiment.utils.scriptTarget
    try:
        py_script = exp.writeScript(target="PsychoPy")
    finally:
        experiment.utils.scriptTarget = prev_target

    ast.parse(py_script)
    assert "form.autoDraw = False" in py_script
    assert "form.autodraw" not in py_script
