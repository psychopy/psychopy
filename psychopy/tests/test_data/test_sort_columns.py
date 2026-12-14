#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Tests for FileSaveMixin.saveAsWideText column sorting and per-instance priority state."""

import pandas as pd
import pytest

from psychopy import constants, data


def _make_experiment():
    exp = data.ExperimentHandler(
        name='sort_test',
        savePickle=False,
        saveWideText=False,
        autoLog=False,
    )
    exp.addData('zebra', 'z1')
    exp.addData('alpha', 'a1')
    exp.addData('middle', 'm1')
    exp.nextEntry()
    exp.addData('zebra', 'z2')
    exp.addData('alpha', 'a2')
    exp.addData('middle', 'm2')
    exp.nextEntry()
    return exp


@pytest.mark.parametrize('sort_arg', ['alphabetical', 'alpha', 'a', True])
def test_save_as_wide_text_sort_alphabetical_preserves_values(tmp_path, sort_arg):
    """Alphabetical sortColumns must reorder columns and keep values aligned with headers."""
    exp = _make_experiment()
    out_file = tmp_path / f'alpha_{sort_arg}.csv'

    exp.saveAsWideText(str(out_file), delim=',', sortColumns=sort_arg)
    df = pd.read_csv(out_file)

    assert list(df.columns) == sorted(df.columns)
    assert list(df['alpha']) == ['a1', 'a2']
    assert list(df['middle']) == ['m1', 'm2']
    assert list(df['zebra']) == ['z1', 'z2']


@pytest.mark.parametrize('sort_arg', ['priority', 'pr', 'p'])
def test_save_as_wide_text_sort_priority_preserves_values(tmp_path, sort_arg):
    """Priority sortColumns (including 'p') must reorder columns without scrambling cell data."""
    exp = _make_experiment()
    exp.setPriority('zebra', constants.priority.CRITICAL)
    exp.setPriority('middle', constants.priority.HIGH)
    exp.setPriority('alpha', constants.priority.EXCLUDE)

    out_file = tmp_path / f'priority_{sort_arg}.csv'
    exp.saveAsWideText(str(out_file), delim=',', sortColumns=sort_arg)
    df = pd.read_csv(out_file)

    cols = list(df.columns)
    assert cols.index('zebra') < cols.index('middle') < cols.index('alpha')
    assert list(df['zebra']) == ['z1', 'z2']
    assert list(df['middle']) == ['m1', 'm2']
    assert list(df['alpha']) == ['a1', 'a2']


def test_save_as_wide_text_unsorted_preserves_insertion_order(tmp_path):
    """sortColumns=False keeps columns in insertion order."""
    exp = _make_experiment()
    out_file = tmp_path / 'unsorted.csv'

    exp.saveAsWideText(str(out_file), delim=',', sortColumns=False)
    df = pd.read_csv(out_file)

    assert list(df.columns) == ['thisRow.t', 'notes', 'zebra', 'alpha', 'middle']
    assert list(df['zebra']) == ['z1', 'z2']
    assert list(df['alpha']) == ['a1', 'a2']
    assert list(df['middle']) == ['m1', 'm2']


def test_trialhandler2_priority_and_collision_state_isolated(tmp_path):
    """setPriority/getPriority/queueNextCollision must not leak across TrialHandler2 instances."""
    t1 = data.TrialHandler2([{'stim': 'A'}], nReps=1, method='sequential', autoLog=False)
    t2 = data.TrialHandler2([{'stim': 'B'}], nReps=1, method='sequential', autoLog=False)

    t1.setPriority('stim', constants.priority.CRITICAL)
    t1.queueNextCollision('overwrite', fileName=str(tmp_path / 'shared.csv'))

    assert t1.getPriority('stim') == constants.priority.CRITICAL
    assert t2.getPriority('stim') != constants.priority.CRITICAL
    assert str(tmp_path / 'shared.csv') not in t2._nextSaveCollision
