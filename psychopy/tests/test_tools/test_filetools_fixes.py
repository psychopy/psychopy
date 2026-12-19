# -*- coding: utf-8 -*-
"""Regression tests for `DictStorage.save` and `_synonymiseExtensions`."""
import atexit
import json
from pathlib import Path

import pytest

from psychopy.tools.filetools import (
    DictStorage,
    KnownProjects,
    _synonymiseExtensions,
)


@pytest.fixture
def track_storage():
    """Track DictStorage instances and disable their atexit save hooks on teardown."""
    created = []

    def _register(storage):
        created.append(storage)
        return storage

    try:
        yield _register
    finally:
        for storage in created:
            storage._deleted = True
            atexit.unregister(storage.__del__)


def test_dictstorage_save_bare_filename_in_cwd(tmp_path, monkeypatch, track_storage):
    monkeypatch.chdir(tmp_path)
    store = track_storage(DictStorage("store.json"))
    store["token"] = "abc123"

    store.save()

    saved_file = tmp_path / "store.json"
    assert saved_file.is_file()
    assert json.loads(saved_file.read_text(encoding="utf-8")) == {"token": "abc123"}


def test_dictstorage_save_explicit_bare_filename_and_path(tmp_path, monkeypatch, track_storage):
    monkeypatch.chdir(tmp_path)
    store = track_storage(DictStorage(str(tmp_path / "initial.json")))
    store["count"] = 3

    store.save("override.json")
    store.save(Path("override_path.json"))

    assert json.loads((tmp_path / "override.json").read_text(encoding="utf-8")) == {"count": 3}
    assert json.loads((tmp_path / "override_path.json").read_text(encoding="utf-8")) == {"count": 3}


def test_dictstorage_save_creates_missing_nested_directory(tmp_path, track_storage):
    target = tmp_path / "nested" / "sub" / "store.json"
    store = track_storage(DictStorage(str(target)))
    store["nested"] = True

    store.save()

    assert target.is_file()
    assert json.loads(target.read_text(encoding="utf-8")) == {"nested": True}


def test_knownprojects_save_bare_filename_purges_empty_local_root(
    tmp_path, monkeypatch, track_storage
):
    monkeypatch.chdir(tmp_path)
    projects = track_storage(KnownProjects("projects.json"))
    projects["valid"] = {"localRoot": str(tmp_path)}
    projects["empty"] = {"localRoot": ""}

    projects.save()

    assert "empty" not in projects
    assert "valid" in projects
    saved_file = tmp_path / "projects.json"
    assert saved_file.is_file()
    assert json.loads(saved_file.read_text(encoding="utf-8")) == {
        "valid": {"localRoot": str(tmp_path)}
    }


def test_synonymise_extensions_handles_multi_dot_filenames():
    assets = {
        "my.stim.png": "my.stim.png",
        "clip.v1.2.mp4": "clip.v1.2.mp4",
        "tone.440.hz.wav": "tone.440.hz.wav",
    }

    result = _synonymiseExtensions(assets)

    assert result["my.stim.png"] == "my.stim.png"
    assert result["my.stim.jpg"] == "my.stim.png"
    assert result["my.stim.jpeg"] == "my.stim.png"

    for ext in ("mp4", "mov", "mkv", "avi", "wmv"):
        assert result[f"clip.v1.2.{ext}"] == "clip.v1.2.mp4"

    assert result["tone.440.hz.mp3"] == "tone.440.hz.wav"
    assert result["tone.440.hz.wav"] == "tone.440.hz.wav"


def test_synonymise_extensions_preserves_single_dot_and_skips_no_dot():
    assets = {
        "default.png": "default.png",
        "no_extension": "no_extension",
    }

    result = _synonymiseExtensions(assets)

    assert result == {
        "default.png": "default.png",
        "default.jpg": "default.png",
        "default.jpeg": "default.png",
    }
