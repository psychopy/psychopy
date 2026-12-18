"""Tests for how `SpeakerDevice` finds the device it plays on.

The device lists each backend reports are stood in for, so these run without
any audio hardware. Nothing here opens an audio stream.
"""
import sys
import types

import pytest

from psychopy import prefs
from psychopy.hardware.exceptions import DeviceNotConnectedError
from psychopy.hardware.speaker.speaker_psychtoolbox import \
    PsychtoolboxSpeakerDevice
from psychopy.hardware.speaker.speaker_sounddevice import \
    SoundDeviceSpeakerDevice


# the backends' own device lists, which the tests below otherwise stand in for
_queryDevicesSoundDevice = SoundDeviceSpeakerDevice.queryDevices
_queryDevicesPsychtoolbox = PsychtoolboxSpeakerDevice._getDevicesPsychtoolbox

# the same two devices as each backend would list them
DEVICE_NAMES = ["Speaker One", "Speaker Two"]


def _profiles():
    return [
        {'DeviceIndex': float(i), 'DeviceName': name, 'NrOutputChannels': 2}
        for i, name in enumerate(DEVICE_NAMES)]


@pytest.fixture(autouse=True)
def fakeDevices(monkeypatch):
    monkeypatch.setattr(
        PsychtoolboxSpeakerDevice, "_getDevicesPsychtoolbox",
        staticmethod(_profiles))
    monkeypatch.setattr(
        SoundDeviceSpeakerDevice, "queryDevices", staticmethod(_profiles))


@pytest.mark.parametrize("cls", [
    PsychtoolboxSpeakerDevice, SoundDeviceSpeakerDevice])
@pytest.mark.parametrize("how", ["positional", "index"])
def test_unknown_speaker_raises(cls, how):
    """A name (or index) no device has is an error, rather than playing on
    the speaker from preferences instead without saying so."""
    with pytest.raises(DeviceNotConnectedError):
        if how == "positional":
            cls("No Such Speaker")
        else:
            cls(index="No Such Speaker")


def test_unknown_speaker_name_raises_on_psychtoolbox():
    with pytest.raises(DeviceNotConnectedError):
        PsychtoolboxSpeakerDevice(name="No Such Speaker")


@pytest.mark.parametrize("value, index", [
    ("Speaker Two", 1), ("1", 1), (1, 1)])
def test_known_speaker_found(value, index):
    """A device is found by its name, or by its index as a number or string.
    (Only on sounddevice, since the psychtoolbox speaker opens a stream on the
    device straight away.)"""
    speaker = SoundDeviceSpeakerDevice(value)
    assert speaker.index == index


def test_no_speaker_uses_preferences(monkeypatch):
    """Only when no speaker is asked for at all is the one from preferences
    used."""
    monkeypatch.setitem(prefs.hardware, 'audioDevice', ["Speaker Two"])
    speaker = SoundDeviceSpeakerDevice()
    assert speaker.name == "Speaker Two"


def test_sounddevice_output_device_is_looked_up(monkeypatch):
    """The sounddevice backend checks the speaker's device exists when a sound
    first plays on it, by index or by name."""
    bsd = pytest.importorskip("psychopy.sound.backend_sounddevice")
    monkeypatch.setattr(bsd, "travisCI", False)

    def speaker(index=None, name=None):
        return types.SimpleNamespace(
            index=index, name=name, queryDevices=_profiles)

    assert bsd._getOutputDevice(speaker()) is None  # the system default
    assert bsd._getOutputDevice(speaker(name="Speaker Two")) == 1
    assert bsd._getOutputDevice(speaker(index=1)) == 1
    with pytest.raises(DeviceNotConnectedError):
        bsd._getOutputDevice(speaker(name="No Such Speaker"))
    with pytest.raises(DeviceNotConnectedError):
        bsd._getOutputDevice(speaker(index=9))


# --- Preferring ALSA on Linux ---
#
# PortAudio's PulseAudio host API timestamps audio poorly, where ALSA's
# devices, sound server ones included, don't, so on Linux PulseAudio devices
# come last: they're not chosen by default, or by a name an ALSA device shares.

