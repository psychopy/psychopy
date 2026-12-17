#!/usr/bin/env python
# -*- coding: utf-8 -*-

from types import SimpleNamespace

import pytest

from psychopy.hardware import DeviceManager
from psychopy.hardware import serialdevice
from psychopy.hardware.serialdevice import SerialDevice, SerialOut


class _FakeSerial:
    """Minimal stand-in for serial.Serial for unit tests."""

    def __init__(self, port, **kwargs):
        self.port = port
        self.kwargs = kwargs
        self.timeout = kwargs.get("timeout")
        self._open = True
        self._read_chunks = []
        self._read_until_chunks = []

    def isOpen(self):
        return self._open

    def open(self):
        self._open = True

    def close(self):
        self._open = False

    def flushInput(self):
        pass

    def read(self, size=1):
        if self._read_chunks:
            return self._read_chunks.pop(0)
        return b""

    def read_until(self, expected=b"\n"):
        if self._read_until_chunks:
            return self._read_until_chunks.pop(0)
        return b""


@pytest.fixture
def isolated_serial(monkeypatch):
    created = []

    def fake_serial_ctor(port, **kwargs):
        inst = _FakeSerial(port, **kwargs)
        created.append(inst)
        return inst

    monkeypatch.setattr(serialdevice, "ports", {})
    monkeypatch.setattr(DeviceManager, "devices", {})
    monkeypatch.setattr(
        serialdevice, "serial", SimpleNamespace(Serial=fake_serial_ctor)
    )
    monkeypatch.setattr(serialdevice.time, "sleep", lambda _s: None)
    return created


def test_serialout_init_missing_device_name_raises_value_error(isolated_serial):
    with pytest.raises(ValueError, match="missing_dev"):
        SerialOut("missing_dev")

    dev = SerialDevice(port="COM3")
    DeviceManager.devices["registered_dev"] = dev
    out = SerialOut("registered_dev")
    assert out.device is dev


def test_serialout_getattr_delegates_and_raises_without_recursion(isolated_serial):
    dev = SerialDevice(port="COM3")
    dev.customAttr = "delegated_value"
    out = SerialOut(dev)

    assert out.customAttr == "delegated_value"
    assert out.eol == b"\n"

    with pytest.raises(AttributeError, match="nonexistentAttr"):
        _ = out.nonexistentAttr

    # Uninitialized SerialOut (no "device" in __dict__) must also raise AttributeError
    bare = SerialOut.__new__(SerialOut)
    with pytest.raises(AttributeError, match="anything"):
        _ = bare.anything


def test_serialout_awaitResponse_forwards_arguments(isolated_serial):
    dev = SerialDevice(port="COM3")
    out = SerialOut(dev)

    dev.com._read_chunks = [b"o"]
    dev.com._read_until_chunks = [b"k\n"]
    assert out.awaitResponse(multiline=False, timeout=0.5) == "ok\n"

    dev.com._read_chunks = [b"a"]
    dev.com._read_until_chunks = [b"\n", b"b", b""]
    assert out.awaitResponse(multiline=True, timeout=0.5) == ["a", "b"]


def test_serialout_isOpen_handles_property_and_callable(isolated_serial):
    dev = SerialDevice(port="COM3")
    out = SerialOut(dev)

    assert out.isOpen() is True
    dev.close()
    assert out.isOpen() is False
    dev.com = None
    assert out.isOpen() is None

    # Also support device implementations where isOpen is a callable method
    callable_dev = SimpleNamespace(isOpen=lambda: True)
    out_callable = SerialOut.__new__(SerialOut)
    out_callable.device = callable_dev
    assert out_callable.isOpen() is True


def test_serialdevice_new_positional_args_matches_existing(isolated_serial):
    dev1 = SerialDevice("COM3", 9600)
    assert dev1.portString == "COM3"

    # Multiple positional args must map port to arg[0] (not 'self') and baudrate to arg[1]
    dev_same_multi = SerialDevice("COM3", 115200)
    assert dev_same_multi is dev1

    # Single positional arg must also match existing device on COM3
    dev_same_single = SerialDevice("COM3")
    assert dev_same_single is dev1


def test_serialdevice_new_extra_positional_args_no_index_error(isolated_serial):
    # Subclass with *extra positional args must not raise IndexError in __new__
    class VarArgsSerialDevice(SerialDevice, isBackend=True):
        def __init__(self, port=None, *extra):
            self.extra = extra
            super().__init__(port=port)

    dev_extra = VarArgsSerialDevice("COM4", "a", "b")
    assert dev_extra.portString == "COM4"
    assert dev_extra.extra == ("a", "b")


if __name__ == "__main__":
    pytest.main()
