"""Headless tests for rapid/software mouse clicks in event, Slider, and ButtonStim."""

from types import SimpleNamespace

import numpy as np
import pytest

from psychopy import core, event
from psychopy.constants import NOT_STARTED, STARTED
from psychopy.visual.button import ButtonStim
from psychopy.visual.slider import Slider


@pytest.fixture(autouse=True)
def reset_event_mouse_globals():
    """Snapshot and restore global mouse state around every test."""
    orig_buttons = list(event.mouseButtons)
    orig_times = list(event.mouseTimes)
    has_counts = hasattr(event, '_mouseClickCounts')
    has_latched = hasattr(event, '_mousePressedSinceReset')
    orig_counts = list(event._mouseClickCounts) if has_counts else None
    orig_latched = list(event._mousePressedSinceReset) if has_latched else None

    event.mouseButtons[:] = [0, 0, 0]
    event.mouseTimes[:] = [0.0, 0.0, 0.0]
    for clk in event.mouseClick:
        clk.reset()
    if has_counts:
        event._mouseClickCounts[:] = [0, 0, 0]
    if has_latched:
        event._mousePressedSinceReset[:] = [0, 0, 0]

    yield

    event.mouseButtons[:] = orig_buttons
    event.mouseTimes[:] = orig_times
    if hasattr(event, '_mouseClickCounts'):
        event._mouseClickCounts[:] = orig_counts if orig_counts is not None else [0, 0, 0]
    if hasattr(event, '_mousePressedSinceReset'):
        event._mousePressedSinceReset[:] = (
            orig_latched if orig_latched is not None else [0, 0, 0]
        )


def _make_fake_pyglet_mouse(monkeypatch, on_dispatch=None):
    """Create a headless Mouse wired to a fake pyglet window dispatch loop."""
    win = SimpleNamespace(winType='pyglet', units='norm', size=np.array([128, 128]))

    def _dispatch():
        if on_dispatch is not None:
            on_dispatch()

    fake_handle = SimpleNamespace(dispatch_events=_dispatch)
    monkeypatch.setattr(event.pyglet, 'app', SimpleNamespace(windows=[fake_handle]))
    return event.Mouse(win=win)


def _make_bare_slider(mouse, contains_ref, pos_xy=(0.0, 0.0)):
    """Create a headless Slider shell suitable for getMouseResponses tests."""
    slider = object.__new__(Slider)
    slider.readOnly = False
    slider.mouse = mouse
    slider.mouse.getPos = lambda: pos_xy
    slider.units = 'norm'
    slider.ticks = np.array([1, 2, 3, 4, 5])
    slider.labels = None
    slider._style = 'rating'
    slider.granularity = 1.0
    slider.startValue = None
    slider._dragging = False
    slider._updateMarkerPos = False
    slider._mouseStateXY = None
    slider.history = []
    slider.rt = None
    slider.status = NOT_STARTED
    slider.autoLog = False
    slider.responseClock = core.Clock()
    slider.validArea = SimpleNamespace(
        contains=lambda obj, units=None: contains_ref[0]
    )
    slider._posToRating = lambda xy: 3.0 + float(xy[0]) * 2.0
    return slider


def _make_bare_button(mouse, contains_ref):
    """Create a headless ButtonStim shell suitable for isClicked tests."""
    btn = object.__new__(ButtonStim)
    btn._needVertexUpdate = False
    btn.listener = mouse
    btn.contains = lambda obj: contains_ref[0]
    btn.timesOn = []
    btn.timesOff = []
    btn.wasClicked = False
    return btn


