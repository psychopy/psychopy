# -*- coding: utf-8 -*-
"""Tests for psychopy.tools.pkgtools."""

import importlib.metadata
from pathlib import Path, PurePosixPath

import psychopy.tools.pkgtools as pkgtools


class _FakePopen:
    def __init__(self, stdout="", stderr="", returncode=0):
        self._stdout = stdout
        self._stderr = stderr
        self.returncode = returncode

    def communicate(self):
        return self._stdout, self._stderr


def test_uninstallPackage_returns_true_on_success(monkeypatch):
    """Verify uninstallPackage() returns True when pip exits cleanly with empty stderr."""
    monkeypatch.setattr(
        pkgtools.sp,
        'Popen',
        lambda *args, **kwargs: _FakePopen(
            stdout="Successfully uninstalled demo-pkg\n",
            stderr="",
            returncode=0,
        ),
    )

    ok, info = pkgtools.uninstallPackage("demo-pkg")
    assert ok is True
    assert "demo-pkg" in info["cmd"]
    assert info["stdout"] == "Successfully uninstalled demo-pkg\n"
    assert info["stderr"] == ""


def test_uninstallPackage_returns_false_on_stderr(monkeypatch):
    """Verify uninstallPackage() returns False when pip writes errors/warnings to stderr."""
    errMsg = "WARNING: Skipping demo-pkg as it is not installed.\n"
    monkeypatch.setattr(
        pkgtools.sp,
        'Popen',
        lambda *args, **kwargs: _FakePopen(stdout="", stderr=errMsg, returncode=0),
    )

    ok, info = pkgtools.uninstallPackage("demo-pkg")
    assert ok is False
    assert info["stderr"] == errMsg


def test_uninstallPackage_returns_false_on_nonzero_returncode(monkeypatch):
    """Verify uninstallPackage() returns False when pip exits non-zero even with empty stderr."""
    monkeypatch.setattr(
        pkgtools.sp,
        'Popen',
        lambda *args, **kwargs: _FakePopen(stdout="Error", stderr="", returncode=1),
    )

    ok, info = pkgtools.uninstallPackage("demo-pkg")
    assert ok is False
    assert info["stdout"] == "Error"


def test_uninstallUserPackage_removes_empty_parent_directory(tmp_path, monkeypatch):
    """Verify _uninstallUserPackage() removes empty parent directories via rmdir()."""
    pkgDir = tmp_path / "demo_pkg"
    pkgDir.mkdir()
    modFile = pkgDir / "mod.py"
    modFile.write_text("x = 1\n", encoding="utf-8")

    distDir = tmp_path / "demo_pkg-1.0.dist-info"
    distDir.mkdir()
    metaFile = distDir / "METADATA"
    metaFile.write_text("Name: demo-pkg\nVersion: 1.0\n", encoding="utf-8")

    class _FakeDist:
        files = [
            PurePosixPath("demo_pkg/mod.py"),
            PurePosixPath("demo_pkg-1.0.dist-info/METADATA"),
        ]

        def locate_file(self, relPath):
            return tmp_path / Path(str(relPath))

    monkeypatch.setattr(pkgtools, 'getUserPackagesPath', lambda: str(tmp_path))
    monkeypatch.setattr(importlib.metadata, 'distribution', lambda name: _FakeDist())

    ok, info = pkgtools._uninstallUserPackage("demo-pkg")
    assert ok is True
    assert not modFile.exists()
    assert not pkgDir.exists()
    assert not metaFile.exists()
    assert not distDir.exists()
    assert "Could not remove" not in info["stdout"]


def test_uninstallUserPackage_handles_rmdir_oserror(tmp_path, monkeypatch):
    """Verify _uninstallUserPackage() catches OSError on rmdir() and logs the parent directory."""
    pkgDir = tmp_path / "locked_pkg"
    pkgDir.mkdir()
    modFile = pkgDir / "mod.py"
    modFile.write_text("x = 1\n", encoding="utf-8")

    class _FakeDist:
        files = [PurePosixPath("locked_pkg/mod.py")]

        def locate_file(self, relPath):
            return tmp_path / Path(str(relPath))

    origRmdir = Path.rmdir

    def _failingRmdir(self):
        if self == pkgDir:
            raise OSError("directory busy")
        return origRmdir(self)

    monkeypatch.setattr(pkgtools, 'getUserPackagesPath', lambda: str(tmp_path))
    monkeypatch.setattr(importlib.metadata, 'distribution', lambda name: _FakeDist())
    monkeypatch.setattr(Path, 'rmdir', _failingRmdir)

    ok, info = pkgtools._uninstallUserPackage("locked-pkg")
    assert ok is True
    assert not modFile.exists()
    assert f"Could not remove {pkgDir}, reason:" in info["stdout"]
    assert "directory busy" in info["stdout"]


def test_uninstallUserPackage_preserves_user_packages_root(tmp_path, monkeypatch):
    """Verify uninstalling a top-level single-file module leaves userPackagePath intact."""
    root = tmp_path / "user_packages"
    root.mkdir()
    modFile = root / "singlemod.py"
    modFile.write_text("x = 1\n", encoding="utf-8")

    distDir = root / "singlemod-1.0.dist-info"
    distDir.mkdir()
    metaFile = distDir / "METADATA"
    metaFile.write_text("Name: singlemod\nVersion: 1.0\n", encoding="utf-8")

    class _FakeDist:
        files = [
            PurePosixPath("singlemod-1.0.dist-info/METADATA"),
            PurePosixPath("singlemod.py"),
        ]

        def locate_file(self, relPath):
            return root / Path(str(relPath))

    monkeypatch.setattr(pkgtools, 'getUserPackagesPath', lambda: str(root))
    monkeypatch.setattr(importlib.metadata, 'distribution', lambda name: _FakeDist())

    ok, info = pkgtools._uninstallUserPackage("singlemod")
    assert ok is True
    assert not modFile.exists()
    assert not distDir.exists()
    assert root.exists()
    assert "Could not remove" not in info["stdout"]
