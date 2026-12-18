"""Tests for the code CameraComponent's device backend writes for Device Manager."""

import pytest

from psychopy.experiment.components.camera import CameraDeviceBackend
from psychopy.experiment.exports import IndentingBuffer


def _writeDeviceCode(frameRate, frameSize):
    """
    Write the device setup code for a camera with the given stored values.
    """
    device = CameraDeviceBackend({
        'deviceName': "Test Camera",
        'deviceClass': "psychopy.hardware.camera.BaseCameraDevice",
        'device': "Test Camera",
    })
    device.name = "testCam"
    device.params['frameRate'].val = frameRate
    device.params['frameSize'].val = frameSize

    buff = IndentingBuffer(target="PsychoPy")
    device.writeDeviceCode(buff)

    return buff.getvalue()


def _getArg(code, name):
    """
    Get the code written for a keyword argument.
    """
    for line in code.splitlines():
        line = line.strip()
        if line.startswith(f"{name}="):
            return line[len(name) + 1:].rstrip(",")

    raise AssertionError(f"No `{name}` argument in:\n{code}")


# ways Device Manager can store "use the device default"
defaultVals = [None, "", "None", [], [None], (None, None)]


@pytest.mark.parametrize("frameRate", defaultVals)
@pytest.mark.parametrize("frameSize", defaultVals)
def test_default_values_write_none(frameRate, frameSize):
    """
    Default frame rate and resolution should be written as None, never as an
    empty argument (`frameRate=,`) or a list holding no size (`frameSize=[]`).
    """
    code = _writeDeviceCode(frameRate, frameSize)
    # make sure it's valid Python
    compile(code, "<device code>", "exec")
    assert _getArg(code, "frameRate") == "None"
    assert _getArg(code, "frameSize") == "None"


@pytest.mark.parametrize("frameRate, expected", [
    # cameras on macOS report fractional rates, these shouldn't be truncated
    (30.00003000003, "30.00003000003"),
    ("30.00003000003", "30.00003000003"),
    (14.99999250000375, "14.99999250000375"),
    (12.5, "12.5"),
    (30, "30.0"),
    ("30", "30.0"),
])
def test_frame_rate_not_truncated(frameRate, expected):
    """
    Frame rates should reach the device unrounded so they match a mode the
    camera reports.
    """
    code = _writeDeviceCode(frameRate, None)
    compile(code, "<device code>", "exec")
    assert _getArg(code, "frameRate") == expected


@pytest.mark.parametrize("frameSize", [
    [1280, 720],
    (1280, 720),
    "(1280, 720)",
    "[1280, 720]",
])
def test_frame_size_written(frameSize):
    """
    A chosen resolution should be written as its width and height.
    """
    code = _writeDeviceCode(None, frameSize)
    compile(code, "<device code>", "exec")
    assert _getArg(code, "frameSize") in ("[1280, 720]", "(1280, 720)")