# (name, host API) as PortAudio would list them, PulseAudio's first
LINUX_DEVICES = [
    ("Default Sink", "PulseAudio"),
    ("hw:1,0", "ALSA"),
    ("alsa_output.analog", "PulseAudio"),
    ("default", "ALSA"),
]


class _FakeSoundDevice:
    """Stands in for `sounddevice`, listing `devices` as (name, host API),
    with the default output device `default` (an index into `devices`). Each
    host API's own default is the first of its devices, or as `apiDefaults`
    gives it (by host API name)."""

    def __init__(self, devices, default, apiDefaults=None):
        self.hostAPIs = list(dict.fromkeys(api for _, api in devices))
        self.devices = [
            {'index': i, 'name': name, 'hostapi': self.hostAPIs.index(api),
             'max_input_channels': 0, 'max_output_channels': 2,
             'default_low_input_latency': 0.01, 'default_high_input_latency': 0.1,
             'default_low_output_latency': 0.01, 'default_high_output_latency': 0.1,
             'default_samplerate': 48000.0}
            for i, (name, api) in enumerate(devices)]
        self.default = default
        self.apiDefaults = {
            api: next((d['index'] for d in self.devices if d['hostapi'] == i), -1)
            for i, api in enumerate(self.hostAPIs)}
        self.apiDefaults.update(apiDefaults or {})

    def query_hostapis(self, index=None):
        apis = [
            {'name': api, 'default_output_device': self.apiDefaults[api]}
            for api in self.hostAPIs]
        return apis if index is None else apis[index]

    def query_devices(self, device=None, kind=None):
        if device is not None:
            return self.devices[device]
        if kind == 'output':
            return self.devices[self.default]
        return self.devices


@pytest.mark.parametrize("platform, expected", [
    ("linux", ["hw:1,0", "default", "Default Sink", "alsa_output.analog"]),
    ("darwin", [name for name, _ in LINUX_DEVICES]),
])
def test_sounddevice_speakers_rank_pulseaudio_last(monkeypatch, platform, expected):
    """On Linux, ALSA speakers come before PulseAudio ones, in the order
    they're listed in otherwise."""
    monkeypatch.setattr("sys.platform", platform)
    monkeypatch.setitem(sys.modules, "sounddevice", _FakeSoundDevice(LINUX_DEVICES, 1))

    names = [dev['DeviceName'] for dev in _queryDevicesSoundDevice()]

    assert names == expected


@pytest.mark.parametrize("platform, default, expected", [
    ("linux", 0, "default"),  # PulseAudio's default: ALSA's instead
    ("linux", 1, "hw:1,0"),  # an ALSA default is kept, even if not ALSA's own
    ("linux", 3, "default"),
    ("darwin", 0, "Default Sink"),
])
def test_sounddevice_default_speaker_prefers_alsa(monkeypatch, platform, default, expected):
    """On Linux, a PulseAudio default output gives way to ALSA's."""
    monkeypatch.setattr("sys.platform", platform)
    monkeypatch.setitem(sys.modules, "sounddevice", _FakeSoundDevice(
        LINUX_DEVICES, default, apiDefaults={"ALSA": 3}))

    assert SoundDeviceSpeakerDevice.getDefaultDeviceName() == expected


def test_sounddevice_default_speaker_pulseaudio_only(monkeypatch):
    """With no other host API to fall back on, PulseAudio's default is used."""
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setitem(sys.modules, "sounddevice", _FakeSoundDevice(
        [("Default Sink", "PulseAudio"), ("alsa_output.analog", "PulseAudio")], 1))

    assert SoundDeviceSpeakerDevice.getDefaultDeviceName() == "alsa_output.analog"


@pytest.mark.parametrize("platform, expected", [
    ("linux", ["hw:1,0", "default", "Default Sink", "alsa_output.analog"]),
    ("darwin", [name for name, _ in LINUX_DEVICES]),
])
def test_psychtoolbox_speakers_rank_pulseaudio_last(monkeypatch, platform, expected):
    """Psychtoolbox's speakers are ranked the same way, so its default (the
    first listed) is an ALSA one on Linux."""
    import psychopy.hardware.speaker.speaker_psychtoolbox as ptbModule

    profiles = [
        {'DeviceIndex': float(i), 'DeviceName': name, 'HostAudioAPIName': api,
         'NrOutputChannels': 2}
        for i, (name, api) in enumerate(LINUX_DEVICES)]
    fakePTB = types.SimpleNamespace(get_devices=lambda device_type=None: list(profiles))
    monkeypatch.setattr("sys.platform", platform)
    monkeypatch.setattr(ptbModule.systemtools, "importPsychtoolbox", lambda name: fakePTB)

    names = [dev['DeviceName'] for dev in _queryDevicesPsychtoolbox()]

    assert names == expected


