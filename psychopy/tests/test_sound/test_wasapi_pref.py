"""Tests that every audio backend follows the `audioWASAPIOnly` preference.

On Windows, each audio device is listed once per host API, and by default only
WASAPI ones are used. Microphones, speakers and the lookup of the system's
default device must all agree on that, so they all read the one preference.
These run without audio hardware: the device lists are stood in for.
"""
import sys
import types

import pytest

from psychopy import prefs
from psychopy.hardware.microphone import microphone_psychtoolbox
from psychopy.hardware.speaker.speaker_psychtoolbox import PsychtoolboxSpeakerDevice
from psychopy.sound.audiodevice import getSoundDeviceHostAPI
from psychopy.tools import systemtools
from psychopy.tools.systemtools import isWASAPIOnly

PTB_WASAPI = 13  # psychtoolbox's device type for WASAPI


@pytest.fixture
def wasapiPref(monkeypatch):
    """Set the platform and the `audioWASAPIOnly` preference (None to leave
    it out of the preferences altogether)."""
    def setPref(value, platform='win32'):
        monkeypatch.setattr(sys, 'platform', platform)
        if value is None:
            monkeypatch.delitem(prefs.hardware, 'audioWASAPIOnly', raising=False)
        else:
            monkeypatch.setitem(prefs.hardware, 'audioWASAPIOnly', value)
    return setPref


@pytest.mark.parametrize("platform, value, expected", [
    ('win32', True, True),
    ('win32', False, False),
    ('win32', None, True),  # the preference's default
    ('darwin', True, False),  # no WASAPI other than on Windows
    ('linux', True, False),
])
def test_isWASAPIOnly(wasapiPref, platform, value, expected):
    wasapiPref(value, platform)
    assert isWASAPIOnly() is expected


# --- The psychtoolbox device lists ---

@pytest.fixture
def ptbDeviceTypes(monkeypatch):
    """Stand in for psychtoolbox's device list, noting the device type each
    call asks for."""
    asked = []

    def get_devices(device_type=None):
        asked.append(device_type)
        return []

    fakeAudio = types.SimpleNamespace(get_devices=get_devices)
    monkeypatch.setattr(systemtools, 'importPsychtoolbox', lambda name: fakeAudio)
    monkeypatch.setattr(microphone_psychtoolbox, 'audio', fakeAudio, raising=False)

    return asked


LISTINGS = {
    "microphones": lambda: microphone_psychtoolbox.PsychtoolboxMicrophoneDevice.getDevices(),
    "speakers": lambda: PsychtoolboxSpeakerDevice._getDevicesPsychtoolbox(),
    "systemtools": lambda: systemtools.getAudioDevices(),
}


@pytest.mark.parametrize("listing", LISTINGS)
@pytest.mark.parametrize("value, expected", [
    (True, PTB_WASAPI), (False, None), (None, PTB_WASAPI)])
def test_psychtoolbox_lists_follow_pref(wasapiPref, ptbDeviceTypes, listing, value, expected):
    wasapiPref(value)
    LISTINGS[listing]()
    assert ptbDeviceTypes == [expected]


@pytest.mark.parametrize("listing", LISTINGS)
def test_psychtoolbox_lists_all_devices_off_windows(wasapiPref, ptbDeviceTypes, listing):
    wasapiPref(True, platform='darwin')
    LISTINGS[listing]()
    assert ptbDeviceTypes == [None]


# --- The sounddevice host API (also used to look up the default device) ---

@pytest.mark.parametrize("value, expected", [(True, 1), (False, None), (None, 1)])
def test_sounddevice_host_api_follows_pref(monkeypatch, wasapiPref, value, expected):
    fakeSD = types.ModuleType("sounddevice")
    fakeSD.query_hostapis = lambda: [{'name': "MME"}, {'name': "Windows WASAPI"}]
    monkeypatch.setitem(sys.modules, 'sounddevice', fakeSD)
    wasapiPref(value)

    assert getSoundDeviceHostAPI() == expected
