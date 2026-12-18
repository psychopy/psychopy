"""Tests for choosing the system's default microphone or speaker when no
device is given.

These run without audio hardware: `sounddevice` is stood in for by a module
which lists made-up devices, and devices are chosen from made-up lists.
"""
import sys
import types

import pytest

import psychopy.sound.audiodevice as audiodevice
from psychopy.hardware.microphone._base import BaseMicrophoneDevice
from psychopy.sound.audiodevice import (
    AudioDeviceInfo, findDefaultDevice, getDefaultInputDevice,
    getDefaultOutputDevice)


def _fakeSoundDevice(devices, hostAPIs, defaultInput=-1, defaultOutput=-1):
    """Make a stand-in for the `sounddevice` module.

    Parameters
    ----------
    devices : list of tuple
        (name, host API index) of each device.
    hostAPIs : list of tuple
        (name, default input device index, default output device index) of
        each host API.
    defaultInput, defaultOutput : int
        Index of the overall default input / output device, or -1 for there
        to be none (`query_devices(kind=...)` raises then, as `sounddevice`
        does).
    """
    sd = types.ModuleType("sounddevice")
    defaults = {'input': defaultInput, 'output': defaultOutput}

    def query_devices(device=None, kind=None):
        if kind is not None:
            device = defaults[kind]
            if device < 0:
                raise RuntimeError("Error querying device -1")
        name, hostapi = devices[device]
        return {'index': device, 'name': name, 'hostapi': hostapi}

    def query_hostapis(index=None):
        apis = [
            {'name': name, 'default_input_device': defIn,
             'default_output_device': defOut}
            for name, defIn, defOut in hostAPIs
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


# --- Looking up the default device ---

def test_defaultsAreTheSystemDefaults(useSoundDevice):
    # neither default is the first device listed
    useSoundDevice(_fakeSoundDevice(
        devices=[
            ("Microsoft Teams Audio", 0),
            ("MacBook Pro Microphone", 0),
            ("MacBook Pro Speakers", 0),
        ],
        hostAPIs=[("Core Audio", 1, 2)],
        defaultInput=1, defaultOutput=2,
    ))
    assert getDefaultInputDevice() == ("MacBook Pro Microphone", "Core Audio")
    assert getDefaultOutputDevice() == ("MacBook Pro Speakers", "Core Audio")


@pytest.mark.parametrize("lookup, expected", [
    (getDefaultInputDevice, "Microphone (Realtek High Definition Audio)"),
    (getDefaultOutputDevice, "Speakers (Realtek High Definition Audio)"),
])
def test_defaultOfTheBackendsHostAPI(useSoundDevice, lookup, expected):
    # on Windows the overall defaults are MME's, with names cut short, so the
    # defaults of the host API the backends use (WASAPI) are taken instead
    useSoundDevice(
        _fakeSoundDevice(
            devices=[
                ("Microphone (Realtek High Defini", 0),
                ("Speakers (Realtek High Definiti", 0),
                ("Microphone (Realtek High Definition Audio)", 1),
                ("Speakers (Realtek High Definition Audio)", 1),
            ],
            hostAPIs=[("MME", 0, 1), ("Windows WASAPI", 2, 3)],
            defaultInput=0, defaultOutput=1,
        ),
        platform='win32', hostAPI=1,
    )
    assert lookup() == (expected, "Windows WASAPI")


def test_defaultInputAvoidsLastResortHostAPI(useSoundDevice):
    # on Linux, a default from PulseAudio gives way to another host API's
    useSoundDevice(
        _fakeSoundDevice(
            devices=[("pulse", 0), ("default", 1)],
            hostAPIs=[("PulseAudio", 0, 0), ("ALSA", 1, 1)],
            defaultInput=0,
        ),
        platform='linux',
    )
    assert getDefaultInputDevice() == ("default", "ALSA")


@pytest.mark.parametrize("lookup", [getDefaultInputDevice, getDefaultOutputDevice])
def test_noDefault(useSoundDevice, lookup):
    useSoundDevice(_fakeSoundDevice(
        devices=[("Nothing", 0)],
        hostAPIs=[("Core Audio", -1, -1)],
    ))
    assert lookup() is None


@pytest.mark.parametrize("lookup", [getDefaultInputDevice, getDefaultOutputDevice])
def test_noDefaultWithoutSoundDevice(monkeypatch, lookup):
    # importing a module set to None in sys.modules raises ImportError
    monkeypatch.setitem(sys.modules, 'sounddevice', None)
    assert lookup() is None


# --- Finding the default among a backend's devices ---

def test_findDefaultDeviceNotFirst():
    devices = [
        ("Microsoft Teams Audio", "Core Audio"),
        ("MacBook Pro Microphone", "Core Audio"),
    ]
    assert findDefaultDevice(
        devices, ("MacBook Pro Microphone", "Core Audio")) == 1


def test_findDefaultDevicePrefersItsHostAPI():
    # the same device is listed once for each host API
    devices = [("Microphone", "MME"), ("Microphone", "Windows WASAPI")]
    assert findDefaultDevice(devices, ("Microphone", "Windows WASAPI")) == 1


def test_findDefaultDeviceWithoutHostAPI():
    # a backend may not say which host API a device is from
    devices = [("Speaker One", None), ("Speaker Two", None)]
    assert findDefaultDevice(devices, ("Speaker Two", "Core Audio")) == 1


def test_findDefaultDeviceWithNameCutShort():
    devices = [
        ("Line In (Realtek High Definition Audio)", "Windows WASAPI"),
        ("Microphone (Realtek High Definition Audio)", "Windows WASAPI"),
    ]
    assert findDefaultDevice(
        devices, ("Microphone (Realtek High Defini", "MME")) == 1


@pytest.mark.parametrize("default", [None, ("USB Microphone", "Core Audio")])
def test_findDefaultDeviceNotFound(default):
    devices = [("Microsoft Teams Audio", "Core Audio")]
    assert findDefaultDevice(devices, default) is None


# --- Choosing a microphone ---

def _devices(*specs):
    return [
        AudioDeviceInfo(
            deviceIndex=i, deviceName=name, hostAPIName=api, inputChannels=2)
        for i, (name, api) in enumerate(specs)
    ]


def test_chooseDefaultMicrophone(monkeypatch):
    devices = _devices(
        ("Microsoft Teams Audio", "Core Audio"),
        ("MacBook Pro Microphone", "Core Audio"),
    )
    monkeypatch.setattr(
        audiodevice, 'getDefaultInputDevice',
        lambda: ("MacBook Pro Microphone", "Core Audio"))
    assert BaseMicrophoneDevice.chooseDefaultDevice(devices) is devices[1]


@pytest.mark.parametrize("default", [None, ("USB Microphone", "Core Audio")])
def test_chooseDefaultMicrophoneFallsBackToFirst(monkeypatch, default):
    # with no default, or one which isn't among the devices, use the first
    devices = _devices(
        ("Microsoft Teams Audio", "Core Audio"),
        ("MacBook Pro Microphone", "Core Audio"),
    )
    monkeypatch.setattr(audiodevice, 'getDefaultInputDevice', lambda: default)
    assert BaseMicrophoneDevice.chooseDefaultDevice(devices) is devices[0]
