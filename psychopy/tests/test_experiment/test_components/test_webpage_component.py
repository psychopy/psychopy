"""Regression tests for WebPageComponent data initialization and routine resets."""

import ast
from types import SimpleNamespace

import pytest

from psychopy import constants
from psychopy.experiment import Experiment
from psychopy.experiment.components.webPage import WebPageComponent
from psychopy.experiment.exports import IndentingBuffer


class _FakeWindow:
    units = "height"

    def timeOnFlip(self, obj, attr):
        setattr(obj, attr, 0.0)


class _FakeExp:
    def __init__(self):
        self.records = []

    def addData(self, name, value):
        self.records.append((name, value))

    def timestampOnFlip(self, win, name):
        self.records.append((name, 0.0))


class _FakeWebPageStim:
    """Minimal stand-in for visual.WebPageStim (which does not pre-define .data)."""

    def __init__(self, *args, **kwargs):
        self.status = constants.NOT_STARTED
        self.autoDraw = False
        self._messages = []

    def setAutoDraw(self, value):
        self.autoDraw = value

    def getMessages(self, clear=True):
        msgs = list(self._messages)
        if clear:
            self._messages.clear()
        return msgs


def _make_webpage_component(**param_overrides):
    """Create a WebPageComponent inside a minimal Experiment and Routine."""
    exp = Experiment()
    rt = exp.addRoutine("trial")
    exp.flow.addRoutine(rt, 0)
    comp = WebPageComponent(
        exp=exp,
        parentName="trial",
        name="webpage",
        startVal=0.0,
        stopVal=2.0,
    )
    for key, val in param_overrides.items():
        comp.params[key].val = val
    rt.addComponent(comp)
    return comp, exp


def _render_sections(comp):
    """Render init, routine start, frame, and routine end Python snippets."""
    sections = {}
    for key, writer in (
        ("init", comp.writeInitCode),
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


def _run_two_trials(comp, trial1_messages, trial2_messages):
    """Execute generated init once, followed by two full routine iterations."""
    sections = _render_sections(comp)
    this_exp = _FakeExp()
    ns = {
        "win": _FakeWindow(),
        "visual": SimpleNamespace(WebPageStim=_FakeWebPageStim),
        "thisExp": this_exp,
        "NOT_STARTED": constants.NOT_STARTED,
        "STARTED": constants.STARTED,
        "FINISHED": constants.FINISHED,
        "frameTolerance": 0.001,
    }
    exec(sections["init"], ns)
    stim = ns["webpage"]

    logged_data = []
    for trial_msgs in (trial1_messages, trial2_messages):
        stim.status = constants.NOT_STARTED
        ns["continueRoutine"] = True
        exec(sections["start"], ns)

        stim._messages = list(trial_msgs)
        ns["frameN"] = 0
        ns["t"] = 0.0
        ns["tThisFlip"] = 0.0
        ns["tThisFlipGlobal"] = 0.0
        exec(sections["frame"], ns)

        before_len = len(this_exp.records)
        exec(sections["end"], ns)
        trial_records = dict(this_exp.records[before_len:])
        logged_data.append(trial_records.get("webpage.data", "<NOT_LOGGED>"))
    return logged_data


def test_init_and_routine_start_emit_data_attribute_for_all():
    """saveData='all' must initialize and reset webpage.data to an empty list."""
    comp, exp = _make_webpage_component(saveData="all")
    sections = _render_sections(comp)

    assert "webpage.data = []" in sections["init"]
    assert "webpage.data = []" in sections["start"]
    ast.parse(exp.writeScript(target="PsychoPy"))


@pytest.mark.parametrize("save_mode", ["first", "last"])
def test_init_and_routine_start_emit_data_attribute_for_first_and_last(save_mode):
    """saveData='first'/'last' must initialize and reset webpage.data to None."""
    comp, exp = _make_webpage_component(saveData=save_mode)
    sections = _render_sections(comp)

    assert "webpage.data = None" in sections["init"]
    assert "webpage.data = None" in sections["start"]
    ast.parse(exp.writeScript(target="PsychoPy"))


def test_init_and_routine_start_omit_data_attribute_for_none():
    """saveData='none' must not initialize or log webpage.data."""
    comp, _ = _make_webpage_component(saveData="none")
    sections = _render_sections(comp)

    assert "webpage.data =" not in sections["init"]
    assert "webpage.data =" not in sections["start"]
    logged = _run_two_trials(comp, [{"data": {"q": 1}}], [{"data": {"q": 2}}])
    assert logged == ["<NOT_LOGGED>", "<NOT_LOGGED>"]


def test_runtime_save_data_all_resets_between_trials():
    """saveData='all' must append messages per trial without leaking across repeats."""
    comp, _ = _make_webpage_component(saveData="all")
    logged = _run_two_trials(
        comp,
        [{"data": {"a": 1}}, {"data": {"a": 2}}],
        [{"data": {"a": 3}}],
    )
    assert logged == [[{"a": 1}, {"a": 2}], [{"a": 3}]]


def test_runtime_save_data_first_captures_first_message_each_trial():
    """saveData='first' must capture the first message of each trial independently."""
    comp, _ = _make_webpage_component(saveData="first")
    logged = _run_two_trials(
        comp,
        [{"data": {"a": 1}}, {"data": {"a": 2}}],
        [{"data": {"a": 3}}, {"data": {"a": 4}}],
    )
    assert logged == [{"a": 1}, {"a": 3}]


def test_runtime_save_data_last_resets_when_subsequent_trial_has_no_messages():
    """saveData='last' must log None (not prior trial data) when a trial receives no data."""
    comp, _ = _make_webpage_component(saveData="last")
    logged = _run_two_trials(
        comp,
        [{"data": {"a": 1}}, {"data": {"a": 2}}],
        [],
    )
    assert logged == [{"a": 2}, None]
