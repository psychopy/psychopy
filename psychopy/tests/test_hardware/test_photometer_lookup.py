import pytest

from psychopy import hardware
from psychopy.hardware.photometer import ScreenBufferPhotometerDevice


@pytest.mark.parametrize(
    "query",
    [
        "ScreenBufferPhotometerDevice",
        "screenbufferphotometerdevice",
        "SCREENBUFFERPHOTOMETERDEVICE",
        "screenBufferPhotometerDevice",
    ],
)
def test_get_photometer_by_name_matches_builtin_case_insensitively(query):
    result = hardware.getPhotometerByName(query)
    assert result is ScreenBufferPhotometerDevice


def test_get_photometer_by_name_matches_key_driver_for_and_long_name(monkeypatch):
    class _FakeColorCAL:
        driverFor = ["colorcal", "CRS_ColorCAL"]
        longName = "CRS ColorCAL"

    class _FakeS470:
        pass

    monkeypatch.setattr(
        hardware,
        "getAllPhotometers",
        lambda: {"ColorCAL": _FakeColorCAL, "S470": _FakeS470},
    )

    assert hardware.getPhotometerByName("S470") is _FakeS470
    assert hardware.getPhotometerByName("s470") is _FakeS470
    assert hardware.getPhotometerByName("ColorCAL") is _FakeColorCAL
    assert hardware.getPhotometerByName("colorcal") is _FakeColorCAL
    assert hardware.getPhotometerByName("crs_colorcal") is _FakeColorCAL
    assert hardware.getPhotometerByName("CRS ColorCAL") is _FakeColorCAL
    assert hardware.getPhotometerByName("crs colorcal") is _FakeColorCAL


def test_get_photometer_by_name_unknown_returns_none():
    assert hardware.getPhotometerByName("NoSuchPhotometer") is None
    assert hardware.getPhotometerByName(None) is None
    assert hardware.getPhotometerByName("") is None


def test_get_photometer_by_name_empty_string_and_str_driver_for(monkeypatch):
    class _FakeSerialPhotom:
        longName = ""
        driverFor = "pr650"

    monkeypatch.setattr(
        hardware,
        "getAllPhotometers",
        lambda: {"SerialPhotom": _FakeSerialPhotom},
    )

    assert hardware.getPhotometerByName("") is None
    assert hardware.getPhotometerByName("p") is None
    assert hardware.getPhotometerByName("pr650") is _FakeSerialPhotom
    assert hardware.getPhotometerByName("PR650") is _FakeSerialPhotom
