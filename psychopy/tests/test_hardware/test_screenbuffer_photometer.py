import numpy as np

from psychopy.hardware.photometer import ScreenBufferPhotometerDevice


class _DummyWin:
    """Minimal headless window stub for ScreenBufferPhotometerDevice tests."""

    def __init__(self, size=(800, 600), units="height"):
        self.size = np.array(size)
        self.units = units
        self.pixScaleFactor = 1.0
        self.monitor = None


def test_default_units_falls_back_to_window_units():
    win = _DummyWin(size=(800, 600), units="height")
    phot = ScreenBufferPhotometerDevice(win, pos=(0.1, -0.2), size=(0.05, 0.05))

    assert phot.units == "height"
    assert np.allclose(phot.pos, (0.1, -0.2))
    assert np.allclose(phot.size, (0.05, 0.05))


def test_empty_string_units_falls_back_to_window_units():
    win = _DummyWin(size=(800, 600), units="norm")
    phot = ScreenBufferPhotometerDevice(win, pos=(0.25, -0.5), size=(0.2, 0.2), units="")

    assert phot.units == "norm"
    assert np.allclose(phot.pos, (0.25, -0.5))
    assert np.allclose(phot.size, (0.2, 0.2))


def test_explicit_units_override_window_units():
    win = _DummyWin(size=(800, 600), units="height")
    phot = ScreenBufferPhotometerDevice(win, pos=(40, -20), size=(8, 8), units="pix")

    assert phot.units == "pix"
    assert np.allclose(phot.pos, (40, -20))
    assert np.allclose(phot.size, (8, 8))


def test_default_pos_and_size_accessible_with_default_units():
    win = _DummyWin(size=(800, 600), units="pix")
    phot = ScreenBufferPhotometerDevice(win)

    assert phot.units == "pix"
    assert phot.pos.shape == (2,)
    assert phot.size.shape == (2,)


def test_is_same_device_matches_instances_and_profile_dict():
    win = _DummyWin(size=(800, 600), units="pix")
    other_win = _DummyWin(size=(640, 480), units="pix")
    phot1 = ScreenBufferPhotometerDevice(win)
    phot2 = ScreenBufferPhotometerDevice(other_win)

    available = ScreenBufferPhotometerDevice.getAvailableDevices()
    assert len(available) == 1
    profile = available[0]

    assert phot1.isSameDevice(phot2) is True
    assert phot1.isSameDevice(profile) is True
    assert phot1 == profile
    assert phot1.isSameDevice({"deviceClass": ScreenBufferPhotometerDevice}) is True
    assert phot1.isSameDevice({"win": "session.win"}) is True
    assert phot1.isSameDevice({"win": win}) is True

    # Non-matching device profiles and objects must return False.
    assert phot1.isSameDevice({"deviceClass": "psychopy.hardware.keyboard.KeyboardDevice"}) is False
    assert (
        phot1.isSameDevice(
            {
                "deviceClass": "psychopy.hardware.lightsensor.ScreenBufferSampler",
                "win": "session.win",
            }
        )
        is False
    )
    assert phot1.isSameDevice({"win": other_win}) is False
    assert phot1.isSameDevice({}) is False
    assert phot1.isSameDevice(None) is False


def test_get_device_profile_returns_available_profile_dict():
    win = _DummyWin(size=(800, 600), units="pix")
    phot = ScreenBufferPhotometerDevice(win)

    profile = phot.getDeviceProfile()
    assert isinstance(profile, dict)
    assert profile["deviceName"] == "Photometer Emulator"
    assert profile["deviceClass"] == "psychopy.hardware.photometer.ScreenBufferPhotometerDevice"
    assert profile["win"] == "session.win"

    # PhotometerResponse.getDeviceName() now resolves the profile name cleanly.
    resp = phot.parseMessage(0.75)
    assert resp.getDeviceName() == "Photometer Emulator"