def test_get_pressed_with_time_captures_quick_press_and_release(monkeypatch):
    """Issue #4786: Mouse.getPressed(getTime=True) reports clicks released before polling."""
    pending = [True]

    def _deliver_quick_click():
        if pending[0]:
            pending[0] = False
            event._onPygletMousePress(0, 0, event.LEFT, 0, emulated=True)
            event._onPygletMouseRelease(0, 0, event.LEFT, 0, emulated=True)

    mouse = _make_fake_pyglet_mouse(monkeypatch, on_dispatch=_deliver_quick_click)
    mouse.clickReset()

    # Live button state stays released after press+release
    assert mouse.getPressed(getTime=False) == [0, 0, 0]

    # Latched click-since-reset state reports button 0 and valid RT
    pressed, times = mouse.getPressed(getTime=True)
    assert pressed == [1, 0, 0]
    assert 0.0 <= times[0] < 1.0

    # Partial reset clears only the requested button
    event._onPygletMousePress(0, 0, event.RIGHT, 0, emulated=True)
    event._onPygletMouseRelease(0, 0, event.RIGHT, 0, emulated=True)
    mouse.clickReset(buttons=[0])
    pressed, times = mouse.getPressed(getTime=True)
    assert pressed == [0, 0, 1]
    assert times[0] == 0.0
    assert 0.0 <= times[2] < 1.0

    # Full reset clears all latched buttons
    mouse.clickReset()
    pressed, times = mouse.getPressed(getTime=True)
    assert pressed == [0, 0, 0]
    assert times == [0.0, 0.0, 0.0]


def test_glfw_mouse_button_records_monotonic_rt_and_latched_click(monkeypatch):
    """GLFW mouse press uses monotonic clock and latches quick press+release clicks."""
    fake_glfw = SimpleNamespace(
        PRESS=1,
        RELEASE=0,
        MOUSE_BUTTON_LEFT=0,
        MOUSE_BUTTON_MIDDLE=2,
        MOUSE_BUTTON_RIGHT=1,
        get_cursor_pos=lambda win_ptr: (10.0, 20.0),
        poll_events=lambda: None,
    )
    monkeypatch.setattr(event, 'glfw', fake_glfw, raising=False)
    monkeypatch.setattr(event, 'haveGLFW', True)

    win = SimpleNamespace(winType='glfw', units='norm', size=np.array([128, 128]))
    mouse = event.Mouse(win=win)
    mouse.clickReset()

    # Ensure core.getTime() and monotonic clock differ strongly so wrong clock is caught
    before_count = event._mouseClickCounts[0]
    event._onGLFWMouseButton(None, fake_glfw.MOUSE_BUTTON_LEFT, fake_glfw.PRESS, 0)
    event._onGLFWMouseButton(None, fake_glfw.MOUSE_BUTTON_LEFT, fake_glfw.RELEASE, 0)

    assert event._mouseClickCounts[0] == before_count + 1
    assert 0.0 <= event.mouseTimes[0] < 1.0
    assert mouse.getPressed(getTime=False) == [0, 0, 0]

    pressed, times = mouse.getPressed(getTime=True)
    assert pressed == [1, 0, 0]
    assert 0.0 <= times[0] < 1.0

    # Also verify middle and right buttons on GLFW
    event._onGLFWMouseButton(None, fake_glfw.MOUSE_BUTTON_MIDDLE, fake_glfw.PRESS, 0)
    event._onGLFWMouseButton(None, fake_glfw.MOUSE_BUTTON_MIDDLE, fake_glfw.RELEASE, 0)
    event._onGLFWMouseButton(None, fake_glfw.MOUSE_BUTTON_RIGHT, fake_glfw.PRESS, 0)
    event._onGLFWMouseButton(None, fake_glfw.MOUSE_BUTTON_RIGHT, fake_glfw.RELEASE, 0)
    pressed, times = mouse.getPressed(getTime=True)
    assert pressed == [1, 1, 1]
    assert 0.0 <= times[1] < 1.0
    assert 0.0 <= times[2] < 1.0


