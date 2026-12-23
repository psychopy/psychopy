#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Regression tests for the built-in BART Builder demo.

Verifies that pressing 'return' to bank on the final allowed pump
(pump.thisN + 1 == maxPumps) banks the balloon earnings instead of popping
the balloon, in both Python and JavaScript code tabs (PsychoPy Discourse #46409).
"""

import html
from pathlib import Path
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import pytest

BART_PSYEXP = (
    Path(__file__).resolve().parents[2]
    / 'demos'
    / 'builder'
    / 'Experiments'
    / 'BART'
    / 'bart.psyexp'
)


def _get_update_earnings_code():
    tree = ET.parse(BART_PSYEXP)
    root = tree.getroot()
    for comp in root.iter('CodeComponent'):
        if comp.attrib.get('name') == 'updateEarnings':
            params = {
                p.attrib['name']: html.unescape(p.attrib.get('val', ''))
                for p in comp.findall('Param')
            }
            return params['End Routine'], params['End JS Routine']
    raise AssertionError("Could not find 'updateEarnings' CodeComponent in bart.psyexp")


def _run_end_routine(end_py, *, this_n, max_pumps, keys):
    ns = {
        'pump': SimpleNamespace(thisN=this_n, finished=False),
        'maxPumps': max_pumps,
        'bankButton': SimpleNamespace(keys=keys),
        'thisBalloonEarnings': (this_n + 1) * 0.05,
        'lastBalloonEarnings': 0.0,
        'popped': False,
    }
    exec(compile(end_py, str(BART_PSYEXP), 'exec'), ns)
    return ns


@pytest.mark.parametrize(
    'this_n,max_pumps,keys,exp_popped,exp_finished,exp_earnings',
    [
        # Banking on the final allowed pump must keep earnings and not pop
        (9, 10, 'return', False, True, pytest.approx(0.50)),
        (1, 2, 'return', False, True, pytest.approx(0.10)),
        (0, 1, ['return'], False, True, pytest.approx(0.05)),
        # Pumping on the final allowed pump must pop and reset earnings
        (9, 10, 'space', True, False, 0.0),
        (1, 2, 'space', True, False, 0.0),
        # Banking before the final pump keeps earnings and ends pump loop
        (4, 10, 'return', False, True, pytest.approx(0.25)),
        # Pumping before the final pump keeps balloon intact and continues loop
        (4, 10, 'space', False, False, pytest.approx(0.25)),
    ],
)
def test_bart_end_routine_python_bank_vs_pop(
    this_n, max_pumps, keys, exp_popped, exp_finished, exp_earnings
):
    end_py, _ = _get_update_earnings_code()
    ns = _run_end_routine(end_py, this_n=this_n, max_pumps=max_pumps, keys=keys)
    assert ns['popped'] is exp_popped
    assert ns['pump'].finished is exp_finished
    assert ns['lastBalloonEarnings'] == exp_earnings
    assert ns['thisBalloonEarnings'] == exp_earnings


def test_bart_end_routine_js_checks_return_before_max_pumps():
    _, end_js = _get_update_earnings_code()
    return_pos = end_js.index('"return"')
    max_pumps_pos = end_js.index('maxPumps')
    assert return_pos < max_pumps_pos
    assert 'popped = false' in end_js
    assert 'pump.finished = true' in end_js
    try:
        from esprima import parseScript
    except ImportError:
        pass
    else:
        parseScript(end_js)
