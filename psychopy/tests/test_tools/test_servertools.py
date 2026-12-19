# -*- coding: utf-8 -*-
"""Regression tests for `psychopy.tools.servertools.Server`."""
from unittest.mock import MagicMock

import pytest

from psychopy.tools import servertools
from psychopy.tools.servertools import Server


@pytest.fixture(autouse=True)
def reset_server_instances(monkeypatch):
    """Ensure Server.instances starts empty and is always cleaned up."""
    saved = dict(Server.instances)
    Server.instances.clear()
    monkeypatch.setattr(servertools.time, "sleep", lambda _s: None)
    try:
        yield
    finally:
        Server.instances.clear()
        Server.instances.update(saved)


def test_default_port_is_consistent_between_new_init_and_kill(tmp_path, monkeypatch):
    proc = MagicMock()
    popen_mock = MagicMock(return_value=proc)
    monkeypatch.setattr(servertools, "Popen", popen_mock)

    srv = Server(tmp_path)

    assert srv.port == 9002
    assert list(Server.instances.keys()) == [9002]
    assert Server.instances[9002] is srv
    assert popen_mock.call_count == 1

    srv.kill()

    proc.terminate.assert_called_once()
    assert 9002 not in Server.instances
    assert Server.instances == {}


def test_cached_server_instance_does_not_spawn_duplicate_subprocess(tmp_path, monkeypatch):
    procs = [MagicMock(), MagicMock()]
    popen_mock = MagicMock(side_effect=procs)
    monkeypatch.setattr(servertools, "Popen", popen_mock)

    first = Server(tmp_path, port=9123)
    second = Server(tmp_path, port=9123)

    assert second is first
    assert popen_mock.call_count == 1
    assert first.process is procs[0]

    # Default-port calls should also reuse the cached server without spawning again.
    default_first = Server(tmp_path)
    default_second = Server(tmp_path)
    assert default_second is default_first
    assert popen_mock.call_count == 2
    assert default_first.process is procs[1]


def test_kill_is_idempotent_and_allows_restarting_port(tmp_path, monkeypatch):
    first_proc = MagicMock()
    second_proc = MagicMock()
    popen_mock = MagicMock(side_effect=[first_proc, second_proc])
    monkeypatch.setattr(servertools, "Popen", popen_mock)

    first = Server(tmp_path, port=9124)
    first.kill()
    first.kill()

    first_proc.terminate.assert_called_once()
    assert 9124 not in Server.instances

    second = Server(tmp_path, port=9124)
    assert second is not first
    assert second.process is second_proc
    assert Server.instances[9124] is second

    # Finalizing or killing the old dead instance must not touch the replacement.
    first.kill()
    assert Server.instances[9124] is second
    second_proc.terminate.assert_not_called()

    second.kill()
    second_proc.terminate.assert_called_once()
    assert 9124 not in Server.instances


def test_failed_popen_does_not_leave_broken_entry_in_instances(tmp_path, monkeypatch):
    monkeypatch.setattr(servertools, "Popen", MagicMock(side_effect=OSError("boom")))

    with pytest.raises(OSError, match="boom"):
        Server(tmp_path, port=9125)

    assert 9125 not in Server.instances


@pytest.mark.parametrize(
    "params, expected_url",
    [
        (None, "http://localhost:9002"),
        ({}, "http://localhost:9002"),
        ({"__pilotToken": "local"}, "http://localhost:9002?__pilotToken=local"),
        ({"a": 1, "b": 2}, "http://localhost:9002?a=1&b=2"),
        (
            {"msg": "hello world", "k": "x&y"},
            "http://localhost:9002?msg=hello+world&k=x%26y",
        ),
    ],
)
def test_open_in_browser_formats_query_parameters(tmp_path, monkeypatch, params, expected_url):
    monkeypatch.setattr(servertools, "Popen", MagicMock(return_value=MagicMock()))
    open_mock = MagicMock()
    monkeypatch.setattr(servertools.webbrowser, "open", open_mock)

    srv = Server(tmp_path)
    srv.openInBrowser(params=params)

    open_mock.assert_called_once_with(expected_url)
