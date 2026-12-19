"""Regression tests for PolygonComponent PsychoJS shape initialization."""

import ast

import pytest

from psychopy import experiment
from psychopy.experiment.components.polygon import PolygonComponent
from psychopy.experiment.exports import IndentingBuffer


def _make_polygon_experiment(shape, n_vertices=5, vertices=""):
    """Build a minimal Experiment containing a single PolygonComponent."""
    exp = experiment.Experiment()
    rt = experiment.routines.Routine(name="trial", exp=exp)
    exp.addRoutine("trial", rt)
    comp = PolygonComponent(
        exp=exp,
        parentName="trial",
        name="poly",
        shape=shape,
        nVertices=n_vertices,
        vertices=vertices,
    )
    rt.addComponent(comp)
    exp.flow.addRoutine(rt, 0)
    return exp, comp


def _render_init(comp, target):
    """Render component init code while preserving global scriptTarget."""
    prev_target = experiment.utils.scriptTarget
    experiment.utils.scriptTarget = target
    try:
        buff = IndentingBuffer(target=target)
        if target == "PsychoJS":
            comp.writeInitCodeJS(buff)
        else:
            comp.writeInitCode(buff)
        return buff.getvalue()
    finally:
        experiment.utils.scriptTarget = prev_target


def _compile_script(exp, target):
    """Compile an experiment for target while preserving global scriptTarget."""
    prev_target = experiment.utils.scriptTarget
    try:
        return exp.writeScript(target=target)
    finally:
        experiment.utils.scriptTarget = prev_target


def test_polygon_js_star7_emits_star7_vertices():
    """Shape 'star7' (the allowedVals entry for Star) must emit vertices: 'star7' in JS."""
    exp, comp = _make_polygon_experiment(shape="star7")

    js_init = _render_init(comp, "PsychoJS")
    assert "vertices: 'star7'" in js_init
    assert "vertices: undefined" not in js_init

    full_js = _compile_script(exp, "PsychoJS")
    assert "vertices: 'star7'" in full_js
    assert "vertices: undefined" not in full_js

    full_py = _compile_script(exp, "PsychoPy")
    ast.parse(full_py)
    assert "vertices='star7'" in full_py


def test_polygon_js_star_alias_emits_star7_vertices():
    """Legacy shape 'star' should continue to emit vertices: 'star7' in JS and Python."""
    exp, comp = _make_polygon_experiment(shape="star")

    js_init = _render_init(comp, "PsychoJS")
    assert "vertices: 'star7'" in js_init
    assert "vertices: undefined" not in js_init

    full_py = _compile_script(exp, "PsychoPy")
    ast.parse(full_py)
    assert "vertices='star7'" in full_py


def test_polygon_js_star7_ignores_stale_custom_vertices():
    """Shape 'star7' must not fall through to the custom vertices branch in PsychoJS."""
    _, comp = _make_polygon_experiment(
        shape="star7",
        vertices="[[0, 0], [0.5, 0], [0, 0.5]]",
    )

    js_init = _render_init(comp, "PsychoJS")
    assert "vertices: 'star7'" in js_init
    assert "[[0, 0], [0.5, 0], [0, 0.5]]" not in js_init


@pytest.mark.parametrize(
    ("shape", "vertices", "expected_js_snippet"),
    [
        ("line", "", "vertices: [[-[0.5, 0.5][0]/2.0, 0], [+[0.5, 0.5][0]/2.0, 0]]"),
        ("triangle", "", "vertices: [[-[0.5, 0.5][0]/2.0, -[0.5, 0.5][1]/2.0]"),
        ("rectangle", "", "new visual.Rect"),
        ("circle", "", "edges: 100"),
        ("cross", "", "vertices: 'cross'"),
        ("star7", "", "vertices: 'star7'"),
        ("arrow", "", "vertices: 'arrow'"),
        ("regular polygon...", "", "edges: 5"),
        (
            "custom polygon...",
            "[[0, 0], [0.5, 0], [0, 0.5]]",
            "vertices: [[0, 0], [0.5, 0], [0, 0.5]]",
        ),
    ],
)
def test_polygon_all_allowed_shapes_emit_expected_js_and_valid_python(
    shape, vertices, expected_js_snippet
):
    """Every allowed shape emits valid Python and expected PsychoJS geometry without undefined."""
    exp, comp = _make_polygon_experiment(shape=shape, n_vertices=5, vertices=vertices)

    js_init = _render_init(comp, "PsychoJS")
    assert expected_js_snippet in js_init
    assert "vertices: undefined" not in js_init

    py_script = _compile_script(exp, "PsychoPy")
    ast.parse(py_script)
