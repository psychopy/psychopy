import ctypes
import pytest

from psychopy.hardware.triggerbox import parallel as trigger_mod
from psychopy.hardware.triggerbox.parallel import ParallelPortTrigger
from psychopy.parallel._dlportio import PParallelDLPortIO
from psychopy.parallel._inpout import PParallelInpOut
from psychopy.parallel._linux import PParallelLinux


class _FakePortDriver:
    """In-memory parallel port driver used to test ParallelPortTrigger."""

    def __init__(self, address):
        self.address = address
        self.data = 0
        self.pins = {}
        self.closed = False

    def setData(self, data):
        self.data = data

    def setPin(self, pinNumber, state):
        self.pins[pinNumber] = state

    def readPin(self, pinNumber):
        return self.pins.get(pinNumber, 0)

    def close(self):
        self.closed = True


def test_parallel_trigger_lifecycle_and_io(monkeypatch):
    monkeypatch.setattr(trigger_mod, "_openParallelPorts", {})
    monkeypatch.setattr(ParallelPortTrigger, "_setupPort", staticmethod(lambda: _FakePortDriver))

    trig = ParallelPortTrigger(portAddress=None)
    assert trig.isOpen is False

    # I/O methods must reject calls before the port is opened.
    with pytest.raises(RuntimeError):
        trig.setData(1)
    with pytest.raises(RuntimeError):
        trig.clearData()
    with pytest.raises(RuntimeError):
        trig.setPin(2, 1)
    with pytest.raises(RuntimeError):
        trig.readPin(2)

    # Hex string address conversion works while closed.
    trig.setPortAddress("0x0378")
    assert trig.portAddress == 0x0378

    trig.open()
    assert trig.isOpen is True
    assert 0x0378 in trigger_mod.getOpenParallelPorts()

    # Changing address while open must fail.
    with pytest.raises(RuntimeError):
        trig.setPortAddress(0x0278)

    trig.setData(42)
    assert trig._parallelPort.data == 42

    trig.setPin(3, 1)
    assert trig.readPin(3) == 1
    assert trig.getPin(3) == 1

    trig.clearData()
    assert trig._parallelPort.data == 0

    trig.close()
    assert trig.isOpen is False
    assert 0x0378 not in trigger_mod.getOpenParallelPorts()

    # Closing an already closed port is safe.
    trig.close()
    assert trig.isOpen is False


def test_parallel_trigger_close_after_close_all_and_del(monkeypatch):
    monkeypatch.setattr(trigger_mod, "_openParallelPorts", {})
    monkeypatch.setattr(ParallelPortTrigger, "_setupPort", staticmethod(lambda: _FakePortDriver))

    trig = ParallelPortTrigger(portAddress=0x0378)
    assert trig.isOpen is True
    assert trigger_mod.getOpenParallelPorts() == [0x0378]

    trigger_mod.closeAllParallelPorts()
    assert trigger_mod.getOpenParallelPorts() == []

    # Closing after the registry was cleared must not raise KeyError.
    trig.close()
    assert trig.isOpen is False

    # Opening again and invoking __del__ closes cleanly and removes from registry.
    trig.open()
    assert trig.isOpen is True
    assert trigger_mod.getOpenParallelPorts() == [0x0378]
    trig.__del__()
    assert trig.isOpen is False
    assert trigger_mod.getOpenParallelPorts() == []


def test_setup_port_linux_imports_psychopy_parallel_driver(monkeypatch):
    monkeypatch.setattr(trigger_mod.sys, "platform", "linux")
    driver_cls = ParallelPortTrigger._setupPort()
    assert driver_cls is PParallelLinux


@pytest.mark.parametrize(
    "available_dll,expected_cls",
    [
        ("inpoutx64", PParallelInpOut),
        ("dlportio", PParallelDLPortIO),
        (None, None),
    ],
)
def test_setup_port_windows_imports_psychopy_parallel_driver(
    monkeypatch, available_dll, expected_cls
):
    class _FakeWinDLL:
        def __getattr__(self, name):
            if name == available_dll:
                return object()
            # Match ctypes.LibraryLoader, which converts OSError to AttributeError.
            raise AttributeError(name)

    monkeypatch.setattr(trigger_mod.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "windll", _FakeWinDLL(), raising=False)

    driver_cls = ParallelPortTrigger._setupPort()
    assert driver_cls is expected_cls
