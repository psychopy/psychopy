# -*- coding: utf-8 -*-
"""Regression tests for bug fixes in psychopy.data.trial."""

import csv
import numpy as np
import pytest

from psychopy.data.trial import Trial, TrialHandler, TrialHandler2, TrialHandlerExt


def test_trialhandler2_cueTrial_with_int():
    """Verify TrialHandler2.cueTrial(int) replays an elapsed trial and rejects invalid indices."""
    conditions = [{'cond': 'A'}, {'cond': 'B'}, {'cond': 'C'}]
    trials = TrialHandler2(conditions, nReps=1, method='sequential', autoLog=True)

    # No trials elapsed yet -> any int index must raise IndexError
    with pytest.raises(IndexError):
        trials.cueTrial(0)
    with pytest.raises(IndexError):
        trials.cueTrial(-1)

    t0 = next(trials)
    assert t0['cond'] == 'A'
    trials.addData('rt', 0.11)
    t1 = next(trials)
    assert t1['cond'] == 'B'
    trials.addData('rt', 0.22)
    assert len(trials.elapsedTrials) == 1

    # Negative, out-of-range, and non-Trial/dict/int arguments must fail clearly
    with pytest.raises(IndexError):
        trials.cueTrial(-1)
    with pytest.raises(IndexError):
        trials.cueTrial(1)
    with pytest.raises(TypeError):
        trials.cueTrial(True)
    with pytest.raises(TypeError):
        trials.cueTrial("bad")

    # Replay elapsed trial 0 ('A') next as an independent copy, before remaining trial 'C'
    trials.cueTrial(0)
    replayed = next(trials)
    assert replayed['cond'] == 'A'
    assert replayed is not t0
    trials.addData('rt', 0.99)
    assert t0['rt'] == 0.11
    assert replayed['rt'] == 0.99
    following = next(trials)
    assert following['cond'] == 'C'


def test_trialhandler2_cueTrial_with_dict_and_before_iteration():
    """Verify TrialHandler2.cueTrial(dict) works before iteration and with serialized dicts."""
    conditions = [{'cond': 'A'}, {'cond': 'B'}]
    trials = TrialHandler2(conditions, nReps=1, method='sequential', autoLog=True)

    # Calling cueTrial before first iteration (when upcomingTrials is None)
    trials.cueTrial({'cond': 'EXTRA'})
    first = next(trials)
    assert isinstance(first, Trial)
    assert first['cond'] == 'EXTRA'

    second = next(trials)
    assert second['cond'] == 'A'

    # Calling cueTrial with Trial.getDict() serialized representation
    trials.cueTrial(second.getDict())
    replayed = next(trials)
    assert isinstance(replayed, Trial)
    assert replayed['cond'] == 'A'
    assert replayed.thisIndex == second.thisIndex

    last = next(trials)
    assert last['cond'] == 'B'


def test_trialhandler2_cueTrial_with_Trial_instance():
    """Verify TrialHandler2.cueTrial(Trial) queues the Trial instance without re-wrapping."""
    conditions = [{'cond': 'A'}, {'cond': 'B'}]
    trials = TrialHandler2(conditions, nReps=1, method='sequential', autoLog=True)

    first = next(trials)
    assert first['cond'] == 'A'

    custom = Trial(
        trials,
        thisN=99,
        thisRepN=0,
        thisTrialN=0,
        thisIndex=0,
        data={'cond': 'CUSTOM'},
    )
    trials.cueTrial(custom)

    queued = next(trials)
    assert queued is custom
    assert queued['cond'] == 'CUSTOM'

    remaining = next(trials)
    assert remaining['cond'] == 'B'


@pytest.mark.parametrize('method', ['sequential', 'fullRandom'])
def test_trialhandlerext_weighted_saveAsWideText(tmp_path, method):
    """Verify TrialHandlerExt.saveAsWideText indexes weighted trial data using trep."""
    conditions = [
        {'cond': 'A', 'weight': 2},
        {'cond': 'B', 'weight': 3},
    ]
    trials = TrialHandlerExt(
        conditions,
        nReps=2,
        method=method,
        seed=42,
        autoLog=False,
    )

    recorded = []
    for idx, thisTrial in enumerate(trials):
        label = f"{thisTrial['cond']}_{idx}"
        trials.addData('val', idx)
        trials.addData('label', label)
        recorded.append((idx + 1, thisTrial['cond'], idx, label))

    outPath = tmp_path / f"wide_{method}.csv"
    trials.saveAsWideText(str(outPath), delim=',', appendFile=False)

    with open(outPath, 'r', encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))

    assert len(rows) == len(recorded) == 10
    for row, (expTrialNum, expCond, expVal, expLabel) in zip(rows, recorded):
        assert int(row['TrialNumber']) == expTrialNum
        assert row['cond'] == expCond
        assert float(row['val']) == float(expVal)
        assert row['label'] == expLabel


def test_trialhandlerext_pos_in_data_handler_without_weights():
    """Verify TrialHandlerExt current/next position helpers work when trialWeights is None."""
    conditions = [{'cond': 'A'}, {'cond': 'B'}]
    trials = TrialHandlerExt(conditions, nReps=2, method='sequential', autoLog=False)

    assert trials.getNextTrialPosInDataHandler() == [0, 0]
    assert trials.getCurrentTrialPosInDataHandler() == [0, -1]

    expected = [
        ([0, 0], [0, 1]),
        ([1, 0], [1, 1]),
        ([0, 1], [0, 2]),
        ([1, 1], [1, 2]),
    ]
    for expCurr, expNext in expected:
        next(trials)
        assert trials.getCurrentTrialPosInDataHandler() == expCurr
        assert trials.getNextTrialPosInDataHandler() == expNext


def test_trialhandler_addData_forwards_position():
    """Verify TrialHandler.addData() forwards explicit position to DataHandler.add()."""
    conditions = [{'cond': 'A'}, {'cond': 'B'}]
    trials = TrialHandler(conditions, nReps=2, method='sequential', autoLog=False)

    next(trials)  # current position is [0, 0]
    trials.addData('score', 42.0, position=[1, 1])

    assert trials.data['score'][1, 1] == 42.0
    assert bool(trials.data['score'].mask[0, 0]) is True


def test_trialhandler2_createOutputArray_preserves_string_none():
    """Verify TrialHandler2._createOutputArray() does not strip 'None' from string arrays."""
    trials = TrialHandler2([{'cond': 'A'}], nReps=1, method='sequential', autoLog=False)
    for _ in trials:
        trials.addData('strArr', np.array(['None', 'NoneType']))
        trials.addData('numArr', np.ma.array([1.0, 2.0], mask=[False, True]))

    lines = trials._createOutputArray(
        stimOut=['cond'],
        dataOut=['strArr_raw', 'numArr_raw'],
    )
    # lines[0] is header, lines[1] is trial 0 row
    rowText = ','.join(str(cell) for cell in lines[1])
    assert "'None'" in rowText
    assert "'NoneType'" in rowText
    # Numeric masked value None should still be replaced by blank
    assert 'None' not in str(lines[1][1:3])
