import types

import numpy as np
import pytest

import psychopy
from psychopy import layout
from psychopy.hardware import lightsensor as lightsensor_mod
from psychopy.hardware.lightsensor import BaseLightSensorGroup, LightSensorResponse
from psychopy.tools.arraytools import ExpandingList


class _FakeWindow:
    """Minimal window stand-in compatible with layout.Position and layout.Size."""

    def __init__(self, size=(800, 600)):
        self.size = np.array(size, dtype=float)
        self.pixScaleFactor = 1.0
        self.units = "norm"
        self.monitor = None
        self.flips = 0
        self.stashed = 0
        self.retrieved = 0
        self.last_bg_color = None
        self.last_rect = None

    def stashAutoDraw(self):
        self.stashed += 1

    def retrieveAutoDraw(self):
        self.retrieved += 1

    def flip(self):
        self.flips += 1


class _FakeRect:
    def __init__(self, win, size=(2, 2), pos=(0, 0), units="norm", **kwargs):
        self.win = win
        self._size = np.array(size, dtype=float)
        self._pos = np.array(pos, dtype=float)
        self.units = units
        self.fillColor = kwargs.get("fillColor", None)
        self.autoDraw = kwargs.get("autoDraw", False)

    @property
    def size(self):
        return self._size

    @size.setter
    def size(self, value):
        self._size = np.array(value, dtype=float)

    @property
    def pos(self):
        return self._pos

    @pos.setter
    def pos(self, value):
        self._pos = np.array(value, dtype=float)

    def draw(self):
        if self.fillColor in ("black", "white"):
            self.win.last_bg_color = self.fillColor
        if self.fillColor == "white":
            self.win.last_rect = (tuple(self._pos), tuple(self._size))

    def setAutoDraw(self, value):
        self.autoDraw = value


class _FakeTextBox2:
    def __init__(self, win, text="", **kwargs):
        self.win = win
        self.text = text
        self.color = kwargs.get("color", None)
        self.foreColor = None

    def draw(self):
        return None


class _FastClock:
    """Clock that completes 250ms polling loops after a single check."""

    def __init__(self):
        self._calls = 0

    def reset(self):
        self._calls = 0

    def getTime(self):
        self._calls += 1
        return 0.0 if self._calls == 1 else 1.0


class _DummyLightSensor(BaseLightSensorGroup, isBackend=True):
    """In-memory light sensor for testing findThreshold and findSensor."""

    def __init__(
        self,
        win,
        channels=1,
        threshold=0.5,
        white_cutoff=0.3,
        black_cutoff=0.9,
        target_pos=(0.5, -0.5),
        min_detectable_size=0.5,
        unplugged=False,
    ):
        self.win = win
        self.white_cutoff = white_cutoff
        self.black_cutoff = black_cutoff
        self.target_pos = target_pos
        self.min_detectable_size = min_detectable_size
        self.unplugged = unplugged
        self.raw_thresholds = []
        super().__init__(
            channels=channels,
            threshold=threshold,
            pos=(0.2, 0.3),
            size=(0.1, 0.1),
            units="norm",
        )

    def _setThreshold(self, threshold, channel):
        self.raw_thresholds.append((channel, threshold))
        if self.unplugged:
            return False
        cutoff = (
            self.white_cutoff
            if self.win.last_bg_color == "white"
            else self.black_cutoff
        )
        return threshold > cutoff

    def dispatchMessages(self):
        if self.unplugged or self.win.last_rect is None:
            for ch in range(self.channels):
                self.state[ch] = False
            return

        (cx, cy), (w, h) = self.win.last_rect
        tx, ty = self.target_pos
        covered = (
            abs(tx - cx) <= w / 2
            and abs(ty - cy) <= h / 2
            and w >= self.min_detectable_size
            and h >= self.min_detectable_size
        )
        for ch in range(self.channels):
            self.state[ch] = bool(covered)
            if covered:
                self.responses.append(
                    LightSensorResponse(
                        t=0.0,
                        value=True,
                        channel=ch,
                        threshold=self.getThreshold(ch),
                        device=self,
                    )
                )

    def parseMessage(self, message):
        return message

    def resetTimer(self, clock=None):
        return None

    def isSameDevice(self, other):
        return other is self

    @staticmethod
    def getAvailableDevices():
        return []


