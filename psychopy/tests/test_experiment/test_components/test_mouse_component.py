"""Regression tests for MouseComponent clickable-object and force-end codegen."""

import ast
from types import SimpleNamespace

import pytest

from psychopy import constants
from psychopy.experiment import Experiment
from psychopy.experiment.components.mouse import MouseComponent
from psychopy.experiment.components.variable import VariableComponent
from psychopy.experiment.exports import IndentingBuffer


def _make_mouse_component(**param_overrides):
    """Create a MouseComponent inside a minimal Experiment and Routine."""
    exp = Experiment()
    rt = exp.addRoutine("trial")
    exp.flow.addRoutine(rt, 0)
    comp = MouseComponent(
        exp=exp,
        parentName="trial",
        name="mouse",
        startVal=0.0,
        stopVal=2.0,
    )
    for key, val in param_overrides.items():
        comp.params[key].val = val
    rt.addComponent(comp)
    return comp, rt, exp


@pytest.mark.parametrize("save_state", ["on valid click", "never"])
def test_clickable_objects_python_not_duplicated(save_state):
    """Python clickable code must not duplicate append calls for 'on valid click' or 'never'."""
    comp, _, _ = _make_mouse_component(
        saveMouseState=save_state,
        clickable="[target]",
        saveParamsClickable="name,",
    )
    buff = IndentingBuffer(target="PsychoPy")
    comp._writeClickableObjectsCode(buff)
    code = buff.getvalue()
    ast.parse(code)

    assert code.count("mouse.clicked_name.append(obj.name)") == 1
    assert "if not gotValidClick:" not in code

    # Execute generated snippet and verify a single click records one entry.
    mouse_obj = SimpleNamespace(clicked_name=[])
    target_obj = SimpleNamespace(name="target", contains=lambda m: True)
    env_tools = SimpleNamespace(
        getFromNames=lambda objs, namespace=None: [
            namespace[o] if isinstance(o, str) else o for o in objs
        ]
    )
    ns = {
        "mouse": mouse_obj,
        "target": target_obj,
        "environmenttools": env_tools,
    }
    exec(code, ns)
    assert ns["gotValidClick"] is True
    assert mouse_obj.clicked_name == ["target"]


def test_clickable_objects_python_records_none_when_saving_all_clicks():
    """saveMouseState='on click' must still append None on invalid clicks."""
    comp, _, _ = _make_mouse_component(
        saveMouseState="on click",
        clickable="[target]",
        saveParamsClickable="name,",
    )
    buff = IndentingBuffer(target="PsychoPy")
    comp._writeClickableObjectsCode(buff)
    code = buff.getvalue()
    ast.parse(code)

    assert code.count("mouse.clicked_name.append(obj.name)") == 1
    assert code.count("mouse.clicked_name.append(None)") == 1


@pytest.mark.parametrize("save_state", ["on valid click", "never"])
def test_clickable_objects_js_not_duplicated(save_state):
    """JS clickable code must not duplicate the clickable loop for 'on valid click' or 'never'."""
    comp, _, _ = _make_mouse_component(
        saveMouseState=save_state,
        clickable="[target]",
        saveParamsClickable="name,",
    )
    buff = IndentingBuffer(target="PsychoJS")
    comp._writeClickableObjectsCodeJS(buff)
    code = buff.getvalue()

    assert code.count("gotValidClick = false;") == 1
    assert code.count("mouse.clicked_name.push(obj.name);") == 1
    assert "if (!gotValidClick)" not in code


def test_clickable_objects_js_records_null_when_saving_all_clicks():
    """JS saveMouseState='on click' must push null on invalid clicks once."""
    comp, _, _ = _make_mouse_component(
        saveMouseState="on click",
        clickable="[target]",
        saveParamsClickable="name,",
    )
    buff = IndentingBuffer(target="PsychoJS")
    comp._writeClickableObjectsCodeJS(buff)
    code = buff.getvalue()

    assert code.count("gotValidClick = false;") == 1
    assert code.count("mouse.clicked_name.push(obj.name);") == 1
    assert code.count("mouse.clicked_name.push(null);") == 1


