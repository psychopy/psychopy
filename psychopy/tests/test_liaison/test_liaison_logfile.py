#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Headless unit tests for psychopy.liaison log file handling and imports."""

import asyncio
import importlib.util
import io
import json
import sys
import pytest

from psychopy import liaison, logging


class _CaptureProtocol:
    """Minimal async websocket stand-in capturing messages sent by Liaison."""

    def __init__(self):
        self.messages = []

    async def send(self, msg):
        self.messages.append(json.loads(msg))


def _cleanup_log_targets(server, root_targets_before):
    """Close file streams and remove any targets added during a test."""
    for target in list(server.logger.targets):
        server.logger.removeTarget(target)
        stream = getattr(target, "stream", None)
        if stream not in (None, "stdout") and hasattr(stream, "close"):
            stream.close()
    for target in list(logging.root.targets):
        if target not in root_targets_before:
            logging.root.removeTarget(target)
            stream = getattr(target, "stream", None)
            if stream not in (None, "stdout") and hasattr(stream, "close"):
                stream.close()


def test_add_log_file_attaches_once_to_liaison_logger_not_root(tmp_path):
    root_targets_before = list(logging.root.targets)
    server = liaison.WebSocketServer()
    log_path = tmp_path / "liaison.log"

    try:
        server.addLogFile(log_path, loggingLevel=logging.INFO)

        assert len(server.logger.targets) == 1
        target = server.logger.targets[0]
        assert target.logger is server.logger
        assert target.level == logging.INFO
        assert list(logging.root.targets) == root_targets_before

        server.logger.sent("hello-out")
        server.logger.received("hello-in")
    finally:
        _cleanup_log_targets(server, root_targets_before)

    contents = log_path.read_text(encoding="utf-8")
    assert contents.count("LIAISON PY->JS") == 1
    assert contents.count("hello-out") == 1
    assert contents.count("LIAISON JS->PY") == 1
    assert contents.count("hello-in") == 1


@pytest.mark.parametrize("level_arg", [logging.WARNING, "warning", "WARNING"])
def test_add_log_file_respects_logging_level_int_and_str(level_arg):
    root_targets_before = list(logging.root.targets)
    server = liaison.WebSocketServer()
    buf = io.StringIO()

    try:
        server.addLogFile(buf, loggingLevel=level_arg)

        assert len(server.logger.targets) == 1
        assert server.logger.targets[0].level == logging.WARNING
        assert list(logging.root.targets) == root_targets_before

        # INFO messages must be filtered out when target level is WARNING
        server.logger.sent("filtered-info")
        server.logger.log("kept-warning", level=logging.WARNING, levelname="WARNING")
        server.logger.flush()
        output = buf.getvalue()
    finally:
        _cleanup_log_targets(server, root_targets_before)

    assert "filtered-info" not in output
    assert output.count("kept-warning") == 1


def test_add_log_file_via_rpc_succeeds_without_error(tmp_path):
    root_targets_before = list(logging.root.targets)
    server = liaison.WebSocketServer()
    protocol = _CaptureProtocol()
    log_path = tmp_path / "rpc_liaison.log"
    cmd = {
        "object": "liaison",
        "method": "addLogFile",
        "args": [str(log_path), "INFO"],
    }

    try:
        asyncio.run(server._processMessage(protocol, json.dumps(cmd)))

        assert len(protocol.messages) == 1
        assert protocol.messages[0].get("type") != "error"
        assert "result" in protocol.messages[0]
        assert len(server.logger.targets) == 1
        assert server.logger.targets[0].level == logging.INFO
        assert list(logging.root.targets) == root_targets_before
    finally:
        _cleanup_log_targets(server, root_targets_before)


def test_missing_websockets_reraises_module_not_found_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "websockets", None)
    spec = importlib.util.spec_from_file_location(
        "_test_liaison_missing_websockets", liaison.__file__
    )
    mod = importlib.util.module_from_spec(spec)

    with pytest.raises(ModuleNotFoundError) as exc_info:
        spec.loader.exec_module(mod)

    assert "websockets" in str(exc_info.value)
