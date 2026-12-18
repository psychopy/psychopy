import inspect
import sys
import types
from pathlib import Path

import pytest

from psychopy import core, session
from psychopy.hardware.manager import DeviceManager


class _DummyWindow:
    """Minimal stand-in for psychopy.visual.Window for headless Session tests."""

    def __init__(self):
        self.title = ""
        self.color = None
        self._closed = False
        self.messages = []
        self.stashed = 0
        self.retrieved = 0

    def hideMessage(self):
        pass

    def showMessage(self, msg):
        self.messages.append(msg)

    def flip(self):
        pass

    def stashAutoDraw(self):
        self.stashed += 1

    def retrieveAutoDraw(self):
        self.retrieved += 1

    def close(self):
        self._closed = True


class _DummyExpHandler:
    """Minimal ExperimentHandler stand-in for Session.runExperiment tests."""

    def __init__(self, extraInfo=None):
        self.name = None
        self.status = 0
        self.extraInfo = {} if extraInfo is None else extraInfo


@pytest.fixture
def make_session(tmp_path, monkeypatch):
    """Create Session instances in tmp_path and restore all global state after the test."""
    monkeypatch.chdir(tmp_path)

    orig_sys_path = list(sys.path)
    orig_modules = set(sys.modules)
    orig_devices = DeviceManager.devices.copy()
    orig_aliases = DeviceManager.deviceAliases.copy()
    orig_listener_active = session.listenerLoop._active

    # Pre-register a dummy defaultKeyboard so Session.__init__ does not try to
    # initialize real OS keyboard/ioHub backends in headless CI environments.
    DeviceManager.devices["defaultKeyboard"] = object()

    created_sessions = []

    def _factory(**kwargs):
        root = kwargs.pop("root", tmp_path)
        sess = session.Session(root=root, **kwargs)
        created_sessions.append(sess)
        return sess

    try:
        yield _factory
    finally:
        # Flush, detach, and close every log file opened during the test.
        for sess in created_sessions:
            log_file = getattr(sess, "logFile", None)
            if log_file is not None:
                log_file.logger.flush()
                log_file.logger.removeTarget(log_file)
                stream = getattr(log_file, "stream", None)
                if hasattr(stream, "close") and not stream.closed:
                    stream.close()

        # Restore global listener loop state.
        session.listenerLoop._active = orig_listener_active

        # Restore DeviceManager registries.
        DeviceManager.devices.clear()
        DeviceManager.devices.update(orig_devices)
        DeviceManager.deviceAliases.clear()
        DeviceManager.deviceAliases.update(orig_aliases)

        # Remove any temporary experiment modules imported during the test.
        for mod_name in set(sys.modules) - orig_modules:
            if mod_name.startswith("psychopy_session_test_pkg_"):
                sys.modules.pop(mod_name, None)

        # Restore sys.path entries modified by Session.__init__.
        sys.path[:] = orig_sys_path


def test_session_clock_preserves_requested_format(make_session):
    """Session.sessionClock should use the same format as Session.experimentClock."""
    sess_iso = make_session(clock="iso")
    assert sess_iso.experimentClock.format is str
    assert sess_iso.sessionClock.format is str
    assert isinstance(sess_iso.sessionClock.getTime().resolve(), str)

    custom_fmt = "%Y-%m-%d_%H-%M-%S"
    sess_custom = make_session(clock=custom_fmt)
    assert sess_custom.experimentClock.format == custom_fmt
    assert sess_custom.sessionClock.format == custom_fmt

    sess_float = make_session(clock="float")
    assert sess_float.experimentClock.format is float
    assert sess_float.sessionClock.format is float

    sess_none = make_session(clock=None)
    assert sess_none.experimentClock.format is float
    assert sess_none.sessionClock.format is float

    existing_clock = core.Clock(format="%H:%M:%S")
    sess_existing = make_session(clock=existing_clock)
    assert sess_existing.experimentClock is existing_clock
    assert sess_existing.sessionClock.format == "%H:%M:%S"


def test_add_experiment_default_key_used_for_experiment_objects_py(make_session, tmp_path):
    """addExperiment(file, key=None) should store experimentObjects under the derived key."""
    pkg_dir = tmp_path / "psychopy_session_test_pkg_py"
    pkg_dir.mkdir()
    exp_file = pkg_dir / "demo_exp.py"
    exp_file.write_text("expInfo = {'participant': ''}\n", encoding="utf8")

    sess = make_session(root=tmp_path)
    assert sess.addExperiment(exp_file) is True

    expected_key = str(Path("psychopy_session_test_pkg_py") / "demo_exp.py")
    assert None not in sess.experimentObjects
    assert expected_key in sess.experimentObjects
    assert sess.experimentObjects[expected_key] is None
    assert expected_key in sess.experiments


