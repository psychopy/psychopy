import pytest

from psychopy.iohub.constants import EventConstants
from psychopy.iohub.devices.eventfilters import MovingWindowFilter, StampFilter


class _FakeEvent:
    """Minimal event schema for testing MovingWindowFilter in event-list mode."""

    CLASS_ATTRIBUTE_NAMES = ["event_id", "x"]


def test_stamp_filter_defaults_level_to_one():
    filt = StampFilter()
    assert filt._level == 1
    assert filt.sub_filter is None

    filt_none = StampFilter(level=None)
    assert filt_none._level == 1
    assert filt_none.sub_filter is None


@pytest.mark.parametrize(
    "triple,expected",
    [
        # Strictly increasing and decreasing monotonic triples keep e2 unchanged.
        ((1.0, 2.0, 10.0), 2.0),
        ((10.0, 2.0, 1.0), 2.0),
        # Constant and monotonic step plateaus keep e2 unchanged.
        ((5.0, 5.0, 5.0), 5.0),
        ((1.0, 1.0, 5.0), 1.0),
        ((1.0, 5.0, 5.0), 5.0),
        ((5.0, 5.0, 1.0), 5.0),
        ((5.0, 1.0, 1.0), 1.0),
        # Non-monotonic peaks and troughs replace e2 with (e1 + e3) / 2.
        ((1.0, 10.0, 1.0), 1.0),
        ((1.0, 10.0, 3.0), 2.0),
        ((10.0, 1.0, 10.0), 10.0),
        ((10.0, 1.0, 4.0), 7.0),
    ],
)
def test_stamp_filter_monotonic_vs_spike(triple, expected):
    filt = StampFilter(level=1)
    assert filt.add(triple[0]) is None
    assert filt.add(triple[1]) is None
    event, value = filt.add(triple[2])
    assert event is None
    assert value == pytest.approx(expected)


def test_stamp_filter_event_list_mode_inplace(monkeypatch):
    monkeypatch.setattr(EventConstants, "getClass", lambda _etype: _FakeEvent)
    filt = StampFilter(event_type=999, event_field_name="x", inplace=True)

    e0 = [1, 1.0]
    e1 = [2, 2.0]
    e2 = [3, 10.0]
    e3 = [4, 4.0]

    assert filt.add(e0) is None
    assert filt.add(e1) is None

    # Monotonic triple (1, 2, 10): center event e1 stays at 2.0.
    out_evt, out_val = filt.add(e2)
    assert out_evt is e1
    assert out_val == pytest.approx(2.0)
    assert e1[1] == pytest.approx(2.0)

    # Peak spike (2, 10, 4): center event e2 is replaced with (2 + 4) / 2 = 3.0.
    out_evt, out_val = filt.add(e3)
    assert out_evt is e2
    assert out_val == pytest.approx(3.0)
    assert e2[1] == pytest.approx(3.0)


@pytest.mark.parametrize(
    "knot_pos,length,expected_first_id,expected_second_id",
    [
        ("latest", 3, 102, 103),
        ("oldest", 3, 100, 101),
        ("center", 3, 101, 102),
        ("latest", 4, 103, 104),
        ("oldest", 4, 100, 101),
    ],
)
def test_moving_window_filter_knot_positions(
    monkeypatch, knot_pos, length, expected_first_id, expected_second_id
):
    monkeypatch.setattr(EventConstants, "getClass", lambda _etype: _FakeEvent)
    filt = MovingWindowFilter(
        length=length,
        knot_pos=knot_pos,
        event_type=999,
        event_field_name="x",
        inplace=False,
    )

    events = [[100 + i, float((i + 1) * 10)] for i in range(length + 1)]
    for evt in events[: length - 1]:
        assert filt.add(evt) is None

    first_evt, first_val = filt.add(events[length - 1])
    assert first_evt[0] == expected_first_id
    expected_first_mean = sum(e[1] for e in events[:length]) / length
    assert first_val == pytest.approx(expected_first_mean)

    second_evt, second_val = filt.add(events[length])
    assert second_evt[0] == expected_second_id
    expected_second_mean = sum(e[1] for e in events[1:length + 1]) / length
    assert second_val == pytest.approx(expected_second_mean)


def test_moving_window_filter_inplace_updates_selected_knot_event(monkeypatch):
    monkeypatch.setattr(EventConstants, "getClass", lambda _etype: _FakeEvent)

    latest_filt = MovingWindowFilter(
        length=3,
        knot_pos="latest",
        event_type=999,
        event_field_name="x",
        inplace=True,
    )
    e0, e1, e2 = [1, 10.0], [2, 20.0], [3, 30.0]
    latest_filt.add(e0)
    latest_filt.add(e1)
    out_evt, out_val = latest_filt.add(e2)
    assert out_evt is e2
    assert out_val == pytest.approx(20.0)
    assert e2[1] == pytest.approx(20.0)
    assert e0[1] == pytest.approx(10.0)

    oldest_filt = MovingWindowFilter(
        length=3,
        knot_pos="oldest",
        event_type=999,
        event_field_name="x",
        inplace=True,
    )
    f0, f1, f2 = [1, 10.0], [2, 20.0], [3, 30.0]
    oldest_filt.add(f0)
    oldest_filt.add(f1)
    out_evt, out_val = oldest_filt.add(f2)
    assert out_evt is f0
    assert out_val == pytest.approx(20.0)
    assert f0[1] == pytest.approx(20.0)
    assert f2[1] == pytest.approx(30.0)
