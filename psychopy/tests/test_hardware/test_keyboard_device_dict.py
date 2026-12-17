#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Tests for passing device info dicts to KeyboardDevice on Linux/macOS (issue #3906)."""

import types
import pytest

from psychopy.hardware.keyboard import subprocess_keyboard as skb


class _FakeBuffer:
    def __init__(self, dev_id):
        self.dev = f'dev-{dev_id}'
        self.started = False

    def start(self):
        self.started = True

    def stop(self):
        self.started = False


class _FakeKeyBuffers:
    def __init__(self):
        self.requested = []

    def getBuffer(self, dev_id, buffer_size):
        self.requested.append((dev_id, buffer_size))
        return _FakeBuffer(dev_id)


@pytest.fixture
def patched_ptb_linux(monkeypatch):
    """Patch subprocess_keyboard to simulate Linux with PTB HID keyboards."""
    fake_kbs = [
        {'index': 3, 'product': 'Internal Keyboard'},
        {'index': 5, 'product': 'External USB Keyboard'},
    ]
    fake_hid = types.SimpleNamespace(
        get_keyboard_indices=lambda: ([3, 5], ['Internal', 'External'], fake_kbs)
    )
    fake_buffers = _FakeKeyBuffers()

    monkeypatch.setattr(skb.sys, 'platform', 'linux')
    monkeypatch.setattr(skb, 'havePTB', True)
    monkeypatch.setattr(skb, 'hid', fake_hid, raising=False)
    monkeypatch.setattr(skb, '_keyBuffers', fake_buffers, raising=False)
    monkeypatch.setattr(skb.KeyboardDevice, '_instance', None)
    monkeypatch.setattr(skb.KeyboardDevice, '_backend', None)
    monkeypatch.delenv('XDG_SESSION_TYPE', raising=False)

    yield fake_kbs, fake_buffers

    skb.KeyboardDevice._instance = None


def test_keyboard_device_accepts_single_dict(patched_ptb_linux):
    """Passing a single getKeyboards() dict resolves its 'index' and registers its buffer."""
    fake_kbs, fake_buffers = patched_ptb_linux

    dev = skb.KeyboardDevice(device=fake_kbs[0], backend='ptb', waitForStart=False)

    assert dev._ids == [3]
    assert list(dev._buffers.keys()) == [3]
    assert dev._buffers[3].started is True
    assert dev._devs == {3: 'dev-3'}
    assert fake_buffers.requested == [(3, 10000)]
    dev.stop()
    assert dev._buffers[3].started is False


def test_keyboard_device_accepts_plain_int_index(patched_ptb_linux):
    """Passing a plain integer device index continues to work as before."""
    _fake_kbs, fake_buffers = patched_ptb_linux

    dev = skb.KeyboardDevice(device=5, backend='ptb', waitForStart=True)

    assert dev._ids == [5]
    assert list(dev._buffers.keys()) == [5]
    assert fake_buffers.requested == [(5, 10000)]


def test_keyboard_device_accepts_list_of_dicts_and_ints(patched_ptb_linux):
    """Passing a list/tuple containing device dicts and ints extracts each index."""
    fake_kbs, fake_buffers = patched_ptb_linux

    dev = skb.KeyboardDevice(device=[fake_kbs[0], 5], backend='ptb', waitForStart=True)

    assert dev._ids == [3, 5]
    assert sorted(dev._buffers.keys()) == [3, 5]
    assert fake_buffers.requested == [(3, 10000), (5, 10000)]


def test_keyboard_device_accepts_dict_with_minus_one_index(patched_ptb_linux):
    """A dict with {'index': -1} behaves identically to device=-1."""
    _fake_kbs, fake_buffers = patched_ptb_linux

    dev = skb.KeyboardDevice(device={'index': -1}, backend='ptb', waitForStart=True)

    assert dev._ids == [3, 5]
    assert sorted(dev._buffers.keys()) == [3, 5]
    assert fake_buffers.requested == [(3, 10000), (5, 10000)]


def test_keyboard_device_rejects_dict_without_index(patched_ptb_linux):
    """A device dict missing 'index' raises a clear ValueError."""
    with pytest.raises(ValueError, match="index"):
        skb.KeyboardDevice(device={'product': 'No Index'}, backend='ptb', waitForStart=True)


def test_keyboard_device_rejects_list_dict_without_index(patched_ptb_linux):
    """A list containing a device dict missing 'index' raises ValueError."""
    with pytest.raises(ValueError, match="index"):
        skb.KeyboardDevice(device=[{'product': 'No Index'}], backend='ptb', waitForStart=True)
