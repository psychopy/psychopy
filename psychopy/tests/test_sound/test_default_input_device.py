"""Tests for choosing the system's default microphone when no device is given.

These run without audio hardware: `sounddevice` is stood in for by a module
which lists made-up devices, and microphones are chosen from made-up lists.
"""
import sys
import types

import pytest

import psychopy.sound.audiodevice as audiodevice
from psychopy.hardware.microphone._base import BaseMicrophoneDevice
from psychopy.sound.audiodevice import AudioDeviceInfo, getDefaultInputDevice


def _fakeSoundDevice(devices, hostAPIs, defaultInput):
    """Make a stand-in for the `sounddevice` module.

    Parameters
    ----------
    devices : list of tuple
        (name, host API index, input channels) of each device.
    hostAPIs : list of tuple
        (name, default input device index) of each host API.
    defaultInput : int or None
        Index of the overall default input device, as `sd.default.device[0]`,
        or None for there to be none (`query_devices(kind='input')` raises
        then, as `sounddevice` does).
    """
    sd = types.ModuleType("sounddevice")
    sd.default = types.SimpleNamespace(device=[defaultInput, 0])

    def query_devices(device=None, kind=None):
        if kind == 'input':
            if defaultInput is None or defaultInput < 0:
                raise RuntimeError("Error querying device -1")
            device = defaultInput
        name, hostapi, inputs = devices[device]
        return {
            'index': device, 'name': name, 'hostapi': hostapi,
            'max_input_channels': inputs,
        }

    def query_hostapis(index=None):
        apis = [
            {'name': name, 'default_input_device': default}
            for name, default in hostAPIs
        ]
        return apis if index is None else apis[index]

    sd.query_devices = query_devices
    sd.query_hostapis = query_hostapis

    return sd


@pytest.fixture
def useSoundDevice(monkeypatch):
    """Install a stand-in `sounddevice`, on a given platform."""
    def install(sd, platform='darwin', hostAPI=None):
        monkeypatch.setitem(sys.modules, 'sounddevice', sd)
        monkeypatch.setattr(sys, 'platform', platform)
        monkeypatch.setattr(audiodevice, 'getSoundDeviceHostAPI', lambda: hostAPI)
    return install


def test_defaultInputIsTheSystemDefault(useSoundDevice):
    # the default isn't the first input device listed
    useSoundDevice(_fakeSoundDevice(
        devices=[
            ("Microsoft Teams Audio", 0, 2),
            ("MacBook Pro Microphone", 0, 1),
        ],
        hostAPIs=[("Core Audio", 1)],
        defaultInput=1,
    ))
    assert getDefaultInputDevice() == ("MacBook Pro Microphone", "Core Audio")


def test_defaultInputOfTheBackendsHostAPI(useSoundDevice):
    # on Windows the overall default is MME's, with its name cut short, so the
    # default of the host API the backends use (WASAPI) is taken instead
    useSoundDevice(
        _fakeSoundDevice(
            devices=[
                ("Microphone (Realtek High Defini", 0, 2),
                ("Microphone (Realtek High Definition Audio)", 1, 2),
            ],
            hostAPIs=[("MME", 0), ("Windows WASAPI", 1)],
            defaultInput=0,
        ),
        platform='win32', hostAPI=1,
    )
    assert getDefaultInputDevice() == (
        "Microphone (Realtek High Definition Audio)", "Windows WASAPI")


def test_defaultInputAvoidsLastResortHostAPI(useSoundDevice):
    # on Linux, a default from PulseAudio gives way to another host API's
    useSoundDevice(
        _fakeSoundDevice(
            devices=[("pulse", 0, 32), ("default", 1, 32)],
            hostAPIs=[("PulseAudio", 0), ("ALSA", 1)],
            defaultInput=0,
        ),
        platform='linux',
    )
    assert getDefaultInputDevice() == ("default", "ALSA")


def test_noDefaultInput(useSoundDevice):
    useSoundDevice(_fakeSoundDevice(
        devices=[("Speakers", 0, 0)],
        hostAPIs=[("Core Audio", -1)],
        defaultInput=-1,
    ))
    assert getDefaultInputDevice() is None


def test_noDefaultInputWithoutSoundDevice(monkeypatch):
    # importing a module set to None in sys.modules raises ImportError
    monkeypatch.setitem(sys.modules, 'sounddevice', None)
    assert getDefaultInputDevice() is None


def _devices(*specs):
    return [
        AudioDeviceInfo(
            deviceIndex=i, deviceName=name, hostAPIName=api, inputChannels=2)
        for i, (name, api) in enumerate(specs)
    ]


def test_chooseDefaultDeviceNotFirst(monkeypatch):
    devices = _devices(
        ("Microsoft Teams Audio", "Core Audio"),
        ("MacBook Pro Microphone", "Core Audio"),
    )
    monkeypatch.setattr(
        audiodevice, 'getDefaultInputDevice',
        lambda: ("MacBook Pro Microphone", "Core Audio"))
    assert BaseMicrophoneDevice.chooseDefaultDevice(devices) is devices[1]


def test_chooseDefaultDevicePrefersItsHostAPI(monkeypatch):
    # the same device is listed once for each host API
    devices = _devices(
        ("Microphone", "MME"),
        ("Microphone", "Windows WASAPI"),
    )
    monkeypatch.setattr(
        audiodevice, 'getDefaultInputDevice',
        lambda: ("Microphone", "Windows WASAPI"))
    assert BaseMicrophoneDevice.chooseDefaultDevice(devices) is devices[1]


def test_chooseDefaultDeviceWithNameCutShort(monkeypatch):
    devices = _devices(
        ("Line In (Realtek High Definition Audio)", "Windows WASAPI"),
        ("Microphone (Realtek High Definition Audio)", "Windows WASAPI"),
    )
    monkeypatch.setattr(
        audiodevice, 'getDefaultInputDevice',
        lambda: ("Microphone (Realtek High Defini", "MME"))
    assert BaseMicrophoneDevice.chooseDefaultDevice(devices) is devices[1]


@pytest.mark.parametrize("default", [None, ("USB Microphone", "Core Audio")])
def test_chooseDefaultDeviceFallsBackToFirst(monkeypatch, default):
    # with no default, or one which isn't among the devices, use the first
    devices = _devices(
        ("Microsoft Teams Audio", "Core Audio"),
        ("MacBook Pro Microphone", "Core Audio"),
    )
    monkeypatch.setattr(audiodevice, 'getDefaultInputDevice', lambda: default)
    assert BaseMicrophoneDevice.chooseDefaultDevice(devices) is devices[0]
