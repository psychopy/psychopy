import io

from psychopy import logging


def test_isEnabledFor():
    """A level is enabled when a target of the logger takes messages of that
    level, as only then are its messages kept."""
    logger = logging._Logger()
    logFile = logging.LogFile(io.StringIO(), level=logging.EXP, logger=logger)
    assert logging.isEnabledFor(logging.EXP, logger)
    assert logging.isEnabledFor(logging.WARNING, logger)
    assert not logging.isEnabledFor(logging.INFO, logger)
    # following the target's level
    logFile.setLevel(logging.WARNING)
    assert not logging.isEnabledFor(logging.EXP, logger)
    # agreeing with what's kept when logged
    logger.log("dropped", logging.EXP)
    logger.log("kept", logging.WARNING)
    assert [entry.message for entry in logger.toFlush] == ["kept"]


def test_isEnabledFor_follows_replaced_root(monkeypatch):
    """With no logger given, the root logger is the one at the time of the
    call, so a replaced root (e.g. by `useVersion` reloading this module from
    a version without `isEnabledFor`) is still followed."""
    newRoot = logging._Logger()
    monkeypatch.setattr(logging, 'root', newRoot)
    newRoot.lowestTarget = logging.EXP
    assert logging.isEnabledFor(logging.EXP)
    newRoot.lowestTarget = logging.WARNING
    assert not logging.isEnabledFor(logging.EXP)


def test_attribute_logged_only_if_kept():
    """An attribute change is only described (the reprs of its value and object
    made, which can be slow) and queued for the window's flip when a log would
    keep it."""
    from psychopy.tools.attributetools import logAttrib
    from psychopy.visual.window import Window

    reprs = []

    class Value:
        def __repr__(self):
            reprs.append('value')
            return "Value()"

    class FakeWin:
        def __init__(self):
            self._toLog = []

        def logOnFlip(self, msg, level, obj=None):
            return Window.logOnFlip(self, msg, level, obj=obj)

    class Stim:
        name = 'stim'
        autoLog = True

        def __init__(self):
            self.win = FakeWin()

        def __repr__(self):
            reprs.append('obj')
            return "Stim()"

    # only the targets of this test (e.g. not a console at EXP)
    targets = logging.root.targets
    logging.root.targets = []
    logging.root._calcLowestTarget()
    try:
        stim = Stim()
        logAttrib(stim, log=None, attrib='thing', value=Value())
        assert reprs == [] and stim.win._toLog == [], "described with no log to keep it"
        # (a log file takes EXP, so keeps it: it adds itself to the root logger)
        logging.LogFile(io.StringIO(), level=logging.EXP)
        logAttrib(stim, log=None, attrib='thing', value=Value())
        assert sorted(reprs) == ['obj', 'value']
        assert stim.win._toLog == [
            {'msg': "stim: thing = Value()", 'level': logging.EXP, 'obj': "Stim()"}]
    finally:
        logging.root.targets = targets
        logging.root._calcLowestTarget()
