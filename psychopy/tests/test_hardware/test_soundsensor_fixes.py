import pytest

from psychopy.hardware import DeviceManager
from psychopy.hardware import soundsensor as soundsensor_mod
from psychopy.hardware.soundsensor import (
    BaseSoundSensorGroup,
    MicrophoneSoundSensor,
    SoundSensor,
    SoundSensorResponse,
)
from psychopy.tools.arraytools import ExpandingList


class _DummySoundSensor(BaseSoundSensorGroup, isBackend=True):
    """Minimal in-memory sound sensor for unit testing without hardware."""

    def __init__(self, channels=1, threshold=0.5, on_level=0.8, off_level=0.2):
        self.playing = False
        self.on_level = on_level
        self.off_level = off_level
        self.set_threshold_calls = []
        super().__init__(channels=channels, threshold=threshold)

    def _setThreshold(self, threshold, channel=None):
        self.set_threshold_calls.append((channel, threshold))
        return self._compute_state(channel)

    def _compute_state(self, channel):
        thresh = self.getThreshold(channel)
        if thresh is None:
            return False
        level = self.on_level if self.playing else self.off_level
        return level > thresh

    def dispatchMessages(self):
        for ch in range(self.channels):
            self.state[ch] = self._compute_state(ch)

    def parseMessage(self, message):
        return message

    def resetTimer(self, clock=None):
        return None

    def isSameDevice(self, other):
        return other is self

    @staticmethod
    def getAvailableDevices():
        return []


class _FakeMicrophone:
    """Minimal microphone stand-in returning configurable volume readings."""

    def __init__(self, volume=0.0):
        self.volume = volume
        self.isStarted = True
        self.start_count = 0

    def start(self):
        self.isStarted = True
        self.start_count += 1

    def getCurrentVolume(self, timeframe=None):
        return self.volume


class _FakeKeyboard:
    def __init__(self, deviceName=None):
        self.deviceName = deviceName

    def getKeys(self, keys=None):
        return []


def test_base_sound_sensor_response_class_and_make_response():
    assert BaseSoundSensorGroup.responseClass is SoundSensorResponse

    sensor = _DummySoundSensor(channels=2)
    resp = sensor.makeResponse(t=0.25, value=True, channel=1, threshold=0.4)

    assert isinstance(resp, SoundSensorResponse)
    assert resp.t == 0.25
    assert resp.value is True
    assert resp.channel == 1
    assert resp.threshold == 0.4
    assert sensor.state[1] is True
    assert sensor.responses == [resp]


def test_microphone_sound_sensor_preserves_fractional_volume():
    mic = _FakeMicrophone(volume=0.0)
    sensor = MicrophoneSoundSensor(device=mic, threshold=0.5, dbRange=(0, 1))
    sensor.clearResponses()

    # A fractional volume above 0.5 must trigger an onset response rather than
    # truncating to 0 via int(...).
    mic.volume = 0.75
    sensor.dispatchMessages()

    assert sensor.state[0] is True
    on_responses = sensor.getResponses(state=True, channel=0)
    assert len(on_responses) == 1
    assert isinstance(on_responses[0], SoundSensorResponse)
    assert on_responses[0].value is True

    # Dropping below the threshold must emit an offset response.
    mic.volume = 0.25
    sensor.dispatchMessages()
    assert sensor.state[0] is False
    off_responses = sensor.getResponses(state=False, channel=0)
    assert len(off_responses) == 1
    assert off_responses[0].value is False


def test_microphone_sound_sensor_custom_db_range_and_zero_span():
    mic = _FakeMicrophone(volume=20.0)
    sensor = MicrophoneSoundSensor(device=mic, threshold=0.5, dbRange=(20, 80))
    sensor.clearResponses()

    # Stereo reading where the louder channel maps to (65 - 20) / 60 = 0.75.
    mic.volume = [30.0, 65.0]
    sensor.dispatchMessages()
    assert sensor.state[0] is True

    # A degenerate dbRange with zero width must not raise ZeroDivisionError.
    flat_mic = _FakeMicrophone(volume=10.0)
    flat_sensor = MicrophoneSoundSensor(
        device=flat_mic, threshold=0.5, dbRange=(10, 10)
    )
    flat_sensor.dispatchMessages()
    assert flat_sensor.state[0] is False


def test_sound_sensor_wrapper_unknown_device_raises_value_error():
    with pytest.raises(ValueError, match="no_such_sound_sensor"):
        SoundSensor("no_such_sound_sensor")