# --- The system's default speaker on psychtoolbox ---
#
# With no speaker asked for and none in preferences, psychtoolbox plays on the
# system's default output, rather than the first device listed, which can be
# something nobody listens to, such as an unused HDMI output.

@pytest.fixture
def defaultOutput(monkeypatch):
    """Set what the system's default output device is (name, host API)."""
    import psychopy.hardware.speaker.speaker_psychtoolbox as ptbModule

    def setDefault(default):
        monkeypatch.setattr(ptbModule, "getDefaultOutputDevice", lambda: default)
    return setDefault


def test_psychtoolbox_default_speaker_is_the_system_default(defaultOutput):
    defaultOutput(("Speaker Two", "Core Audio"))
    assert PsychtoolboxSpeakerDevice.getDefaultProfile()['DeviceName'] == "Speaker Two"


def test_psychtoolbox_default_speaker_from_its_host_api(monkeypatch, defaultOutput):
    """A device listed once per host API is the default's own host API's."""
    profiles = [
        {'DeviceIndex': float(i), 'DeviceName': "Speakers", 'HostAudioAPIName': api,
         'NrOutputChannels': 2}
        for i, api in enumerate(["MME", "Windows DirectSound", "Windows WASAPI"])]
    monkeypatch.setattr(
        PsychtoolboxSpeakerDevice, "_getDevicesPsychtoolbox", staticmethod(lambda: profiles))
    defaultOutput(("Speakers", "Windows WASAPI"))

    assert PsychtoolboxSpeakerDevice.getDefaultProfile()['DeviceIndex'] == 2.0


def test_psychtoolbox_default_speaker_skips_microphones(monkeypatch, defaultOutput):
    """A microphone with the default speaker's name isn't taken for it."""
    profiles = [
        {'DeviceIndex': 0.0, 'DeviceName': "Headset", 'NrOutputChannels': 0},
        {'DeviceIndex': 1.0, 'DeviceName': "Speaker One", 'NrOutputChannels': 2},
        {'DeviceIndex': 2.0, 'DeviceName': "Headset", 'NrOutputChannels': 2}]
    monkeypatch.setattr(
        PsychtoolboxSpeakerDevice, "_getDevicesPsychtoolbox", staticmethod(lambda: profiles))
    defaultOutput(("Headset", "Core Audio"))

    assert PsychtoolboxSpeakerDevice.getDefaultProfile()['DeviceIndex'] == 2.0


@pytest.mark.parametrize("default", [None, ("No Such Speaker", "Core Audio")])
def test_psychtoolbox_default_speaker_falls_back_to_first(defaultOutput, default):
    """With no system default, or one which isn't listed, the first is used."""
    defaultOutput(default)
    assert PsychtoolboxSpeakerDevice.getDefaultProfile()['DeviceName'] == "Speaker One"


def test_psychtoolbox_no_speaker_uses_system_default(monkeypatch, defaultOutput):
    """With no speaker asked for and none in preferences, the speaker made is
    the system's default. (Without opening a stream on it.)"""
    profiles = [
        {**profile, 'DefaultSampleRate': 48000.0} for profile in _profiles()]
    monkeypatch.setattr(
        PsychtoolboxSpeakerDevice, "_getDevicesPsychtoolbox", staticmethod(lambda: profiles))
    monkeypatch.setitem(prefs.hardware, 'audioDevice', ["default"])
    monkeypatch.setattr(PsychtoolboxSpeakerDevice, "open", lambda self, **kwargs: None)
    defaultOutput(("Speaker Two", "Core Audio"))

    speaker = PsychtoolboxSpeakerDevice()

    assert speaker.name == "Speaker Two"
    assert speaker.index == 1.0