def test_add_experiment_default_key_used_for_experiment_objects_psyexp(
    make_session, tmp_path, monkeypatch
):
    """addExperiment on a .psyexp file with key=None should store the Experiment under the key."""
    pkg_dir = tmp_path / "psychopy_session_test_pkg_psyexp"
    pkg_dir.mkdir()
    psyexp_file = pkg_dir / "demo_builder.psyexp"
    psyexp_file.write_text("<PsychoPy2experiment/>", encoding="utf8")

    class _FakeParam:
        def __init__(self):
            self.val = "2024.1.0"

    class _FakeSettings:
        def __init__(self):
            self.params = {"Use version": _FakeParam()}

    class _FakeExperiment:
        def __init__(self):
            self.settings = _FakeSettings()
            self.loaded_from = None

        def loadFromXML(self, path):
            self.loaded_from = Path(path)

        def writeScript(self, target="PsychoPy"):
            return "expInfo = {'participant': 'p1'}\n"

        def getRequiredDeviceNames(self):
            return ["respBox"]

    monkeypatch.setattr(session.experiment, "Experiment", _FakeExperiment)

    sess = make_session(root=tmp_path)
    assert sess.addExperiment(psyexp_file) is True

    expected_key = str(Path("psychopy_session_test_pkg_psyexp") / "demo_builder.psyexp")
    assert None not in sess.experimentObjects
    assert isinstance(sess.experimentObjects[expected_key], _FakeExperiment)
    assert sess.getRequiredDeviceNamesFromExperiment(expected_key) == ["respBox"]


def test_get_current_exp_info_item_handles_list_and_tuple_keys(make_session):
    """getCurrentExpInfoItem should accept list and tuple key sequences without TypeError."""
    sess = make_session()
    assert sess.getCurrentExpInfoItem("participant") is False

    sess.currentExperiment = _DummyExpHandler(
        extraInfo={"participant": "p01", "session": "002", "group": "A"}
    )

    assert sess.getCurrentExpInfoItem("participant") == "p01"
    assert sess.getCurrentExpInfoItem("nonexistent") is False
    assert sess.getCurrentExpInfoItem(["participant", "session"]) == {
        "participant": "p01",
        "session": "002",
    }
    assert sess.getCurrentExpInfoItem(("participant", "group")) == {
        "participant": "p01",
        "group": "A",
    }


def _make_fake_exp_module(on_run):
    """Build a minimal experiment module with the callbacks expected by Session.runExperiment."""
    mod = types.ModuleType("fake_session_exp")
    mod.expInfo = {"participant": "p01"}
    mod.saved = []

    def setupData(expInfo, dataDir):
        return _DummyExpHandler(extraInfo=expInfo)

    def setupWindow(expInfo, win):
        return win

    def run(expInfo, thisExp, win, globalClock, thisSession):
        on_run(expInfo, thisExp, win, globalClock, thisSession)

    def saveData(thisExp):
        mod.saved.append(thisExp)

    mod.setupData = setupData
    mod.setupWindow = setupWindow
    mod.run = run
    mod.saveData = saveData
    return mod


def test_run_experiment_resumes_active_listener_loop(make_session):
    """runExperiment should pause an active listenerLoop during the run and resume it afterward."""
    win = _DummyWindow()
    sess = make_session(win=win)
    active_during_run = []

    def _run_ok(expInfo, thisExp, win, globalClock, thisSession):
        active_during_run.append(session.listenerLoop._active)

    sess.experiments["ok_exp"] = _make_fake_exp_module(_run_ok)
    session.listenerLoop._active = True

    assert sess.runExperiment("ok_exp") is True
    assert active_during_run == [False]
    assert session.listenerLoop._active is True


def test_run_experiment_resumes_active_listener_loop_on_error(make_session):
    """runExperiment should still resume an active listenerLoop if the experiment raises."""
    win = _DummyWindow()
    sess = make_session(win=win)

    def _run_fail(expInfo, thisExp, win, globalClock, thisSession):
        assert session.listenerLoop._active is False
        raise RuntimeError("simulated experiment failure")

    sess.experiments["fail_exp"] = _make_fake_exp_module(_run_fail)
    session.listenerLoop._active = True

    with pytest.raises(RuntimeError, match="simulated experiment failure"):
        sess.runExperiment("fail_exp")

    assert session.listenerLoop._active is True


def test_run_experiment_keeps_paused_listener_loop_paused(make_session):
    """runExperiment should not activate a listenerLoop that was already paused beforehand."""
    win = _DummyWindow()
    sess = make_session(win=win)

    def _run_ok(expInfo, thisExp, win, globalClock, thisSession):
        assert session.listenerLoop._active is False

    sess.experiments["paused_exp"] = _make_fake_exp_module(_run_ok)
    session.listenerLoop._active = False

    assert sess.runExperiment("paused_exp") is True
    assert session.listenerLoop._active is False


def test_add_keyboard_from_params_uses_device_manager_add_device(make_session, monkeypatch):
    """addKeyboardFromParams should register KeyboardDevice via DeviceManager.addDevice."""
    sess = make_session()
    real_signature = inspect.signature(DeviceManager.addDevice)
    calls = []

    def _fake_add_device(*args, **kwargs):
        # Validate that arguments match the real DeviceManager.addDevice signature.
        bound = real_signature.bind(*args, **kwargs)
        bound.apply_defaults()
        calls.append(dict(bound.arguments))
        return object()

    monkeypatch.setattr(DeviceManager, "addDevice", staticmethod(_fake_add_device))

    params = {"bufferSize": 512, "waitForStart": True}
    assert sess.addKeyboardFromParams("respKeyboard", params) is True
    assert len(calls) == 1
    assert calls[0]["deviceClass"] == "psychopy.hardware.keyboard.KeyboardDevice"
    assert calls[0]["deviceName"] == "respKeyboard"
    assert calls[0]["kwargs"] == {"bufferSize": 512, "waitForStart": True}

    assert sess.addKeyboardFromParams("emptyKeyboard", {}) is True
    assert len(calls) == 2
    assert calls[1]["deviceName"] == "emptyKeyboard"
    assert calls[1]["kwargs"] == {}
