import ast

import pytest

from psychopy.experiment import utils as exp_utils
from psychopy.experiment.components.camera import CameraDeviceBackend
from psychopy.experiment.exports import IndentingBuffer


@pytest.fixture(autouse=True)
def _isolate_script_target(monkeypatch):
    """Ensure Param string formatting targets PsychoPy without leaking state."""
    monkeypatch.setattr(exp_utils, "scriptTarget", "PsychoPy")


def _parse_single_add_device_kwargs(code):
    """Parse generated device-setup code and return literal keyword arguments."""
    tree = ast.parse(code)
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "addDevice"
    ]
    assert len(calls) == 1
    return {kw.arg: ast.literal_eval(kw.value) for kw in calls[0].keywords}


@pytest.mark.parametrize(
    "frame_rate,frame_size,expected_rate,expected_size",
    [
        # Default backend params (None) must emit None, not frameSize=[None].
        (None, None, None, None),
        # Blank strings from UI must emit None, not syntax-breaking frameRate=,.
        ("", "", None, None),
        ("None", "None", None, None),
        # Concrete numeric/tuple values must remain valid Python literals.
        (30, (640, 480), 30, [640, 480]),
        ("30", "(1280, 720)", 30, [1280, 720]),
        (60, [1920, 1080], 60, [1920, 1080]),
    ],
)
def test_camera_backend_write_device_code_formats_inits(
    frame_rate, frame_size, expected_rate, expected_size
):
    """BaseCameraDeviceBackend.writeDeviceCode should emit valid Python via getInitVals."""
    backend = CameraDeviceBackend(profile={"deviceName": "webcam0", "index": 0})
    backend.params["name"].val = "webcam0"
    backend.params["frameRate"].val = frame_rate
    backend.params["frameSize"].val = frame_size

    buff = IndentingBuffer(target="PsychoPy")
    backend.writeDeviceCode(buff)
    code = buff.getvalue()

    kwargs = _parse_single_add_device_kwargs(code)
    assert kwargs["deviceName"] == "webcam0"
    assert kwargs["index"] == 0
    assert kwargs["frameRate"] == expected_rate
    assert kwargs["frameSize"] == expected_size


def test_camera_backend_default_params_write_valid_device_code():
    """Unmodified default CameraDeviceBackend emits None for both frameRate and frameSize."""
    backend = CameraDeviceBackend(profile={"deviceName": "defaultCam"})
    backend.params["name"].val = "defaultCam"

    buff = IndentingBuffer(target="PsychoPy")
    backend.writeDeviceCode(buff)

    kwargs = _parse_single_add_device_kwargs(buff.getvalue())
    assert kwargs["deviceName"] == "defaultCam"
    assert kwargs["frameRate"] is None
    assert kwargs["frameSize"] is None
