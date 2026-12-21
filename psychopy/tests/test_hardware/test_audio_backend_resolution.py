"""Tests for how MicrophoneDevice and SpeakerDevice pick their backend from the
`audioLib` pref or their `backend` attribute.

The backends are stood in for, so these run without any audio library.
"""

import pytest

from psychopy.preferences import prefs
from psychopy.hardware.microphone import MicrophoneDevice
from psychopy.hardware.speaker import SpeakerDevice


class _PTBBackend:
    pass


class _SoundDeviceBackend:
    pass


class _EntryPoint:
    """Stands in for an `importlib.metadata.EntryPoint` to a backend."""

    def __init__(self, backend=None, fails=False):
        self.backend = backend
        self.fails = fails

    def load(self):
        if self.fails:
            raise ImportError("backend not installed")

        return self.backend


def _backends(ptbFails=False):
    ptb = _EntryPoint(_PTBBackend, fails=ptbFails)
    sd = _EntryPoint(_SoundDeviceBackend)

    return {'ptb': ptb, 'sounddevice': sd, 'psychtoolbox': ptb, 'sd': sd}


@pytest.fixture(params=[MicrophoneDevice, SpeakerDevice], ids=["mic", "speaker"])
def deviceCls(request, monkeypatch):
    """Each device class, with stand-in backends and no backend chosen."""
    cls = request.param
    monkeypatch.setattr(cls, "backends", _backends())
    monkeypatch.setattr(cls, "backend", None)

    return cls


@pytest.mark.parametrize("audioLib, expected", [
    (['ptb', 'sounddevice'], _PTBBackend),
    (['PTB', 'sounddevice'], _PTBBackend),
    (['Psychtoolbox', 'sounddevice'], _PTBBackend),
    (['SoundDevice', 'ptb'], _SoundDeviceBackend),
    (['pyo', 'PTB'], _PTBBackend),
    ('PTB', _PTBBackend),
])
def test_pref_ignores_case(deviceCls, monkeypatch, audioLib, expected):
    """
    The `audioLib` pref should pick the same backend whatever the case of its
    names, rather than skipping "PTB" for not being "ptb".
    """
    monkeypatch.setitem(prefs.hardware, 'audioLib', audioLib)
    assert deviceCls.resolveBackend() is expected


@pytest.mark.parametrize("backend, expected", [
    ("ptb", _PTBBackend),
    ("PTB", _PTBBackend),
    ("SoundDevice", _SoundDeviceBackend),
    ("SD", _SoundDeviceBackend),
])
def test_backend_attribute_ignores_case(deviceCls, monkeypatch, backend, expected):
    """
    Setting `backend` directly (as Builder scripts do) should also ignore case.
    """
    monkeypatch.setattr(deviceCls, "backend", backend)
    assert deviceCls.resolveBackend() is expected


def test_unknown_backend_raises(deviceCls, monkeypatch):
    """
    A name which isn't a backend in any case should still be an error.
    """
    monkeypatch.setattr(deviceCls, "backend", "notABackend")
    with pytest.raises(ModuleNotFoundError):
        deviceCls.resolveBackend()


def test_falls_back_past_failed_backend(deviceCls, monkeypatch):
    """
    If the first backend in the pref fails to load, the next one in the pref
    should be used, whatever the case of either name.
    """
    monkeypatch.setattr(deviceCls, "backends", _backends(ptbFails=True))
    monkeypatch.setitem(prefs.hardware, 'audioLib', ['PTB', 'SoundDevice'])
    assert deviceCls.resolveBackend() is _SoundDeviceBackend
