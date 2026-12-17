#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Tests for TrialHandler2 extraInfo in wide-text output and non-mutating getAllEntries (issue #3485)."""

import pandas as pd

from psychopy import data


def test_trialhandler2_save_as_wide_text_includes_extra_info(tmp_path):
    """extraInfo entries must be written to every row of TrialHandler2 wide-text output."""
    conditions = [{'stim': 'A'}, {'stim': 'B'}]
    trials = data.TrialHandler2(
        trialList=conditions,
        nReps=2,
        method='sequential',
        extraInfo={'participant': 'P01', 'session': '002'},
        autoLog=False,
    )

    for idx, _trial in enumerate(trials):
        trials.addData('rt', 0.25 + idx * 0.1)

    out_file = tmp_path / 'th2_extrainfo.csv'
    trials.saveAsWideText(str(out_file), delim=',', appendFile=False)

    df = pd.read_csv(out_file, dtype={'session': str})
    assert len(df) == 4
    assert 'participant' in df.columns
    assert 'session' in df.columns
    assert list(df['participant']) == ['P01'] * 4
    assert list(df['session']) == ['002'] * 4
    assert list(df['stim']) == ['A', 'B', 'A', 'B']


def test_trialhandler2_extra_info_does_not_override_trial_keys():
    """Trial-specific values take precedence when a key also exists in extraInfo."""
    trials = data.TrialHandler2(
        trialList=[{'group': 'trial_val'}],
        nReps=1,
        method='sequential',
        extraInfo={'group': 'extra_val', 'participant': 'P02'},
        autoLog=False,
    )

    for _trial in trials:
        pass

    entries = trials.getAllEntries()
    assert len(entries) == 1
    assert entries[0]['group'] == 'trial_val'
    assert entries[0]['participant'] == 'P02'


def test_trialhandler2_extra_info_none_unchanged(tmp_path):
    """Omitting extraInfo preserves existing column names."""
    trials = data.TrialHandler2(
        trialList=[{'trialType': 0}],
        nReps=1,
        method='sequential',
        extraInfo=None,
        autoLog=False,
    )
    for _trial in trials:
        trials.addData('resp', 'ok')

    out_file = tmp_path / 'th2_no_extrainfo.csv'
    trials.saveAsWideText(str(out_file), delim=',', appendFile=False)
    df = pd.read_csv(out_file)
    assert list(df.columns) == ['trialType', 'thisN', 'thisTrialN', 'thisRepN', 'resp']


def test_trialhandler2_get_all_entries_and_midloop_save_do_not_mutate_elapsed(tmp_path):
    """Calling getAllEntries or saveAsWideText mid-loop must not mutate elapsedTrials."""
    trials = data.TrialHandler2(
        trialList=[{'stim': 'X'}, {'stim': 'Y'}, {'stim': 'Z'}],
        nReps=1,
        method='sequential',
        extraInfo={'participant': 'P03'},
        autoLog=False,
    )

    first = next(trials)
    trials.addData('rt', 0.5)
    assert len(trials.elapsedTrials) == 0
    assert trials.thisTrial is first

    second = next(trials)
    trials.addData('rt', 0.6)
    assert len(trials.elapsedTrials) == 1
    assert trials.thisTrial is second

    # Calling getAllEntries repeatedly mid-loop must not mutate elapsedTrials
    entries_1 = trials.getAllEntries()
    entries_2 = trials.getAllEntries()
    assert len(trials.elapsedTrials) == 1
    assert len(entries_1) == 2
    assert len(entries_2) == 2
    assert [e['stim'] for e in entries_1] == ['X', 'Y']

    # Saving wide text mid-loop calls getAllEntries and getDataNames; must not duplicate rows
    mid_file = tmp_path / 'th2_midloop.csv'
    trials.saveAsWideText(str(mid_file), delim=',', appendFile=False)
    assert len(trials.elapsedTrials) == 1

    df = pd.read_csv(mid_file)
    assert len(df) == 2
    assert list(df['stim']) == ['X', 'Y']
    assert list(df['participant']) == ['P03', 'P03']
