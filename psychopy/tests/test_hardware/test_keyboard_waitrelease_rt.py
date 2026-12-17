#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Tests for Keyboard waitRelease=True reaction time and duration across clock resets (issue #6853)."""

from collections import deque
import types
import pytest

from psychopy.hardware.keyboard import subprocess_keyboard as skb
from psychopy.hardware.keyboard import thread_keyboard as tkb


class _StubClock:
    def __init__(self, last_reset, epoch_last_reset=None):
        self._last_reset = last_reset
        self._epochTimeAtLastReset = last_reset if epoch_last_reset is None else epoch_last_reset

    def getLastResetTime(self):
        return self._last_reset

    def reset(self, new_reset=None):
        if new_reset is not None:
            self._last_reset = new_reset
            self._epochTimeAtLastReset = new_reset


class _FakePTBBuffer:
    def __init__(self):
        self._evts = deque()
        self._keys = deque()
        self._keysStillDown = deque()
        self.pending = []

    def push(self, keycode, time_val, down):
        self.pending.append({'keycode': keycode, 'time': time_val, 'down': down})

    def _flushEvts(self):
        self._evts.extend(self.pending)
        self.pending.clear()

    def flush(self):
        self._flushEvts()

    def _clearEvents(self):
        self._evts.clear()


def _make_ptb_device(monkeypatch, clock, default_reset=100.0):
    buf = _FakePTBBuffer()
    dev = object.__new__(skb.KeyboardDevice)
    skb.BaseResponseDevice.__init__(dev)
    dev.muteOutsidePsychopy = False
    dev.clock = clock
    dev._buffers = {-1: buf}
    dev._devs = {}
    dev._keysStillDown = deque()

    default_clock = _StubClock(default_reset)
    monkeypatch.setattr(skb.KeyboardDevice, '_backend', 'ptb')
    monkeypatch.setattr(skb.logging, 'defaultClock', default_clock)
    monkeypatch.setattr(skb, 'keyNames', {65: 'a'})
    return dev, buf


def test_ptb_same_trial_press_and_release(monkeypatch):
    """Press and release within the same trial gives positive rt and duration."""
    clock = _StubClock(110.0)
    dev, buf = _make_ptb_device(monkeypatch, clock, default_reset=100.0)

    buf.push(65, 110.5, True)
    assert dev.getKeys(keyList=['a'], waitRelease=True) == []

    buf.push(65, 110.8, False)
    keys = dev.getKeys(keyList=['a'], waitRelease=True)

    assert len(keys) == 1
    assert keys[0].name == 'a'
    assert keys[0].rt == pytest.approx(0.5)
    assert keys[0].duration == pytest.approx(0.3)


@pytest.mark.parametrize('clear_between_trials', [True, False])
def test_ptb_cross_reset_hold_recomputes_negative_rt(monkeypatch, clear_between_trials):
    """Key pressed in trial n and released after clock.reset() in trial n+1 gets negative rt."""
    clock = _StubClock(110.0)
    dev, buf = _make_ptb_device(monkeypatch, clock, default_reset=100.0)

    # Trial n: key pressed at t=110.5 (rt=+0.5 relative to trial n start 110.0)
    buf.push(65, 110.5, True)
    assert dev.getKeys(keyList=['a'], waitRelease=True) == []

    # Trial n+1 starts at t=112.0
    clock.reset(112.0)
    if clear_between_trials:
        dev.clearEvents()

    # Key released in trial n+1 at t=112.3
    buf.push(65, 112.3, False)
    keys = dev.getKeys(keyList=['a'], waitRelease=True)

    assert len(keys) == 1
    assert keys[0].name == 'a'
    assert keys[0].rt == pytest.approx(-1.5)
    assert keys[0].duration == pytest.approx(1.8)


def test_iohub_cross_reset_hold_recomputes_negative_rt(monkeypatch):
    """ioHub backend recomputes rt relative to current clock reset on key release."""
    kb_clock = _StubClock(110.0)
    iohub_clock = _StubClock(100.0)

    pending = []
    fake_iohub_kb = types.SimpleNamespace(
        clock=iohub_clock,
        getKeys=lambda clear=True: _drain(pending),
        clearEvents=lambda: pending.clear(),
    )

    dev = object.__new__(skb.KeyboardDevice)
    skb.BaseResponseDevice.__init__(dev)
    dev.muteOutsidePsychopy = False
    dev.clock = kb_clock
    dev._buffers = {}
    dev._devs = {}
    dev._keysStillDown = deque()

    monkeypatch.setattr(skb.KeyboardDevice, '_backend', 'iohub')
    monkeypatch.setattr(skb.KeyboardDevice, '_iohubKeyboard', fake_iohub_kb)

    # Trial n: press at iohub time 10.5 (abs 110.5, rt = +0.5)
    pending.append(types.SimpleNamespace(type='KEYBOARD_PRESS', char='a', key='a', time=10.5))
    assert dev.getKeys(keyList=['a'], waitRelease=True) == []

    # Trial n+1 starts at abs 112.0
    kb_clock.reset(112.0)
    dev.clearEvents()

    # Release at iohub time 12.3 (abs 112.3, rt = -1.5, duration = 1.8)
    pending.append(types.SimpleNamespace(type='KEYBOARD_RELEASE', char='a', key='a', time=12.3))
    keys = dev.getKeys(keyList=['a'], waitRelease=True)

    assert len(keys) == 1
    assert keys[0].name == 'a'
    assert keys[0].rt == pytest.approx(-1.5)
    assert keys[0].duration == pytest.approx(1.8)


def test_thread_keyboard_cross_reset_hold_preserves_positive_duration_and_negative_rt():
    """thread_keyboard recomputes negative rt and positive duration across clock.reset()."""
    clock = _StubClock(1000.0)
    dev = object.__new__(tkb.KeyboardDevice)
    tkb.BaseResponseDevice.__init__(dev)
    dev.muteOutsidePsychopy = False
    dev.clock = clock
    dev.buffer = deque(maxlen=100)
    dev._bufferSize = 100
    dev.started = True

    # Trial n: press at epoch 1000.5
    dev.buffer.append({'event': 'press', 't': 1000.5, 'value': 'a'})
    assert dev.getKeys(keyList=['a'], waitRelease=True) == []

    # Trial n+1 starts at epoch 1002.0
    clock.reset(1002.0)

    # Release at epoch 1002.3
    dev.buffer.append({'event': 'release', 't': 1002.3, 'value': 'a'})
    keys = dev.getKeys(keyList=['a'], waitRelease=True)

    assert len(keys) == 1
    assert keys[0].name == 'a'
    assert keys[0].rt == pytest.approx(-1.5)
    assert keys[0].duration == pytest.approx(1.8)


def _drain(items):
    out = list(items)
    items.clear()
    return out
