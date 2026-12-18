# -*- coding: utf-8 -*-
"""Unit tests for bug fixes in psychopy.experiment.components._base."""

import pytest

from psychopy import prefs
from psychopy.alerts import addAlertHandler, removeAlertHandler
from psychopy.alerts._errorHandler import _BaseErrorHandler
from psychopy.experiment import Experiment
from psychopy.experiment.components._base import BaseComponent, BaseVisualComponent
from psychopy.experiment.exports import IndentingBuffer
from psychopy.experiment.params import Param
from psychopy.experiment import utils as exp_utils
from psychopy.experiment.utils import CodeGenerationException


@pytest.fixture
def alert_handler():
    """Register a temporary alert handler and always remove it after the test."""
    handler = _BaseErrorHandler()
    addAlertHandler(handler)
    try:
        yield handler
    finally:
        removeAlertHandler(handler)


def _make_exp_with_routine(routine_name="trial"):
    exp = Experiment()
    routine = exp.addRoutine(routine_name)
    exp.flow.addRoutine(routine, 0)
    return exp, routine


def test_visual_integrity_check_resolves_default_unit_aliases(alert_handler, monkeypatch):
    """Default Builder unit aliases should resolve so size and pos alerts fire."""
    exp, routine = _make_exp_with_routine()
    exp.settings.params["Units"].val = "height"

    comp = BaseVisualComponent(
        exp,
        parentName="trial",
        name="visStim",
        units="from exp settings",
        size=(4, 0.5),
        pos=(4, 0),
    )
    routine.addComponent(comp)
    comp.integrityCheck()

    codes = {entry.code for entry in alert_handler.alerts}
    assert 2115 in codes
    assert 2155 in codes

    # When experiment settings use 'use prefs', resolve through prefs.general['units'].
    alert_handler.alerts.clear()
    exp.settings.params["Units"].val = "use prefs"
    monkeypatch.setitem(prefs.general, "units", "norm")
    comp.params["size"].val = (2.5, 0.5)
    comp.params["pos"].val = (0, 0)
    comp.integrityCheck()

    codes = {entry.code for entry in alert_handler.alerts}
    assert 2115 in codes

    # Legacy alias names should continue to resolve cleanly.
    alert_handler.alerts.clear()
    exp.settings.params["Units"].val = "use preferences"
    comp.params["units"].val = "use experiment settings"
    comp.integrityCheck()

    codes = {entry.code for entry in alert_handler.alerts}
    assert 2115 in codes


def test_ends_with_routine_uses_stop_time_and_guards_none(monkeypatch):
    """endsWithRoutine should use start + duration and safely handle None values."""
    exp, routine = _make_exp_with_routine()
    early = BaseComponent(
        exp,
        parentName="trial",
        name="earlyComp",
        startType="time (s)",
        startVal="1.0",
        stopType="duration (s)",
        stopVal="2.0",
    )
    late = BaseComponent(
        exp,
        parentName="trial",
        name="lateComp",
        startType="time (s)",
        startVal="2.0",
        stopType="duration (s)",
        stopVal="3.0",
    )
    routine.addComponent(early)
    routine.addComponent(late)

    # Routine maxTime is 5.0 (lateComp runs from 2.0 to 5.0).
    assert late.endsWithRoutine() is True
    assert early.endsWithRoutine() is False

    # A routine timeout at 4.0 cuts off lateComp (stopTime 5.0 >= 4.0).
    routine.settings.params["stopType"].val = "duration (s)"
    routine.settings.params["stopVal"].val = "4.0"
    assert late.endsWithRoutine() is True
    assert early.endsWithRoutine() is False

    # Condition-stopped component (dur is None) should return False cleanly.
    cond_comp = BaseComponent(
        exp,
        parentName="trial",
        name="condComp",
        startType="time (s)",
        startVal="0.0",
        stopType="condition",
        stopVal="isDone",
    )
    routine.addComponent(cond_comp)
    assert cond_comp.endsWithRoutine() is False

    # Condition-stopped routine settings (routineDur is None) should not raise TypeError.
    routine.settings.params["stopType"].val = "condition"
    routine.settings.params["stopVal"].val = "endRoutine"
    assert early.endsWithRoutine() is False
    assert late.endsWithRoutine() is False

    # Guard None returned from routine.getMaxTime()[0].
    monkeypatch.setattr(routine, "getMaxTime", lambda: (None, False))
    assert early.endsWithRoutine() is False

    # Component with no parent routine returns None.
    orphan = BaseComponent(exp, parentName="missing", name="orphanComp")
    assert orphan.endsWithRoutine() is None


