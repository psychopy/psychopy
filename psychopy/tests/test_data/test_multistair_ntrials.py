"""Tests for MultiStairHandler respecting nTrials across interleaved staircases (issue #273)."""

import pytest

from psychopy import data


@pytest.mark.parametrize("method", ["sequential", "random", "fullRandom"])
def test_multistair_quest_respects_ntrials_across_seeds(method):
    """Every QUEST staircase in MultiStairHandler must run exactly nTrials trials."""
    conditions = [
        {
            "label": "one",
            "startVal": 20.0,
            "startValSd": 4.0,
            "minVal": 0,
            "maxVal": 90,
        },
        {
            "label": "two",
            "startVal": 20.0,
            "startValSd": 4.0,
            "minVal": 0,
            "maxVal": 90,
        },
    ]
    for seed in range(10):
        stairs = data.MultiStairHandler(
            stairType="quest",
            method=method,
            conditions=conditions,
            nTrials=5,
            randomSeed=seed,
            autoLog=False,
        )
        counts = {"one": 0, "two": 0}
        for _intensity, cond in stairs:
            counts[cond["label"]] += 1
            stairs.addResponse(1)

        assert counts == {"one": 5, "two": 5}
        assert stairs.totalTrials == 10
        assert stairs.finished is True


def test_multistair_simple_unequal_ntrials_fullrandom():
    """Simple staircases with unequal nTrials under fullRandom complete all remaining stairs."""
    conditions = [
        {
            "label": "short",
            "startVal": 0.5,
            "stepSizes": 0.1,
            "nReversals": 1,
            "nTrials": 3,
        },
        {
            "label": "long",
            "startVal": 0.5,
            "stepSizes": 0.1,
            "nReversals": 1,
            "nTrials": 7,
        },
    ]
    for seed in range(10):
        stairs = data.MultiStairHandler(
            stairType="simple",
            method="fullRandom",
            conditions=conditions,
            nTrials=5,
            randomSeed=seed,
            autoLog=False,
        )
        counts = {"short": 0, "long": 0}
        for i, (_intensity, cond) in enumerate(stairs):
            counts[cond["label"]] += 1
            # Alternate 1/0 responses to ensure at least 1 reversal occurs immediately
            stairs.addResponse(i % 2)

        assert counts == {"short": 3, "long": 7}
        assert stairs.totalTrials == 10


def test_multistair_handles_external_or_deferred_termination():
    """Staircases marked finished or raising StopIteration mid-pass do not abort sibling stairs."""
    conditions = [
        {"label": "first", "startVal": 10.0, "startValSd": 2.0},
        {"label": "second", "startVal": 20.0, "startValSd": 2.0},
    ]
    stairs = data.MultiStairHandler(
        stairType="quest",
        method="sequential",
        conditions=conditions,
        nTrials=4,
        randomSeed=0,
        autoLog=False,
    )
    # Force duplicate pass entries and mark the first staircase finished externally
    stairs.thisPassRemaining = [
        stairs.staircases[0],
        stairs.staircases[0],
        stairs.staircases[1],
    ]
    stairs.staircases[0].finished = True

    counts = {"first": 0, "second": 0}
    for _intensity, cond in stairs:
        counts[cond["label"]] += 1
        stairs.addResponse(1)

    assert counts == {"first": 0, "second": 4}
    assert stairs.finished is True


def test_multistair_questplus_deferred_stopiteration():
    """QuestPlus staircases that only terminate inside __next__ do not abort sibling stairs."""
    pytest.importorskip("questplus")
    import numpy as np

    thresholds = np.arange(-20, 1, 5)
    conditions = [
        {
            "label": "short_qp",
            "nTrials": 2,
            "intensityVals": thresholds.copy(),
            "thresholdVals": thresholds.copy(),
            "slopeVals": 3.5,
            "lowerAsymptoteVals": 0.5,
            "lapseRateVals": 0.02,
            "responseVals": ["Correct", "Incorrect"],
        },
        {
            "label": "long_qp",
            "nTrials": 5,
            "intensityVals": thresholds.copy(),
            "thresholdVals": thresholds.copy(),
            "slopeVals": 3.5,
            "lowerAsymptoteVals": 0.5,
            "lapseRateVals": 0.02,
            "responseVals": ["Correct", "Incorrect"],
        },
    ]
    stairs = data.MultiStairHandler(
        stairType="questplus",
        method="sequential",
        conditions=conditions,
        nTrials=5,
        randomSeed=0,
        autoLog=False,
    )
    counts = {"short_qp": 0, "long_qp": 0}
    for _intensity, cond in stairs:
        counts[cond["label"]] += 1
        stairs.addResponse("Correct")

    assert counts == {"short_qp": 2, "long_qp": 5}
    assert stairs.totalTrials == 7
    assert stairs.finished is True
