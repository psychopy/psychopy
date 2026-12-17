"""Regression tests for SliderComponent storeHistory data-saving behavior."""

import ast

from psychopy import experiment
from psychopy.experiment.components.slider import SliderComponent
from psychopy.experiment.exports import IndentingBuffer
from psychopy.experiment.loops import TrialHandler


def _make_slider_experiment(store_rating, store_rating_time, store_history, with_loop=False):
    """Build a minimal Experiment containing a single SliderComponent."""
    exp = experiment.Experiment()
    rt = experiment.routines.Routine(name="trial", exp=exp)
    exp.addRoutine("trial", rt)
    comp = SliderComponent(
        exp=exp,
        parentName="trial",
        name="slider",
        storeRating=store_rating,
        storeRatingTime=store_rating_time,
        storeHistory=store_history,
    )
    rt.addComponent(comp)
    exp.flow.addRoutine(rt, 0)
    if with_loop:
        exp.flow.addLoop(TrialHandler(exp=exp, name="trials"), 0, 1)
    return exp, comp


def _write_routine_end(comp, target):
    """Render routine-end code for a single component with scriptTarget isolated."""
    prev_target = experiment.utils.scriptTarget
    experiment.utils.scriptTarget = target
    try:
        buff = IndentingBuffer(target=target)
        if target == "PsychoJS":
            comp.writeRoutineEndCodeJS(buff)
        else:
            comp.writeRoutineEndCode(buff)
        return buff.getvalue()
    finally:
        experiment.utils.scriptTarget = prev_target


def _write_experiment_script(exp, target):
    """Compile a full experiment script while preserving global scriptTarget."""
    prev_target = experiment.utils.scriptTarget
    try:
        return exp.writeScript(target=target)
    finally:
        experiment.utils.scriptTarget = prev_target


def test_slider_store_history_only_python():
    """Enabling only storeHistory must still emit slider.history in Python code."""
    exp, comp = _make_slider_experiment(
        store_rating=False,
        store_rating_time=False,
        store_history=True,
        with_loop=False,
    )

    py_end = _write_routine_end(comp, "PsychoPy")

    assert "thisExp.addData('slider.history', slider.getHistory())" in py_end
    assert "slider.response" not in py_end
    assert "slider.rt" not in py_end

    full_script = _write_experiment_script(exp, "PsychoPy")
    ast.parse(full_script)
    assert "thisExp.addData('slider.history', slider.getHistory())" in full_script
    assert "slider.response" not in full_script
    assert "slider.rt" not in full_script


def test_slider_store_history_only_python_in_loop():
    """Inside a TrialHandler loop, storeHistory-only should record on the loop handler."""
    exp, _ = _make_slider_experiment(
        store_rating=False,
        store_rating_time=False,
        store_history=True,
        with_loop=True,
    )

    full_script = _write_experiment_script(exp, "PsychoPy")
    ast.parse(full_script)
    assert "trials.addData('slider.history', slider.getHistory())" in full_script
    assert "slider.response" not in full_script
    assert "slider.rt" not in full_script


def test_slider_store_history_only_js():
    """Enabling only storeHistory must still emit slider.history in PsychoJS code."""
    exp, comp = _make_slider_experiment(
        store_rating=False,
        store_rating_time=False,
        store_history=True,
        with_loop=False,
    )

    js_end = _write_routine_end(comp, "PsychoJS")

    assert "psychoJS.experiment.addData('slider.history', slider.getHistory());" in js_end
    assert "slider.response" not in js_end
    assert "slider.rt" not in js_end

    full_js = _write_experiment_script(exp, "PsychoJS")
    assert "psychoJS.experiment.addData('slider.history', slider.getHistory());" in full_js
    assert "slider.response" not in full_js
    assert "slider.rt" not in full_js


def test_slider_all_store_flags_false_emits_no_slider_data():
    """Disabling storeRating, storeRatingTime, and storeHistory emits no slider data calls."""
    _, comp = _make_slider_experiment(
        store_rating=False,
        store_rating_time=False,
        store_history=False,
    )

    assert _write_routine_end(comp, "PsychoPy") == ""
    assert _write_routine_end(comp, "PsychoJS") == ""


def test_slider_all_store_flags_true_emits_all_fields():
    """Enabling all three store flags emits response, rt, and history in Python and JS."""
    _, comp = _make_slider_experiment(
        store_rating=True,
        store_rating_time=True,
        store_history=True,
    )

    py_end = _write_routine_end(comp, "PsychoPy")
    assert "thisExp.addData('slider.response', slider.getRating())" in py_end
    assert "thisExp.addData('slider.rt', slider.getRT())" in py_end
    assert "thisExp.addData('slider.history', slider.getHistory())" in py_end

    js_end = _write_routine_end(comp, "PsychoJS")
    assert "psychoJS.experiment.addData('slider.response', slider.getRating());" in js_end
    assert "psychoJS.experiment.addData('slider.rt', slider.getRT());" in js_end
    assert "psychoJS.experiment.addData('slider.history', slider.getHistory());" in js_end