def test_sound_sensor_wrapper_lookup_and_delegation(monkeypatch):
    dummy = _DummySoundSensor(channels=1, threshold=0.4)
    monkeypatch.setitem(DeviceManager.devices, "test_sound_sensor", dummy)

    by_name = SoundSensor("test_sound_sensor")
    assert by_name.device is dummy

    by_instance = SoundSensor(dummy)
    assert by_instance.device is dummy

    # Setting and reading threshold must return the underlying device result.
    state = by_instance.setThreshold(0.65, channel=0)
    assert state is False
    assert by_instance.getThreshold(channel=0) == pytest.approx(0.65)

    recorded = {}

    def _fake_find_threshold(speaker, channel=None, samplingWindow=0.5):
        recorded["args"] = (speaker, channel, samplingWindow)
        return 0.42

    monkeypatch.setattr(dummy, "findThreshold", _fake_find_threshold)
    found = by_instance.findThreshold(
        speaker="mock_speaker", channel=0, samplingWindow=0.15
    )
    assert found == pytest.approx(0.42)
    assert recorded["args"] == ("mock_speaker", 0, 0.15)


def test_sound_sensor_wrapper_none_falls_back_to_initialised_device(monkeypatch):
    dummy = _DummySoundSensor(channels=1)
    monkeypatch.setattr(DeviceManager, "devices", {"active_sensor": dummy})

    wrapper = SoundSensor(None)
    assert wrapper.device is dummy


def test_find_threshold_bisects_float_range_updates_state_and_threshold(monkeypatch):
    sensor = _DummySoundSensor(channels=2, off_level=0.1, on_level=0.4)

    class _FakeSound:
        def __init__(self, *args, **kwargs):
            pass

        def play(self):
            sensor.playing = True

        def stop(self):
            sensor.playing = False

    monkeypatch.setattr(soundsensor_mod.sound, "Sound", _FakeSound)
    monkeypatch.setattr(soundsensor_mod.keyboard, "Keyboard", _FakeKeyboard)

    found = sensor.findThreshold(speaker=None, channel=0, samplingWindow=0.0)

    # Expected midpoint between off_level=0.1 and on_level=0.4 is 0.25.
    assert isinstance(found, float)
    assert found == pytest.approx(0.25, abs=0.02)
    assert sensor.getThreshold(0) == pytest.approx(found)
    assert isinstance(sensor.state, ExpandingList)


def test_find_threshold_uses_transient_detection_and_forwards_sampling_window(
    monkeypatch,
):
    sensor = _DummySoundSensor(channels=2, off_level=0.6, on_level=0.9)
    timer_windows = []

    class _FakeCountdownTimer:
        def __init__(self, start=0):
            timer_windows.append(start)
            self._ticks = [0.1, 0.05, 0.0]

        def getTime(self):
            return self._ticks.pop(0) if self._ticks else 0.0

    class _FakeSound:
        def __init__(self, *args, **kwargs):
            pass

        def play(self):
            sensor.playing = True

        def stop(self):
            sensor.playing = False

    # Return True only on the first poll of a positive trial, then False so a
    # post-loop getState() would miss the transient sound if gotResp is ignored.
    poll_counts = {}

    def _transient_get_state(channel):
        sensor.dispatchMessages()
        detected = sensor.state[channel]
        key = (channel, sensor.playing, sensor.getThreshold(channel))
        count = poll_counts.get(key, 0)
        poll_counts[key] = count + 1
        return bool(detected) if count == 0 else False

    monkeypatch.setattr(soundsensor_mod.sound, "Sound", _FakeSound)
    monkeypatch.setattr(soundsensor_mod.keyboard, "Keyboard", _FakeKeyboard)
    monkeypatch.setattr(soundsensor_mod.core, "CountdownTimer", _FakeCountdownTimer)
    monkeypatch.setattr(sensor, "getState", _transient_get_state)

    thresholds = sensor.findThreshold(
        speaker=None, channel=[0, 1], samplingWindow=0.123
    )

    assert len(thresholds) == 2
    assert thresholds[0] == pytest.approx(0.75, abs=0.02)
    assert thresholds[1] == pytest.approx(0.75, abs=0.02)
    assert timer_windows
    assert all(win == pytest.approx(0.123) for win in timer_windows)


@pytest.mark.parametrize(
    "ambient, beep, expected",
    [
        (0.1, 0.4, 0.25),
        (0.6, 0.9, 0.75),
    ],
)
def test_microphone_sound_sensor_find_threshold_asymmetric_levels(
    monkeypatch, ambient, beep, expected
):
    mic = _FakeMicrophone(volume=ambient)
    sensor = MicrophoneSoundSensor(device=mic, threshold=0.5, dbRange=(0, 1))

    class _FakeSound:
        def __init__(self, *args, **kwargs):
            pass

        def play(self):
            mic.volume = beep

        def stop(self):
            mic.volume = ambient

    monkeypatch.setattr(soundsensor_mod.sound, "Sound", _FakeSound)
    monkeypatch.setattr(soundsensor_mod.keyboard, "Keyboard", _FakeKeyboard)

    found = sensor.findThreshold(speaker=None, channel=0, samplingWindow=0.0)

    assert found == pytest.approx(expected, abs=0.02)
    assert sensor.getThreshold(0) == pytest.approx(found)

    # Calibrated threshold must stay quiet on ambient noise and trigger on beep.
    mic.volume = ambient
    assert sensor.getState(channel=0) is False
    mic.volume = beep
    assert sensor.getState(channel=0) is True