@pytest.mark.parametrize(
    "save_state",
    ["on click", "on valid click", "every frame", "final", "never"],
)
def test_force_end_on_correct_click_emits_corr_check(save_state):
    """forceEndRoutineOnPress='correct click' must emit a mouse.corr guard in all modes."""
    comp, _, exp = _make_mouse_component(
        saveMouseState=save_state,
        forceEndRoutineOnPress="correct click",
        clickable="[target, foil]",
        storeCorrect=True,
        correctAns="[target]",
    )
    buff = IndentingBuffer(target="PsychoPy")
    comp.writeFrameCode(buff)
    code = buff.getvalue()
    ast.parse(code)

    assert "if mouse.corr and mouse.corr[-1]:" in code
    assert "continueRoutine = False  # end routine on response" in code
    ast.parse(exp.writeScript(target="PsychoPy"))


@pytest.mark.parametrize("save_state", ["final", "never"])
def test_force_end_on_correct_click_does_not_end_on_wrong_click(save_state):
    """In 'final'/'never' save modes, a wrong click must not end the routine."""
    comp, _, _ = _make_mouse_component(
        saveMouseState=save_state,
        forceEndRoutineOnPress="correct click",
        clickable="[target, foil]",
        storeCorrect=True,
        correctAns="[target]",
    )
    start_buff = IndentingBuffer(target="PsychoPy")
    comp.writeRoutineStartCode(start_buff)
    frame_buff = IndentingBuffer(target="PsychoPy")
    comp.writeFrameCode(frame_buff)
    start_code = start_buff.getvalue()
    frame_code = frame_buff.getvalue()
    ast.parse(start_code)
    ast.parse(frame_code)

    clicked_obj = [None]

    class _FakeMouse:
        def __init__(self):
            self.status = constants.STARTED
            self.tStartRefresh = 0.0
            self.pressed = [0, 0, 0]
            self.mouseClock = SimpleNamespace(reset=lambda: None, getTime=lambda: 0.1)

        def getPressed(self):
            return list(self.pressed)

    mouse_obj = _FakeMouse()
    target_obj = SimpleNamespace(name="target", contains=lambda m: clicked_obj[0] == "target")
    foil_obj = SimpleNamespace(name="foil", contains=lambda m: clicked_obj[0] == "foil")
    env_tools = SimpleNamespace(
        getFromNames=lambda objs, namespace=None: [
            namespace[o] if isinstance(o, str) else o for o in objs
        ]
    )

    ns = {
        "mouse": mouse_obj,
        "target": target_obj,
        "foil": foil_obj,
        "environmenttools": env_tools,
        "NOT_STARTED": constants.NOT_STARTED,
        "STARTED": constants.STARTED,
        "FINISHED": constants.FINISHED,
        "t": 0.5,
        "tThisFlip": 0.5,
        "tThisFlipGlobal": 0.5,
        "frameN": 1,
        "frameTolerance": 0.001,
        "prevButtonState": [0, 0, 0],
        "continueRoutine": True,
    }
    exec(start_code, ns)

    # First click hits foil (valid but incorrect): routine must continue.
    clicked_obj[0] = "foil"
    mouse_obj.pressed = [1, 0, 0]
    exec(frame_code, ns)
    assert ns["continueRoutine"] is True
    assert mouse_obj.corr == [0]

    # Release button, then click target (correct): routine must end.
    mouse_obj.pressed = [0, 0, 0]
    exec(frame_code, ns)
    clicked_obj[0] = "target"
    mouse_obj.pressed = [1, 0, 0]
    exec(frame_code, ns)
    assert ns["continueRoutine"] is False
    assert mouse_obj.corr == [0, 1]


@pytest.mark.parametrize("save_state", ["final", "never"])
def test_force_end_any_click_emits_trailing_newline(save_state):
    """continueRoutine = False line in 'final'/'never' mode must end with a newline."""
    comp, rt, exp = _make_mouse_component(
        saveMouseState=save_state,
        forceEndRoutineOnPress="any click",
    )
    var_comp = VariableComponent(exp=exp, parentName="trial", name="var1")
    var_comp.params["startFrameValue"].val = "frameN"
    rt.addComponent(var_comp)

    buff = IndentingBuffer(target="PsychoPy")
    comp.writeFrameCode(buff)
    assert buff.getvalue().endswith("\n")

    # Writing a following component into the same buffer must not get commented out.
    var_comp.writeFrameCode(buff)
    combined = buff.getvalue()
    tree = ast.parse(combined)

    assigned_names = [
        target.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
    ]
    assert "var1" in assigned_names
