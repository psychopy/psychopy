#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Regression tests for RFC 4180 CSV/delimited quoting in TrialHandler exports.

Covers double quotes, delimiters, and embedded newlines in
TrialHandler.saveAsWideText, TrialHandlerExt.saveAsWideText, and
_BaseTrialHandler.saveAsText (PsychoPy Discourse #47539).
"""

import csv
import io

import pandas as pd
import pytest

from psychopy.data import TrialHandler, TrialHandler2, TrialHandlerExt


@pytest.mark.parametrize('handler_cls', [TrialHandler, TrialHandlerExt])
@pytest.mark.parametrize('delim,ext', [(',', '.csv'), ('\t', '.tsv'), (';', '.csv')])
def test_save_as_wide_text_escapes_quotes_delimiters_and_newlines(
    tmp_path, handler_cls, delim, ext
):
    stim_val = f'say "hi"{delim} friend'
    resp_val = f'line1{delim} "quoted"\nline2'
    extra_val = 'note "A"'

    trials = handler_cls(
        trialList=[{'stim': stim_val, 'plain': 'ok'}],
        nReps=1,
        method='sequential',
        extraInfo={'info': extra_val},
        autoLog=False,
    )
    for _ in trials:
        trials.addData('resp', resp_val)

    out_path = tmp_path / f'wide{ext}'
    trials.saveAsWideText(str(out_path), delim=delim, appendFile=False)

    with io.open(out_path, 'r', encoding='utf-8-sig', newline='') as f:
        rows = list(csv.reader(f, delimiter=delim))

    assert len(rows) == 2
    header, row = rows[0], rows[1]
    assert len(row) == len(header)
    record = dict(zip(header, row))
    assert record['stim'] == stim_val
    assert record['plain'] == 'ok'
    assert record['resp'] == resp_val
    assert record['info'] == extra_val

    df = pd.read_csv(out_path, sep=delim, encoding='utf-8-sig')
    assert len(df) == 1
    assert df.loc[0, 'stim'] == stim_val
    assert df.loc[0, 'resp'] == resp_val
    assert df.loc[0, 'info'] == extra_val


@pytest.mark.parametrize('handler_cls', [TrialHandler, TrialHandlerExt])
def test_save_as_text_escapes_quotes_commas_and_newlines(tmp_path, handler_cls):
    stim_val = 'say "hello", world\nline2'
    resp_val = 'answer "42",\nnext line'

    trials = handler_cls(
        trialList=[{'stim': stim_val}],
        nReps=1,
        method='sequential',
        autoLog=False,
    )
    for _ in trials:
        trials.addData('resp', resp_val)

    out_path = tmp_path / 'summary.csv'
    trials.saveAsText(
        str(out_path),
        stimOut=['stim'],
        dataOut=['n', 'all_raw'],
        delim=',',
        appendFile=False,
    )

    with io.open(out_path, 'r', encoding='utf-8-sig', newline='') as f:
        rows = list(csv.reader(f, delimiter=','))

    assert len(rows) == 2
    header, row = rows[0], rows[1]
    assert len(row) == len(header)
    record = dict(zip(header, row))
    assert record['stim'] == stim_val
    assert record['resp_raw'] == repr(resp_val)


def test_save_as_wide_text_plain_values_unquoted(tmp_path):
    trials = TrialHandler(
        trialList=[{'stim': 'alpha', 'level': 3}],
        nReps=1,
        method='sequential',
        autoLog=False,
    )
    for _ in trials:
        trials.addData('rt', 0.5)

    out_path = tmp_path / 'plain.csv'
    trials.saveAsWideText(str(out_path), delim=',', appendFile=False)
    lines = out_path.read_text(encoding='utf-8-sig').splitlines()
    assert lines[0] == 'TrialNumber,stim,level,ran,order,rt'
    assert '"' not in lines[1]


def test_save_as_wide_text_multichar_delimiter_escapes_quotes(tmp_path):
    trials = TrialHandler(
        trialList=[{'stim': 'a::"b"'}],
        nReps=1,
        method='sequential',
        autoLog=False,
    )
    for _ in trials:
        trials.addData('resp', 'ok')

    out_path = tmp_path / 'multi.txt'
    trials.saveAsWideText(str(out_path), delim='::', appendFile=False)
    lines = out_path.read_text(encoding='utf-8-sig').splitlines()
    assert lines[0] == 'TrialNumber::stim::ran::order::resp'
    assert '"a::""b"""' in lines[1]


def test_save_as_text_preserves_none_substring_in_object_arrays(tmp_path):
    trials = TrialHandler(
        trialList=[{'stim': 'q1'}],
        nReps=2,
        method='sequential',
        autoLog=False,
    )
    for idx, _ in enumerate(trials):
        if idx == 0:
            trials.addData('resp', 'None of the above')
        else:
            trials.addData('resp', ['None', None, 'ok'])

    out_path = tmp_path / 'none_strings.csv'
    trials.saveAsText(
        str(out_path),
        stimOut=['stim'],
        dataOut=['n', 'all_raw'],
        delim=',',
        appendFile=False,
    )

    with io.open(out_path, 'r', encoding='utf-8-sig', newline='') as f:
        rows = list(csv.reader(f, delimiter=','))

    assert len(rows) == 2
    header, row = rows[0], rows[1]
    assert len(row) == len(header)
    resp_idx = header.index('resp_raw')
    assert row[resp_idx] == repr('None of the above')
    assert row[resp_idx + 1] == "['None', , 'ok']"


@pytest.mark.parametrize('resp_val', ['(hello, world)', '[[foo, bar]]', 'a, "b"\nc'])
def test_trialhandler2_save_as_text_does_not_split_or_eval_strings(tmp_path, resp_val):
    trials = TrialHandler2(
        trialList=[{'stim': 'a'}],
        nReps=1,
        method='sequential',
        autoLog=False,
    )
    for _ in trials:
        trials.addData('resp', resp_val)

    out_path = tmp_path / 'th2_text.csv'
    trials.saveAsText(str(out_path), delim=',', appendFile=False)

    with io.open(out_path, 'r', encoding='utf-8-sig', newline='') as f:
        rows = list(csv.reader(f, delimiter=','))

    assert len(rows) == 2
    header, row = rows[0], rows[1]
    assert len(row) == len(header)
    assert dict(zip(header, row))['resp_raw'] == resp_val
