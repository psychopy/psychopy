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
