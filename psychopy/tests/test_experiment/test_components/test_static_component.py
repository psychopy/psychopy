"""Regression tests for StaticComponent parameter updates and custom code generation."""

import ast

from psychopy import experiment
from psychopy.experiment.components.static import StaticComponent
from psychopy.experiment.components.text import TextComponent
from psychopy.experiment.exports import IndentingBuffer


def _make_static_experiment(code="", with_text_comp=True):
    """Build a minimal Experiment containing a StaticComponent and optional TextComponent."""
    exp = experiment.Experiment()
    rt = experiment.routines.Routine(name="trial", exp=exp)
    exp.addRoutine("trial", rt)
    exp.flow.addRoutine(rt, 0)

    if with_text_comp:
        text_comp = TextComponent(
            exp=exp,
            parentName="trial",
            name="activeText",
            text="updated text",
            color="red",
        )
        text_comp.params["text"].updates = "set during: trial.ISI"
        rt.addComponent(text_comp)

    static_comp = StaticComponent(exp=exp, parentName="trial", name="ISI", code=code)
    rt.addComponent(static_comp)
    return exp, static_comp


def _compile_script(exp, target):
    """Compile an experiment for target while restoring global scriptTarget."""
    prev_target = experiment.utils.scriptTarget
    try:
        return exp.writeScript(target=target)
    finally:
        experiment.utils.scriptTarget = prev_target


def _render_param_updates(comp, target):
    """Render StaticComponent.writeParamUpdates with scriptTarget isolated."""
    prev_target = experiment.utils.scriptTarget
    experiment.utils.scriptTarget = target
    try:
        buff = IndentingBuffer(target=target)
        comp.writeParamUpdates(buff, target=target)
        return buff.getvalue()
    finally:
        experiment.utils.scriptTarget = prev_target


def test_missing_component_does_not_abort_remaining_updates_python():
    """A missing component in updatesList must be skipped rather than dropping later updates."""
    exp, static_comp = _make_static_experiment(code="customAfterSkip = 1", with_text_comp=True)
    static_comp.addComponentUpdate("trial", "deletedComp", "text")
    static_comp.addComponentUpdate("trial", "activeText", "text")

    py_updates = _render_param_updates(static_comp, "PsychoPy")
    assert "activeText.setText('updated text'" in py_updates
    assert "# Component updates done" in py_updates
    assert "customAfterSkip = 1" in py_updates

    full_py = _compile_script(exp, "PsychoPy")
    ast.parse(full_py)
    assert "activeText.setText('updated text'" in full_py
    assert "customAfterSkip = 1" in full_py


def test_missing_component_does_not_abort_remaining_updates_js():
    """A missing component in updatesList must be skipped cleanly in PsychoJS updates."""
    exp, static_comp = _make_static_experiment(code="customAfterSkip = 1", with_text_comp=True)
    static_comp.addComponentUpdate("trial", "deletedComp", "text")
    static_comp.addComponentUpdate("trial", "activeText", "text")

    js_updates = _render_param_updates(static_comp, "PsychoJS")
    assert "activeText.setText('updated text')" in js_updates
    assert "// Component updates done" in js_updates
    assert "customAfterSkip = 1" in js_updates

    full_js = _compile_script(exp, "PsychoJS")
    assert "activeText.setText('updated text')" in full_js
    assert "customAfterSkip = 1" in full_js


def test_write_frame_code_js_skips_missing_component_in_stop_block():
    """StaticComponent.writeFrameCodeJS must skip missing components during stop checks."""
    _, static_comp = _make_static_experiment(with_text_comp=True)
    static_comp.addComponentUpdate("trial", "deletedComp", "text")
    static_comp.addComponentUpdate("trial", "activeText", "text")

    prev_target = experiment.utils.scriptTarget
    experiment.utils.scriptTarget = "PsychoJS"
    try:
        buff = IndentingBuffer(target="PsychoJS")
        static_comp.writeFrameCodeJS(buff)
        js_frame = buff.getvalue()
    finally:
        experiment.utils.scriptTarget = prev_target

    assert "activeText.setText('updated text')" in js_frame
    assert "ISI.status = PsychoJS.Status.FINISHED;" in js_frame


def test_custom_code_written_when_updates_list_empty_python():
    """Custom code must be emitted in Python even when updatesList is empty."""
    exp, static_comp = _make_static_experiment(code="customOnly = 1", with_text_comp=False)
    assert static_comp.updatesList == []

    py_updates = _render_param_updates(static_comp, "PsychoPy")
    assert "# Adding custom code for ISI" in py_updates
    assert "customOnly = 1" in py_updates
    assert "# Updating other components" not in py_updates

    full_py = _compile_script(exp, "PsychoPy")
    ast.parse(full_py)
    assert "customOnly = 1" in full_py


def test_custom_code_written_when_updates_list_empty_js():
    """Custom code must be emitted in PsychoJS even when updatesList is empty."""
    exp, static_comp = _make_static_experiment(code="customOnly = 1", with_text_comp=False)
    assert static_comp.updatesList == []

    js_updates = _render_param_updates(static_comp, "PsychoJS")
    assert "// Adding custom code for ISI" in js_updates
    assert "customOnly = 1" in js_updates
    assert "// Updating other components" not in js_updates

    full_js = _compile_script(exp, "PsychoJS")
    assert "customOnly = 1" in full_js


def test_empty_updates_and_empty_code_emits_nothing():
    """With no component updates and no custom code, writeParamUpdates emits nothing."""
    _, static_comp = _make_static_experiment(code="", with_text_comp=False)

    assert _render_param_updates(static_comp, "PsychoPy") == ""
    assert _render_param_updates(static_comp, "PsychoJS") == ""
