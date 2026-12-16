#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Headless unit tests for ButtonBox and KeyboardButtonBox."""

import pytest

from psychopy import core
from psychopy.hardware import DeviceManager
from psychopy.hardware.button import (
    BaseButtonGroup,
    ButtonBox,
    ButtonResponse,
    KeyboardButtonBox,
)


class _DummyButtonGroup(BaseButtonGroup, isBackend=True):
    """Minimal headless BaseButtonGroup subclass for unit tests."""

    def __init__(self, channels=2):
        super().__init__(channels=channels)
        self.dispatch_count = 0

    def dispatchMessages(self):
        self.dispatch_count += 1

    def parseMessage(self, message):
        return message

    def resetTimer(self, clock=None):
        pass

    @staticmethod
    def getAvailableDevices():
        return []

    def isSameDevice(self, other):
        return self is other


@pytest.fixture
def clean_device_manager(monkeypatch):
    """Isolate DeviceManager registries for each test."""
    monkeypatch.setattr(DeviceManager, "devices", {})
    monkeypatch.setattr(DeviceManager, "deviceAliases", {})
    return DeviceManager


def test_buttonbox_keeps_explicit_device_instance(clean_device_manager):
    dev1 = _DummyButtonGroup(channels=2)
    dev2 = _DummyButtonGroup(channels=2)
    unregistered = _DummyButtonGroup(channels=2)
    clean_device_manager.devices["first"] = dev1
    clean_device_manager.devices["second"] = dev2

    bbox_second = ButtonBox(dev2)
    assert bbox_second.device is dev2

    bbox_unregistered = ButtonBox(unregistered)
    assert bbox_unregistered.device is unregistered


def test_buttonbox_keeps_named_device_from_device_manager(clean_device_manager):
    dev1 = _DummyButtonGroup(channels=2)
    dev2 = _DummyButtonGroup(channels=2)
    clean_device_manager.devices["first"] = dev1
    clean_device_manager.devices["second"] = dev2

    bbox = ButtonBox("second")
    assert bbox.device is dev2


def test_buttonbox_unknown_name_raises_value_error(clean_device_manager):
    clean_device_manager.devices["first"] = _DummyButtonGroup(channels=2)

    with pytest.raises(ValueError):
        ButtonBox("nonexistent")


def test_buttonbox_none_uses_first_initialised_device_or_none(clean_device_manager):
    assert ButtonBox(None).device is None

    dev1 = _DummyButtonGroup(channels=2)
    dev2 = _DummyButtonGroup(channels=2)
    clean_device_manager.devices["first"] = dev1
    clean_device_manager.devices["second"] = dev2

    assert ButtonBox(None).device is dev1


def test_buttonbox_get_state_default_and_channel(clean_device_manager):
    dev = _DummyButtonGroup(channels=3)
    dev.receiveMessage(ButtonResponse(t=0.1, value=True, channel=0))
    dev.receiveMessage(ButtonResponse(t=0.2, value=False, channel=1))

    bbox = ButtonBox(dev)
    assert list(bbox.getState()) == [True, False, None]
    assert dev.dispatch_count == 1
    assert bbox.getState(0) is True
    assert bbox.getState(1) is False
    assert bbox.getState(channel=2) is None


def test_keyboard_buttonbox_reset_timer_syncs_clock_and_handles_none():
    kb_box = object.__new__(KeyboardButtonBox)
    kb_box.clock = core.Clock()

    ref_clock = core.Clock()
    ref_clock._timeAtLastReset -= 10.0
    ref_clock._epochTimeAtLastReset -= 10.0

    kb_box.resetTimer(clock=ref_clock)
    assert kb_box.clock._timeAtLastReset == ref_clock._timeAtLastReset
    assert kb_box.clock._epochTimeAtLastReset == ref_clock._epochTimeAtLastReset
    assert kb_box.clock.getTime() > 9.0
    assert abs(kb_box.clock.getTime() - ref_clock.getTime()) < 0.05

    kb_box.resetTimer(clock=None)
    assert abs(kb_box.clock.getTime()) < 0.5
