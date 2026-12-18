"""Tests for the code CameraComponent and its Device Manager backend write."""

import pytest

from psychopy import experiment
from psychopy.experiment.components.camera import (
    CameraComponent, CameraDeviceBackend
)
from psychopy.experiment.components.microphone import MicrophoneComponent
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


def _compileWith(audioLib, comps):
    """
    Compile an experiment with one Routine holding the given Components.
    """
    exp = experiment.Experiment()
    exp.settings.params['Audio lib'].val = audioLib
    rt = exp.addRoutine(routineName="trial")
    exp.flow.addRoutine(rt, 0)
    for cls in comps:
        rt.append(cls(exp=exp, parentName="trial", name=cls.__name__.lower()))

    return exp.writeScript(target="PsychoPy")


backendLine = "hardware.microphone.MicrophoneDevice.backend = "


@pytest.mark.parametrize("audioLib, expected", [
    ("sounddevice", "'sounddevice'"),
    ("ptb", "'ptb'"),
    ("use prefs", "prefs.hardware['audioLib']"),
])
def test_audio_lib_setting_applies_to_camera(audioLib, expected):
    """
    The camera records from a microphone, so an experiment with only a Camera
    Component should still set the microphone backend from "Audio lib".
    """
    script = _compileWith(audioLib, [CameraComponent])
    assert f"{backendLine}{expected}\n" in script
    # the backend must be set before the devices are made
    assert script.index(backendLine) < script.index("def setupDevices(")


def test_audio_lib_set_once_with_microphone():
    """
    An experiment with a Camera and a Microphone Component should only set the
    microphone backend once.
    """
    script = _compileWith("sounddevice", [CameraComponent, MicrophoneComponent])
    assert script.count(backendLine) == 1
