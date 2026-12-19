from psychopy.hardware.base import BaseResponse, BaseResponseDevice
from psychopy.hardware.manager import DeviceManager


class _ValueResponse(BaseResponse):
    """Response comparable directly to its value for callback tests."""

    def __eq__(self, other):
        if isinstance(other, BaseResponse):
            return self.value == other.value
        return self.value == other


class _DummyResponseDevice(BaseResponseDevice, isBackend=True):
    """In-memory response device that does not register with DeviceManager."""

    responseClass = _ValueResponse

    def __init__(self, profile=None):
        super().__init__()
        self._test_profile = profile

    def getDeviceProfile(self):
        return self._test_profile

    def isSameDevice(self, other):
        return other is self

    @staticmethod
    def getAvailableDevices():
        return []


def test_check_callbacks_invokes_all_matching_callbacks():
    device = _DummyResponseDevice()
    calls = []

    device.registerCallback("go", lambda tag: calls.append(("first", tag)), args=("a",))
    device.registerCallback("stop", lambda: calls.append(("nonmatch",)))
    device.registerCallback(
        lambda msg: msg.value == "go",
        lambda tag, scale=1: calls.append(("second", tag, scale)),
        args=("b",),
        kwargs={"scale": 2},
    )
    device.registerCallback("go", lambda: calls.append(("third",)))

    msg = _ValueResponse(t=0.5, value="go", device=device)
    device.checkCallbacks(msg)

    assert calls == [
        ("first", "a"),
        ("second", "b", 2),
        ("third",),
    ]


def test_receive_message_triggers_all_matching_callbacks():
    device = _DummyResponseDevice()
    calls = []

    device.registerCallback("hit", lambda: calls.append(1))
    device.registerCallback("hit", lambda: calls.append(2))

    msg = _ValueResponse(t=1.0, value="hit", device=device)
    assert device.receiveMessage(msg) is True
    assert calls == [1, 2]


def test_check_callbacks_handles_mutation_during_dispatch():
    device = _DummyResponseDevice()
    calls = []

    def first_cb():
        calls.append("first")
        device.clearCallbacks()

    device.registerCallback("go", first_cb)
    device.registerCallback("go", lambda: calls.append("second"))

    device.checkCallbacks(_ValueResponse(t=0.1, value="go", device=device))

    assert calls == ["first", "second"]
    assert device.callbacks == []


def test_get_device_name_falls_back_when_profile_is_none():
    device = _DummyResponseDevice(profile=None)
    resp = BaseResponse(t=1.25, value="press", device=device)

    assert resp.getDeviceName() == "_DummyResponseDevice"
    assert "from _DummyResponseDevice" in repr(resp)


def test_get_device_name_handles_named_unnamed_and_missing_device():
    named_device = _DummyResponseDevice(profile={"deviceName": "LabBox"})
    unnamed_device = _DummyResponseDevice(profile={"index": 0})

    assert BaseResponse(t=0.1, value=1, device=None).getDeviceName() is None
    assert BaseResponse(t=0.1, value=1, device=object()).getDeviceName() is None
    assert BaseResponse(t=0.1, value=1, device=named_device).getDeviceName() == "LabBox"
    assert (
        BaseResponse(t=0.1, value=1, device=unnamed_device).getDeviceName()
        == "_DummyResponseDevice"
    )


def test_dummy_device_does_not_leak_into_device_manager():
    dummy_mro = f"{_DummyResponseDevice.__module__}.{_DummyResponseDevice.__name__}"
    assert dummy_mro not in DeviceManager.deviceClasses
    assert dummy_mro not in DeviceManager.deviceAliases.values()
    assert not any(isinstance(d, _DummyResponseDevice) for d in DeviceManager.devices.values())