def test_slider_registers_software_click_within_single_frame(monkeypatch):
    """Issue #7031: Slider registers quick press+release clicks occurring in one frame."""
    pending = [False]

    def _deliver_click():
        if pending[0]:
            pending[0] = False
            event._onPygletMousePress(0, 0, event.LEFT, 0, emulated=True)
            event._onPygletMouseRelease(0, 0, event.LEFT, 0, emulated=True)

    mouse = _make_fake_pyglet_mouse(monkeypatch, on_dispatch=_deliver_click)
    inside = [True]
    slider = _make_bare_slider(mouse, inside, pos_xy=(0.5, 0.0))
    slider.reset()

    pending[0] = True
    result = slider.getMouseResponses()
    assert result == pytest.approx(4.0)
    assert slider.rating == pytest.approx(4.0)
    assert slider.markerPos == pytest.approx(4.0)
    assert slider._updateMarkerPos is True
    assert len(slider.history) == 1

    # Next poll with no new click must not duplicate the rating
    assert slider.getMouseResponses() is None
    assert len(slider.history) == 1


def test_slider_ignores_outside_and_pre_reset_clicks_and_keeps_drag(monkeypatch):
    """Slider ignores outside/pre-reset software clicks and preserves drag-release."""
    mouse = _make_fake_pyglet_mouse(monkeypatch)
    inside = [True]
    slider = _make_bare_slider(mouse, inside, pos_xy=(0.0, 0.0))

    # Click occurring before reset must not be registered after reset
    event._onPygletMousePress(0, 0, event.LEFT, 0, emulated=True)
    event._onPygletMouseRelease(0, 0, event.LEFT, 0, emulated=True)
    slider.reset()
    assert slider.getMouseResponses() is None
    assert slider.rating is None

    # Click occurring outside validArea is consumed and ignored
    inside[0] = False
    event._onPygletMousePress(0, 0, event.LEFT, 0, emulated=True)
    event._onPygletMouseRelease(0, 0, event.LEFT, 0, emulated=True)
    assert slider.getMouseResponses() is None
    assert slider.rating is None

    # Moving inside afterward without a new click does not trigger a rating
    inside[0] = True
    assert slider.getMouseResponses() is None
    assert slider.rating is None

    # Standard drag records rating once on release
    event._onPygletMousePress(0, 0, event.LEFT, 0, emulated=True)
    assert slider.getMouseResponses() is None
    assert slider._dragging is True
    assert slider.rating is None

    event._onPygletMouseRelease(0, 0, event.LEFT, 0, emulated=True)
    assert slider.getMouseResponses() == pytest.approx(3.0)
    assert slider.rating == pytest.approx(3.0)
    assert len(slider.history) == 1


def test_button_is_clicked_detects_software_click_and_resets_cleanly(monkeypatch):
    """Issue #7031: ButtonStim.isClicked detects quick press+release clicks."""
    pending = [False]

    def _deliver_click():
        if pending[0]:
            pending[0] = False
            event._onPygletMousePress(0, 0, event.LEFT, 0, emulated=True)
            event._onPygletMouseRelease(0, 0, event.LEFT, 0, emulated=True)

    mouse = _make_fake_pyglet_mouse(monkeypatch, on_dispatch=_deliver_click)
    inside = [True]
    btn = _make_bare_button(mouse, inside)
    btn.reset()
    assert btn.wasClicked is False
    assert btn.isClicked is False

    # Software click inside button triggers isClicked once
    pending[0] = True
    assert btn.isClicked is True
    assert btn.isClicked is False

    # Software click outside button is consumed and returns False
    inside[0] = False
    pending[0] = True
    assert btn.isClicked is False
    inside[0] = True
    assert btn.isClicked is False

    # Click prior to reset does not leak into next routine
    event._onPygletMousePress(0, 0, event.RIGHT, 0, emulated=True)
    event._onPygletMouseRelease(0, 0, event.RIGHT, 0, emulated=True)
    btn.reset()
    assert btn.wasClicked is False
    assert btn.isClicked is False

    # Bare object without _lastClickCounts does not raise AttributeError
    bare_btn = _make_bare_button(mouse, [True])
    assert bare_btn.isClicked is False


