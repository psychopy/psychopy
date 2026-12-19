# -*- coding: utf-8 -*-
"""Regression tests for `psychopy.tools.versionchooser`."""
import sys
from types import SimpleNamespace

import pytest
from packaging.version import Version

import psychopy
from psychopy.tools import versionchooser
from psychopy.tools.versionchooser import (
    VersionRange,
    ensurePythonCompatibility,
    useVersion,
)


def _current_py_version():
    return Version(f"{sys.version_info.major}.{sys.version_info.minor}")


def test_use_version_latest_expands_before_compatibility_check(tmp_path, monkeypatch):
    monkeypatch.setattr(versionchooser, "VERSIONSDIR", str(tmp_path))
    monkeypatch.setattr(versionchooser, "_psychopyComponentsImported", lambda: [])
    monkeypatch.setattr(
        versionchooser,
        "fullVersion",
        lambda partial: psychopy.__version__ if partial == "latest" else "",
    )

    assert useVersion("latest") == psychopy.__version__


def test_use_version_partial_tag_expands_before_compatibility_check(tmp_path, monkeypatch):
    first_supported, _ = versionchooser.versionMap[_current_py_version()]
    assert first_supported is not None
    # Use a major-only partial tag whose unexpanded Version(partial) is older
    # than first_supported so checking compatibility before expansion would fail.
    partial_tag = str(first_supported.major)
    resolved_tag = str(first_supported)
    assert Version(partial_tag) < first_supported

    monkeypatch.setattr(versionchooser, "VERSIONSDIR", str(tmp_path))
    monkeypatch.setattr(versionchooser, "_psychopyComponentsImported", lambda: [])
    monkeypatch.setattr(psychopy, "__version__", resolved_tag)
    monkeypatch.setattr(
        versionchooser,
        "fullVersion",
        lambda partial: resolved_tag if partial == partial_tag else "",
    )

    assert useVersion(partial_tag) == resolved_tag


def test_use_version_unknown_tag_raises_value_error(monkeypatch):
    monkeypatch.setattr(versionchooser, "_psychopyComponentsImported", lambda: [])
    monkeypatch.setattr(versionchooser, "fullVersion", lambda _partial: "")

    with pytest.raises(ValueError, match="Unknown version `not-a-real-version`"):
        useVersion("not-a-real-version")


def test_use_version_clones_resolved_tag_when_versionsdir_missing(tmp_path, monkeypatch):
    missing_dir = tmp_path / "versions"
    cloned_args = []

    monkeypatch.setattr(versionchooser, "VERSIONSDIR", str(missing_dir))
    monkeypatch.setattr(versionchooser, "_psychopyComponentsImported", lambda: [])
    monkeypatch.setattr(versionchooser, "fullVersion", lambda _partial: psychopy.__version__)
    monkeypatch.setattr(versionchooser, "_clone", lambda ver: cloned_args.append(ver))

    assert useVersion("latest") == psychopy.__version__
    assert cloned_args == [psychopy.__version__]


def test_ensure_python_compatibility_handles_latest_and_version_instance(monkeypatch):
    monkeypatch.setattr(versionchooser, "latestVersion", lambda: psychopy.__version__)

    ensurePythonCompatibility("latest")
    ensurePythonCompatibility("")
    ensurePythonCompatibility(Version(psychopy.__version__))

    with pytest.raises(EnvironmentError):
        ensurePythonCompatibility("2020.1.0")


def test_version_range_accepts_version_instances_in_init_and_setters():
    ver_range = VersionRange(first=Version("2023.1.0"), last=Version("2023.2.0"))

    assert ver_range.first == Version("2023.1.0")
    assert ver_range.last == Version("2023.2.0")
    assert Version("2023.1.5") in ver_range
    assert "2023.1.5" in ver_range
    assert Version("2022.2.0") not in ver_range
    assert Version("2024.1.0") not in ver_range

    ver_range.first = Version("2024.1.0")
    ver_range.last = Version("2024.2.0")
    assert ver_range.first == Version("2024.1.0")
    assert ver_range.last == Version("2024.2.0")

    ver_range.first = None
    ver_range.last = "2025.1.0"
    assert ver_range.first is None
    assert ver_range.last == Version("2025.1.0")


def test_switch_to_version_formats_requested_version_in_runtime_error(tmp_path, monkeypatch):
    monkeypatch.setitem(versionchooser.prefs.paths, "userPrefsDir", str(tmp_path))
    monkeypatch.setattr(versionchooser, "VERSIONSDIR", str(tmp_path))

    def _fail_checkout(_ver):
        raise OSError("error: pathspec '99.9.9' did not match any file(s) known to git")

    monkeypatch.setattr(versionchooser, "_checkout", _fail_checkout)

    with pytest.raises(RuntimeError) as exc_info:
        versionchooser._switchToVersion("99.9.9")

    assert str(exc_info.value) == "'99.9.9' is not a valid PsychoPy version."
    assert "{}" not in str(exc_info.value)


def test_checkout_logs_clean_command_string_without_character_spacing(monkeypatch):
    logged = []

    monkeypatch.setattr(versionchooser, "currentTag", lambda: "2025.1.0")
    monkeypatch.setattr(
        versionchooser,
        "_localVersions",
        lambda forceCheck=False: ["2026.2.0", "2025.1.0"],
    )
    monkeypatch.setattr(
        versionchooser,
        "_call_process",
        lambda _cmd, log=True: (SimpleNamespace(returncode=0), b"", b""),
    )
    monkeypatch.setattr(versionchooser.logging, "exp", lambda msg: logged.append(msg))

    assert versionchooser._checkout("2026.2.0") == "2026.2.0"
    assert logged == ["Success:  git checkout 2026.2.0"]
