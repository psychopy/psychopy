"""Regression tests for ResourceManagerComponent checkAll parameter handling."""

from psychopy import experiment
from psychopy.experiment.components.resourceManager import ResourceManagerComponent
from psychopy.experiment.exports import IndentingBuffer


def test_check_all_defaults_to_false_bool():
    """Default checkAll param must be boolean False rather than an empty resources list."""
    exp = experiment.Experiment()
    comp = ResourceManagerComponent(exp=exp, parentName="trial", name="res")

    assert comp.params["checkAll"].val is False
    assert bool(comp.params["checkAll"]) is False


def test_non_empty_resources_does_not_enable_check_all():
    """Passing resources without checkAll=True must keep those resources in JS output."""
    exp = experiment.Experiment()
    comp = ResourceManagerComponent(
        exp=exp,
        parentName="trial",
        name="res",
        resources=["img1.png", "img2.png"],
        stopVal=1.0,
    )

    assert comp.params["checkAll"].val is False

    buff = IndentingBuffer(target="PsychoJS")
    comp.writeFrameCodeJS(buff)
    js_code = buff.getvalue()

    assert "core.ServerManager.ALL_RESOURCES" not in js_code
    assert "prepareResources(['img1.png','img2.png'])" in js_code
    assert "getResourceStatus(['img1.png','img2.png'])" in js_code


def test_check_all_true_uses_all_resources():
    """Explicit checkAll=True should substitute core.ServerManager.ALL_RESOURCES in JS."""
    exp = experiment.Experiment()
    comp = ResourceManagerComponent(
        exp=exp,
        parentName="trial",
        name="res",
        resources=["img1.png"],
        stopVal=1.0,
        checkAll=True,
    )

    assert comp.params["checkAll"].val is True

    buff = IndentingBuffer(target="PsychoJS")
    comp.writeFrameCodeJS(buff)
    js_code = buff.getvalue()

    assert "prepareResources(core.ServerManager.ALL_RESOURCES)" in js_code
    assert "getResourceStatus(core.ServerManager.ALL_RESOURCES)" in js_code
    assert "img1.png" not in js_code


def test_check_all_xml_roundtrip(tmp_path):
    """Saving and reloading .psyexp preserves checkAll=False and checkAll=True."""
    exp = experiment.Experiment()
    rt = experiment.routines.Routine(name="trial", exp=exp)
    exp.addRoutine("trial", rt)
    exp.flow.addRoutine(rt, 0)

    comp_false = ResourceManagerComponent(
        exp=exp,
        parentName="trial",
        name="resFalse",
        resources=["a.png"],
        stopVal=1.0,
        checkAll=False,
    )
    comp_true = ResourceManagerComponent(
        exp=exp,
        parentName="trial",
        name="resTrue",
        resources=["b.png"],
        stopVal=1.0,
        checkAll=True,
    )
    rt.addComponent(comp_false)
    rt.addComponent(comp_true)

    psyexp_path = tmp_path / "rm_checkall.psyexp"
    exp.saveToXML(str(psyexp_path))

    loaded = experiment.Experiment()
    loaded.loadFromXML(str(psyexp_path))
    loaded_false = loaded.routines["trial"].getComponentFromName("resFalse")
    loaded_true = loaded.routines["trial"].getComponentFromName("resTrue")

    assert bool(loaded_false.params["checkAll"]) is False
    assert bool(loaded_true.params["checkAll"]) is True

    buff_false = IndentingBuffer(target="PsychoJS")
    loaded_false.writeFrameCodeJS(buff_false)
    assert "prepareResources(['a.png'])" in buff_false.getvalue()
    assert "core.ServerManager.ALL_RESOURCES" not in buff_false.getvalue()

    buff_true = IndentingBuffer(target="PsychoJS")
    loaded_true.writeFrameCodeJS(buff_true)
    assert "prepareResources(core.ServerManager.ALL_RESOURCES)" in buff_true.getvalue()