def test_button_builder_double_read_and_reset_flushes_queued_clicks(monkeypatch):
    """ButtonStim handles Builder double-reads and flushes pre-reset queued clicks."""
    queued = [True]

    def _deliver():
        if queued[0]:
            queued[0] = False
            event._onPygletMousePress(0, 0, event.LEFT, 0, emulated=True)
            event._onPygletMouseRelease(0, 0, event.LEFT, 0, emulated=True)

    mouse = _make_fake_pyglet_mouse(monkeypatch, on_dispatch=_deliver)
    btn = _make_bare_button(mouse, [True])
    btn.status = STARTED

    # Queued rapid click from a prior routine is flushed during reset()
    btn.reset()
    assert btn.wasClicked is False
    assert btn.isClicked is False

    def _run_builder_frame(t):
        if btn.isClicked:
            if not btn.wasClicked:
                btn.timesOn.append(t)
                btn.timesOff.append(t)
            elif len(btn.timesOff):
                btn.timesOff[-1] = t
        btn.wasClicked = btn.isClicked and btn.status == STARTED

    # Mid-frame race: click arrives between first isClicked (False) and wasClicked update
    def _deliver_on_second_call():
        if queued[0]:
            queued[0] = False
            event._onPygletMousePress(0, 0, event.LEFT, 0, emulated=True)
            event._onPygletMouseRelease(0, 0, event.LEFT, 0, emulated=True)

    call_no = [0]

    def _race_dispatch():
        call_no[0] += 1
        if call_no[0] == 2:
            _deliver_on_second_call()

    race_mouse = _make_fake_pyglet_mouse(monkeypatch, on_dispatch=_race_dispatch)
    btn.listener = race_mouse
    queued[0] = False
    btn.reset()
    call_no[0] = 0
    queued[0] = True

    _run_builder_frame(0.1)
    assert btn.wasClicked is False
    # Queued mid-frame click is delivered on the next frame without getting lost
    _run_builder_frame(0.2)
    assert btn.timesOn == [0.2]
    assert btn.wasClicked is False

    # Normal sustained physical hold sets wasClicked True and does not double-fire
    event._onPygletMousePress(0, 0, event.LEFT, 0, emulated=True)
    _run_builder_frame(0.3)
    assert btn.timesOn == [0.2, 0.3]
    assert btn.wasClicked is True
    _run_builder_frame(0.4)
    assert btn.timesOn == [0.2, 0.3]
    assert btn.timesOff[-1] == 0.4
    event._onPygletMouseRelease(0, 0, event.LEFT, 0, emulated=True)
    _run_builder_frame(0.5)
    assert btn.wasClicked is False

    # Single-read loop (DropDownCtrl.draw / Coder pattern) fires exactly once per rapid click
    single_mouse = _make_fake_pyglet_mouse(monkeypatch)
    single_btn = _make_bare_button(single_mouse, [True])
    single_btn.reset()
    triggers = 0
    event._onPygletMousePress(0, 0, event.LEFT, 0, emulated=True)
    event._onPygletMouseRelease(0, 0, event.LEFT, 0, emulated=True)
    for _ in range(6):
        if single_btn.isClicked:
            if not single_btn.wasClicked:
                triggers += 1
            single_btn.wasClicked = True
        else:
            single_btn.wasClicked = False
    assert triggers == 1
    assert single_btn.wasClicked is False