def _patch_visual_and_clock(monkeypatch, keys_sequence=None):
    fake_visual = types.SimpleNamespace(Rect=_FakeRect, TextBox2=_FakeTextBox2)
    monkeypatch.setattr(psychopy, "visual", fake_visual, raising=False)
    monkeypatch.setattr(lightsensor_mod.core, "Clock", _FastClock)

    queue = list(keys_sequence or [])

    class _FakeKeyboard:
        def __init__(self, deviceName=None):
            self.deviceName = deviceName

        def getKeys(self, keys=None):
            if not queue:
                return []
            next_keys = queue.pop(0)
            if keys is None:
                return list(next_keys)
            return [k for k in next_keys if k in keys]

    monkeypatch.setattr(lightsensor_mod.keyboard, "Keyboard", _FakeKeyboard)


def test_find_threshold_preserves_float_and_updates_stored_threshold(monkeypatch):
    _patch_visual_and_clock(monkeypatch)
    win = _FakeWindow()
    sensor = _DummyLightSensor(
        win=win, channels=2, white_cutoff=0.3, black_cutoff=0.9
    )

    found = sensor.findThreshold(win=win, channel=0)

    # Expected midpoint between white_cutoff=0.3 and black_cutoff=0.9 is 0.6.
    assert isinstance(found, float)
    assert found == pytest.approx(0.6, abs=0.02)
    assert sensor.getThreshold(0) == pytest.approx(found)
    assert sensor.raw_thresholds[-1] == (0, found)
    assert isinstance(sensor.state, ExpandingList)

    # Calling with channel=None finds float thresholds for all channels.
    all_thresholds = sensor.findThreshold(win=win, channel=None)
    assert len(all_thresholds) == 2
    assert all(isinstance(val, float) for val in all_thresholds)
    assert all(val == pytest.approx(0.6, abs=0.02) for val in all_thresholds)


def test_find_threshold_unplugged_updates_threshold_and_restores_autodraw(monkeypatch):
    _patch_visual_and_clock(monkeypatch)
    win = _FakeWindow()
    sensor = _DummyLightSensor(win=win, channels=1, unplugged=True)

    result = sensor.findThreshold(win=win, channel=0)

    assert result is None
    assert sensor.getThreshold(0) == 0
    assert win.retrieved == win.stashed


def test_find_sensor_returns_position_and_size_on_detection(monkeypatch):
    _patch_visual_and_clock(monkeypatch)
    win = _FakeWindow()
    sensor = _DummyLightSensor(
        win=win,
        channels=1,
        target_pos=(0.75, -0.75),
        min_detectable_size=0.5,
    )

    pos, size = sensor.findSensor(win=win, channel=0)

    assert isinstance(pos, layout.Position)
    assert isinstance(size, layout.Size)
    assert tuple(pos.norm) == pytest.approx((0.75, -0.75))
    assert tuple(size.norm) == pytest.approx((0.5, 0.5))
    assert isinstance(sensor.state, ExpandingList)


def test_find_sensor_returns_position_and_size_on_cancel(monkeypatch):
    _patch_visual_and_clock(monkeypatch, keys_sequence=[["escape"]])
    win = _FakeWindow()
    sensor = _DummyLightSensor(win=win, channels=1)

    pos, size = sensor.findSensor(win=win, channel=0)

    assert isinstance(pos, layout.Position)
    assert isinstance(size, layout.Size)


def test_find_sensor_returns_position_and_size_on_manual_entry(monkeypatch):
    # scanQuadrants checks kb.getKeys(['escape']) 9 times for the 9 regions
    # when unresponsive, then handleNonResponse polls once ('return'), then
    # specifyManually polls once ('return').
    keys_seq = [[] for _ in range(9)] + [["return"], ["return"]]
    _patch_visual_and_clock(monkeypatch, keys_sequence=keys_seq)
    win = _FakeWindow()
    sensor = _DummyLightSensor(win=win, channels=1, unplugged=True)

    pos, size = sensor.findSensor(win=win, channel=0, retryLimit=1)

    assert isinstance(pos, layout.Position)
    assert isinstance(size, layout.Size)
