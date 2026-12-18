import copy

import numpy as np
import pytest

from psychopy import layout
from psychopy.visual import form as form_module
from psychopy.visual.form import Form


class _DummyWin:
    """Minimal headless window stub supporting Form initialization."""

    def __init__(self, size=(800, 600), units='height'):
        self.size = np.array(size)
        self.units = units
        self.colorSpace = 'rgb'
        self.color = [0, 0, 0]
        self.autoLog = False
        self.pixScaleFactor = 1.0
        self.useRetina = False
        self.monitor = None
        self.viewScale = None
        self.viewPos = None
        self.viewOri = 0.0
        self._isMainCurrent = True
        self.winType = 'pyglet'


class _ScalarWidthScrollbar:
    """Minimal scrollbar stub exposing a scalar width property like Slider."""

    def __init__(self, width=0.02, height=0.4):
        self._size = np.array([float(width), float(height)], dtype=float)

    @property
    def width(self):
        return self._size[0]

    @width.setter
    def width(self, value):
        self._size[0] = float(value)


class _DummySliderCtrl:
    def __init__(self, rating=None, rt=None):
        self.rating = rating
        self._rt = rt

    def getRating(self):
        return self.rating

    def getRT(self):
        return self._rt


class _DummyTextCtrl:
    def __init__(self, text=''):
        self.text = text


def _make_headless_form(monkeypatch, items=None, **kwargs):
    win = _DummyWin(units='height')
    monkeypatch.setattr(Form, '_createItemCtrls', lambda self: None)
    if items is None:
        items = [
            {'itemText': 'Question 1', 'type': 'rating', 'options': ('1', '2', '3')},
        ]
    return Form(win, items=items, autoLog=False, **kwargs)


def test_init_uses_forecolor_argument(monkeypatch):
    form_obj = _make_headless_form(monkeypatch, foreColor='blue')
    assert np.allclose(form_obj.foreColor, [-1.0, -1.0, 1.0])
    assert np.allclose(form_obj.itemColor, [-1.0, -1.0, 1.0])
    assert np.allclose(form_obj.responseColor, [-1.0, -1.0, 1.0])


def test_init_forecolor_overrides_legacy_color(monkeypatch):
    form_obj = _make_headless_form(monkeypatch, color='red', foreColor='blue')
    assert np.allclose(form_obj.foreColor, [-1.0, -1.0, 1.0])
    assert np.allclose(form_obj.itemColor, [-1.0, -1.0, 1.0])
    assert np.allclose(form_obj.responseColor, [-1.0, -1.0, 1.0])


def test_init_legacy_color_still_sets_forecolor(monkeypatch):
    form_obj = _make_headless_form(monkeypatch, color='red')
    assert np.allclose(form_obj.foreColor, [1.0, -1.0, -1.0])


def test_import_items_does_not_mutate_known_fields(monkeypatch):
    # Isolate _knownFields so the check does not depend on test execution order.
    fresh_known = copy.deepcopy(form_module._knownFields)
    fresh_known['index'] = None
    expected_known = copy.deepcopy(fresh_known)
    monkeypatch.setattr(form_module, '_knownFields', fresh_known)

    items = [
        {'itemText': 'Section', 'type': 'heading'},
        {'itemText': 'Q1', 'type': 'rating', 'options': ('A', 'B')},
        {'itemText': 'Q2', 'type': 'free text'},
    ]
    form_obj = _make_headless_form(monkeypatch, items=items)

    assert [item['index'] for item in form_obj.items] == [0, 1, 2]
    assert form_module._knownFields['index'] is None
    assert form_module._knownFields == expected_known


def test_scrollbar_width_setter_assigns_scalar_width(monkeypatch):
    form_obj = _make_headless_form(monkeypatch)
    form_obj.scrollbar = _ScalarWidthScrollbar(width=0.02, height=0.4)

    form_obj.scrollbarWidth = 0.05

    assert isinstance(form_obj._scrollbarWidth, layout.Vector)
    assert form_obj.scrollbarWidth == pytest.approx(0.05)
    assert form_obj.scrollbar.width == pytest.approx(0.05)


def test_values_getter_skips_items_without_response_ctrl(monkeypatch):
    form_obj = _make_headless_form(monkeypatch)
    slider_ctrl = _DummySliderCtrl(rating=2, rt=0.5)
    text_ctrl = _DummyTextCtrl(text='answer')
    form_obj.items = [
        {'index': 0, 'itemText': 'Title', 'type': 'heading', 'responseCtrl': None},
        {'index': 1, 'itemText': 'Info', 'type': 'description', 'responseCtrl': None},
        {'index': 2, 'itemText': 'Rate', 'type': 'rating', 'responseCtrl': slider_ctrl},
        {'index': 3, 'itemText': 'Explain', 'type': 'free text', 'responseCtrl': text_ctrl},
    ]

    assert form_obj.values == {2: 2, 3: 'answer'}


def test_values_setter_skips_items_with_none_response_ctrl(monkeypatch):
    form_obj = _make_headless_form(monkeypatch)
    slider_ctrl = _DummySliderCtrl(rating=None)
    text_ctrl = _DummyTextCtrl(text='')
    form_obj.items = [
        {'index': 0, 'itemText': 'Title', 'type': 'heading', 'responseCtrl': None},
        {'index': 1, 'itemText': 'Info', 'type': 'description', 'responseCtrl': None},
        {'index': 2, 'itemText': 'Rate', 'type': 'rating', 'responseCtrl': slider_ctrl},
        {'index': 3, 'itemText': 'Explain', 'type': 'free text', 'responseCtrl': text_ctrl},
    ]

    form_obj.values = {0: 'ignored', 1: 'also ignored', 2: 5, 3: 'updated'}

    assert slider_ctrl.rating == 5
    assert text_ctrl.text == 'updated'
    assert form_obj.values == {2: 5, 3: 'updated'}