def test_slider_ignores_readonly_unreset_queued_and_pre_onset_clicks(monkeypatch):
    """Slider ignores prior, readOnly, queued pre-reset, and delayed pre-onset clicks."""
    # Prior session click before a bare/un-reset slider exists must not record
    event._onPygletMousePress(0, 0, event.LEFT, 0, emulated=True)
    event._onPygletMouseRelease(0, 0, event.LEFT, 0, emulated=True)
    mouse = _make_fake_pyglet_mouse(monkeypatch)
    slider = _make_bare_slider(mouse, [True], pos_xy=(0.0, 0.0))
    assert slider.getMouseResponses() is None
    assert slider.rating is None

    # Clicks while readOnly=True are consumed so re-enabling does not fire a phantom rating
    slider.reset()
    slider.readOnly = True
    event._onPygletMousePress(0, 0, event.LEFT, 0, emulated=True)
    event._onPygletMouseRelease(0, 0, event.LEFT, 0, emulated=True)
    assert slider.getMouseResponses() is None
    slider.readOnly = False
    assert slider.getMouseResponses() is None
    assert slider.rating is None

    # Queued undispatched rapid click from a previous routine is flushed by reset()
    queued = [True]

    def _deliver_queued():
        if queued[0]:
            queued[0] = False
            event._onPygletMousePress(0, 0, event.LEFT, 0, emulated=True)
            event._onPygletMouseRelease(0, 0, event.LEFT, 0, emulated=True)

    q_mouse = _make_fake_pyglet_mouse(monkeypatch, on_dispatch=_deliver_queued)
    q_slider = _make_bare_slider(q_mouse, [True], pos_xy=(0.0, 0.0))
    q_slider.reset()
    assert q_slider.getMouseResponses() is None
    assert q_slider.rating is None

    # Click occurring between reset() and delayed first draw() is flushed on onset
    q_slider.reset()
    q_slider.line = SimpleNamespace(draw=lambda: None)
    q_slider.tickLines = SimpleNamespace(draw=lambda: None)
    q_slider.marker = SimpleNamespace(pos=(0.0, 0.0), draw=lambda: None)
    q_slider._ratingToPos = lambda r: (0.0, 0.0)
    q_slider.labelObjs = []
    q_slider.markerPos = None
    q_slider.win = SimpleNamespace(callOnFlip=lambda fn: None)
    event._onPygletMousePress(0, 0, event.LEFT, 0, emulated=True)
    event._onPygletMouseRelease(0, 0, event.LEFT, 0, emulated=True)
    q_slider.draw()
    assert q_slider.status == STARTED
    assert q_slider.rating is None

    # Click after onset records normally
    event._onPygletMousePress(0, 0, event.LEFT, 0, emulated=True)
    event._onPygletMouseRelease(0, 0, event.LEFT, 0, emulated=True)
    q_slider.draw()
    assert q_slider.rating == pytest.approx(3.0)

    # Assigning slider.autoDraw = True directly also flushes pre-onset clicks
    ad_slider = _make_bare_slider(_make_fake_pyglet_mouse(monkeypatch), [True], pos_xy=(0.0, 0.0))
    ad_slider.line = SimpleNamespace(draw=lambda: None)
    ad_slider.tickLines = SimpleNamespace(draw=lambda: None)
    ad_slider.marker = SimpleNamespace(pos=(0.0, 0.0), draw=lambda: None)
    ad_slider._ratingToPos = lambda r: (0.0, 0.0)
    ad_slider.labelObjs = []
    ad_slider.markerPos = None
    ad_slider.depth = 0
    ad_slider.win = SimpleNamespace(
        _toDraw=[],
        _toDrawDepths=[],
        addEditable=lambda s: None,
        removeEditable=lambda s: None,
        callOnFlip=lambda fn: None,
    )
    ad_slider.reset()
    event._onPygletMousePress(0, 0, event.LEFT, 0, emulated=True)
    event._onPygletMouseRelease(0, 0, event.LEFT, 0, emulated=True)
    ad_slider.autoDraw = True
    ad_slider.draw()
    assert ad_slider.rating is None
    event._onPygletMousePress(0, 0, event.LEFT, 0, emulated=True)
    event._onPygletMouseRelease(0, 0, event.LEFT, 0, emulated=True)
    ad_slider.draw()
    assert ad_slider.rating == pytest.approx(3.0)
