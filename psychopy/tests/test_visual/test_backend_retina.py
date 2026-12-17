"""Tests for how window backends resolve and log the `useRetina` value of a
window."""
import sys
from types import SimpleNamespace

import pytest

from psychopy import logging
from psychopy.visual.backends._base import BaseBackend

_backendClasses = {
    'pyglet': ('psychopy.visual.backends.pygletbackend', 'PygletBackend'),
    'glfw': ('psychopy.visual.backends.glfwbackend', 'GLFWBackend'),
    'pygame': ('psychopy.visual.backends.pygamebackend', 'PygameBackend'),
}


def _getBackendClass(winType):
    """Backend class for `winType`, skipping the test if it can't be
    imported (e.g. its window library isn't installed)."""
    moduleName, className = _backendClasses[winType]
    module = pytest.importorskip(moduleName, exc_type=ImportError)
    return getattr(module, className)


def _stubBackend(winType, requested, platform, monkeypatch):
    """Stand-in for the `winType` backend of a window made with
    `useRetina=requested` on `platform`, without making a window, and a list
    collecting `(level, message)` of what it logs."""
    backendCls = _getBackendClass(winType)
    logged = []
    monkeypatch.setattr(
        logging, 'warning', lambda msg: logged.append(('warning', msg)))
    monkeypatch.setattr(
        logging, 'info', lambda msg: logged.append(('info', msg)))
    monkeypatch.setattr(sys, 'platform', platform)
    win = SimpleNamespace(_requestedRetina=requested, useRetina=None)
    backend = SimpleNamespace(
        win=win, supportsUseRetina=backendCls.supportsUseRetina,
        winTypeName=backendCls.winTypeName)

    return backend, logged


@pytest.mark.parametrize('winType, requested, expected', [
    # a given value is requested of the native window
    ('glfw', True, True),
    ('glfw', False, False),
    ('pyglet', True, True),
    ('pyglet', False, False),
    ('pygame', True, True),
    ('pygame', False, False),
    # `None` means `True` if the backend supports `useRetina`, else `False`
    ('glfw', None, True),
    ('pyglet', None, False),
    ('pygame', None, False),
])
def test_set_retina_macos(winType, requested, expected, monkeypatch):
    backend, logged = _stubBackend(winType, requested, 'darwin', monkeypatch)
    BaseBackend._setRetina(backend)
    assert backend.win.useRetina is expected
    assert not logged


@pytest.mark.parametrize('winType', ['pyglet', 'glfw', 'pygame'])
@pytest.mark.parametrize('requested', [None, True, False])
@pytest.mark.parametrize('platform', ['win32', 'linux'])
def test_set_retina_other_platforms(winType, requested, platform,
                                    monkeypatch):
    """`useRetina` is always `False` off macOS."""
    backend, logged = _stubBackend(winType, requested, platform, monkeypatch)
    BaseBackend._setRetina(backend)
    assert backend.win.useRetina is False
    assert not logged


@pytest.mark.parametrize('winType, requested, used, warns', [
    # a backend which doesn't support `useRetina` made a retina framebuffer
    # although it was asked not to
    ('pyglet', False, True, True),
    # otherwise there is nothing to warn about, e.g. if the display isn't a
    # high DPI one or a backend which supports `useRetina` failed to (which
    # it warns about itself)
    ('pyglet', True, True, False),
    ('pyglet', None, True, False),
    ('pyglet', True, False, False),
    ('pyglet', False, False, False),
    ('glfw', False, True, False),
    ('glfw', True, False, False),
    ('pygame', True, False, False),
])
def test_log_retina(winType, requested, used, warns, monkeypatch):
    """The value used is always logged, with a warning only if
    `useRetina=False` couldn't be honoured."""
    backend, logged = _stubBackend(winType, requested, 'darwin', monkeypatch)
    backend.win.useRetina = used  # as the backend sets it once window is made
    BaseBackend._logRetina(backend)

    warnings = [msg for level, msg in logged if level == 'warning']
    infos = [msg for level, msg in logged if level == 'info']
    assert bool(warnings) == warns
    if warns:
        assert winType in warnings[0]
    assert len(infos) == 1
    assert "`useRetina={}`".format(used) in infos[0]
    assert "requested `useRetina={}`".format(requested) in infos[0]