def test_write_param_update_js_converts_tuple_literals(monkeypatch):
    """JS parameter updates convert tuple literals while keeping parenthesized expressions."""
    exp, _ = _make_exp_with_routine()
    comp = BaseVisualComponent(exp, parentName="trial", name="stim")

    buff_repeat = IndentingBuffer(target="PsychoJS")
    comp.writeParamUpdate(
        buff_repeat,
        "stim",
        "pos",
        "(0, 0.5)",
        "set every repeat",
        target="PsychoJS",
    )
    assert buff_repeat.getvalue() == "stim.setPos([0, 0.5]);\n"

    buff_frame = IndentingBuffer(target="PsychoJS")
    comp.writeParamUpdate(
        buff_frame,
        "stim",
        "pos",
        (0, 0.5),
        "set every frame",
        target="PsychoJS",
    )
    assert buff_frame.getvalue() == "stim.setPos([0, 0.5], false);\n"

    buff_call = IndentingBuffer(target="PsychoJS")
    comp.writeParamUpdate(
        buff_call,
        "stim",
        "ori",
        Param("rand()", valType="code"),
        "set every repeat",
        target="PsychoJS",
    )
    assert buff_call.getvalue() == "stim.setOri(rand());\n"

    # Parenthesized arithmetic expressions from py2js must stay scalar expressions, not arrays.
    monkeypatch.setattr(exp_utils, "scriptTarget", "PsychoJS")
    buff_expr = IndentingBuffer(target="PsychoJS")
    comp.writeParamUpdate(
        buff_expr,
        "stim",
        "ori",
        Param("t * 5", valType="code"),
        "set every frame",
        target="PsychoJS",
    )
    comp.writeParamUpdate(
        buff_expr,
        "stim",
        "contrast",
        Param("1 - t", valType="code"),
        "set every frame",
        target="PsychoJS",
    )
    comp.writeParamUpdate(
        buff_expr,
        "stim",
        "opacity",
        Param("(a + b) * (c + d)", valType="code"),
        "set every frame",
        target="PsychoJS",
    )
    comp.writeParamUpdate(
        buff_expr,
        "stim",
        "opacity",
        "(a + b) * (c + d)",
        "set every frame",
        target="PsychoJS",
    )
    assert buff_expr.getvalue() == (
        "stim.setOri((t * 5), false);\n"
        "stim.setContrast((1 - t), false);\n"
        "stim.setOpacity(((a + b) * (c + d)), false);\n"
        "stim.setOpacity((a + b) * (c + d), false);\n"
    )


def test_unknown_start_and_stop_type_exceptions_are_formatted():
    """CodeGenerationException messages should interpolate startType, stopType, and name."""
    exp, _ = _make_exp_with_routine()
    comp = BaseComponent(
        exp,
        parentName="trial",
        name="myStim",
        startType="bogusStart",
        startVal="1.5",
        stopType="bogusStop",
        stopVal="2.5",
    )

    with pytest.raises(CodeGenerationException) as py_start_err:
        comp.writeStartTestCode(IndentingBuffer(target="PsychoPy"))
    msg = str(py_start_err.value)
    assert "bogusStart" in msg
    assert "myStim" in msg
    assert "1.5" not in msg
    assert "%(" not in msg

    with pytest.raises(CodeGenerationException) as js_start_err:
        comp.writeStartTestCodeJS(IndentingBuffer(target="PsychoJS"))
    msg = str(js_start_err.value)
    assert "bogusStart" in msg
    assert "myStim" in msg
    assert "1.5" not in msg
    assert "%(" not in msg

    comp.params["startType"].val = "time (s)"

    with pytest.raises(CodeGenerationException) as py_stop_err:
        comp.writeStopTestCode(IndentingBuffer(target="PsychoPy"))
    msg = str(py_stop_err.value)
    assert "time (s)" in msg
    assert "bogusStop" in msg
    assert "%(" not in msg

    with pytest.raises(CodeGenerationException) as js_stop_err:
        comp.writeStopTestCodeJS(IndentingBuffer(target="PsychoJS"))
    msg = str(js_stop_err.value)
    assert "time (s)" in msg
    assert "bogusStop" in msg
    assert "%(" not in msg
