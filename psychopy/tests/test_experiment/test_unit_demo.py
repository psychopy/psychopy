#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Regression tests for the built-in spatialUnits Builder demo (unitDemo.psyexp).

Verifies that the Each Frame and Each JS Frame tabs compile cleanly without
an invalid top-level break statement (Alert 4205 in Python, SyntaxError in JS)
and handle escape and movement keys cleanly (GitHub issue #7754).
"""

import html
import math
from pathlib import Path
from types import SimpleNamespace
import xml.etree.ElementTree as ET

UNIT_DEMO_PSYEXP = (
    Path(__file__).resolve().parents[2]
    / 'demos'
    / 'builder'
    / 'Helper Tools'
    / 'spatialUnits'
    / 'unitDemo.psyexp'
)


def _get_code_params():
    tree = ET.parse(UNIT_DEMO_PSYEXP)
    root = tree.getroot()
    for comp in root.iter('CodeComponent'):
        if comp.attrib.get('name') == 'code':
            return {
                p.attrib['name']: html.unescape(p.attrib.get('val', ''))
                for p in comp.findall('Param')
            }
    raise AssertionError("Could not find 'code' CodeComponent in unitDemo.psyexp")


def test_unit_demo_each_frame_python_compiles_and_handles_keys():
    params = _get_code_params()
    begin_py = params['Begin Experiment']
    each_frame_py = params['Each Frame']

    # Both tabs must compile standalone without SyntaxError ('break' outside loop)
    begin_code = compile(begin_py, str(UNIT_DEMO_PSYEXP), 'exec')
    frame_code = compile(each_frame_py, str(UNIT_DEMO_PSYEXP), 'exec')

    # Escape ends routine without altering stim position/size/units
    stim = SimpleNamespace(units='height', pos=(0.0, 0.0), size=(0.5, 0.5))
    poslog = SimpleNamespace(units='height')
    ns = {
        'pi': math.pi,
        'event': SimpleNamespace(getKeys=lambda: ['escape']),
        'stim': stim,
        'poslog': poslog,
        'continueRoutine': True,
    }
    exec(begin_code, ns)
    exec(frame_code, ns)
    assert ns['continueRoutine'] is False
    assert stim.pos == (0.0, 0.0)
    assert stim.units == 'height'

    # Movement key updates position and keeps routine running
    ns['event'] = SimpleNamespace(getKeys=lambda: ['right'])
    ns['continueRoutine'] = True
    exec(frame_code, ns)
    assert ns['continueRoutine'] is True
    assert stim.pos == (0.1, 0.0)


def test_unit_demo_each_frame_js_has_no_illegal_break():
    params = _get_code_params()
    each_frame_js = params['Each JS Frame']

    assert 'break;' not in each_frame_js
    assert 'continueRoutine = false;' in each_frame_js

    try:
        from esprima import parseScript
    except ImportError:
        pass
    else:
        parseScript(each_frame_js)
