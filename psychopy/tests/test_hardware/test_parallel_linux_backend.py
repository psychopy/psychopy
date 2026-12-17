import ctypes
import platform
import pytest

from psychopy.hardware import parallel as parallel_mod
from psychopy.hardware.parallel import (
    ParallelDevice,
    _BaseParallelBackend,
    _DLPortIOParallelBackend,
    _InpOutParallelBackend,
    _LinuxParallelBackend,
)


class _FakeLinuxPort:
    """In-memory stand-in for pyparallel's Parallel object."""

    def __init__(self, initial_data=0):
        self.data = initial_data

    def setData(self, data):
        self.data = data

    def PPRDATA(self):
        return self.data


class _FakeInpOutDLL:
    """In-memory stand-in for inpout32/inpoutx64 exposing only Inp32/Out32."""

    def __init__(self):
        self.registers = {}

    def Inp32(self, address):
        return self.registers.get(address, 0)

    def Out32(self, address, value):
        self.registers[address] = value


def test_base_parallel_backend_method_signatures():
    base = _BaseParallelBackend(0x0378)
    with pytest.raises(NotImplementedError):
        base.setData(0)
    with pytest.raises(NotImplementedError):
        base.readData()


def test_linux_parallel_backend_read_and_write_data():
    fake_port = _FakeLinuxPort(initial_data=0b00001010)
    backend = _LinuxParallelBackend.__new__(_LinuxParallelBackend)
    _BaseParallelBackend.__init__(backend, address="/dev/parport0")
    backend.functions = fake_port

    assert backend.readData() == 0b00001010

    backend.setData(0b11000011)
    assert fake_port.data == 0b11000011
    assert backend.readData() == 0b11000011


def test_parallel_device_linux_end_to_end_dispatch_and_pins(monkeypatch):
    fake_port = _FakeLinuxPort(initial_data=0)

    def _fake_linux_init(self, address):
        _BaseParallelBackend.__init__(self, address=address)
        self.functions = fake_port

    monkeypatch.setattr(parallel_mod.sys, "platform", "linux")
    monkeypatch.setattr(parallel_mod, "_LinuxParallelBackend", _LinuxParallelBackend)
    monkeypatch.setattr(_LinuxParallelBackend, "__init__", _fake_linux_init)

    dev = ParallelDevice("/dev/parport0")
    assert isinstance(dev.backend, _LinuxParallelBackend)
    assert dev.getData() == 0

    dev.setPin(2, True)
    dev.setPin(5, True)
    assert dev.getPin(2) == 1
    assert dev.getPin(3) == 0
    assert dev.getPin(5) == 1
    assert dev.getData() == (1 << 0) | (1 << 3)

    dev.setPin(2, False)
    assert dev.getPin(2) == 0
    assert dev.getPin(5) == 1


def test_windows_parallel_device_fallback_and_inpout_io(monkeypatch):
    fake_inpout = _FakeInpOutDLL()

    class _FakeWinDLL:
        def __getattr__(self, name):
            if name == "inpoutx64":
                return fake_inpout
            if name == "dlportio":
                # Also expose dlportio to confirm ParallelDevice stops at the
                # first matching driver instead of overwriting self.backend.
                return object()
            raise AttributeError(name)

    monkeypatch.setattr(parallel_mod.sys, "platform", "win32")
    monkeypatch.setattr(parallel_mod, "_InpOutParallelBackend", _InpOutParallelBackend)
    monkeypatch.setattr(parallel_mod, "_DLPortIOParallelBackend", _DLPortIOParallelBackend)
    monkeypatch.setattr(ctypes, "windll", _FakeWinDLL(), raising=False)
    monkeypatch.setattr(platform, "architecture", lambda: ("64bit", "WindowsPE"))

    dev = ParallelDevice("0x0378")
    assert isinstance(dev.backend, _InpOutParallelBackend)
    assert dev.address == 0x0378

    dev.setData(0x5A)
    assert fake_inpout.registers[0x0378] == 0x5A
    assert dev.getData() == 0x5A


def test_windows_parallel_device_no_drivers_raises_system_error(monkeypatch):
    class _EmptyWinDLL:
        def __getattr__(self, name):
            raise AttributeError(name)

    monkeypatch.setattr(parallel_mod.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "windll", _EmptyWinDLL(), raising=False)

    with pytest.raises(SystemError, match="No parallel port drivers found"):
        ParallelDevice(0x0378)
