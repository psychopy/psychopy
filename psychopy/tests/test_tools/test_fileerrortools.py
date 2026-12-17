#!/usr/bin/env python
# -*- coding: utf-8 -*-

import pytest
import os
import shutil
from tempfile import mkstemp, mkdtemp, NamedTemporaryFile

from psychopy.tools.fileerrortools import handleFileCollision


def test_handleFileCollision_overwrite():
    fd, path = mkstemp()
    os.close(fd)
    try:
        handled_path = handleFileCollision(fileName=path,
                                           fileCollisionMethod='overwrite')

        assert path == handled_path
    finally:
        if os.path.exists(path):
            os.remove(path)


def test_handleFileCollision_fail():
    fd, path = mkstemp()
    os.close(fd)
    try:
        with pytest.raises(IOError):
            handleFileCollision(fileName=path,
                                fileCollisionMethod='fail')
    finally:
        if os.path.exists(path):
            os.remove(path)


def test_handleFileCollision_rename_file_does_not_exist():
    temp_dir = mkdtemp()

    # Create temporary file and close it (to destroy it). We simply use this
    # procedure to grab a unique file name.
    with NamedTemporaryFile(dir=temp_dir) as f:
        path = f.name

    handled_path = handleFileCollision(fileName=path,
                                       fileCollisionMethod='rename')
    assert path == handled_path


def test_handleFileCollision_rename_file_exists():
    temp_dir = mkdtemp()

    # Create temporary file and close it (to destroy it). We simply use this
    # procedure to grab a unique file name.
    with NamedTemporaryFile(dir=temp_dir, suffix='.xyz') as f:
        path = f.name

        handled_path = handleFileCollision(fileName=path,
                                           fileCollisionMethod='rename')
    filename, suffix = os.path.splitext(path)
    expected_path = '%s_1%s' % (filename, suffix)

    assert handled_path == expected_path
    os.rmdir(temp_dir)


def test_handleFileCollision_rename_multiple_files_exists():
    temp_dir = mkdtemp()
    path = os.path.join(temp_dir, 'test.txt')

    filename, suffix = os.path.splitext(path)

    # Create a file to start with.
    with open(path, 'w') as f:
        f.write('foo')

    # Now handle collisions of files with the same name.
    for i, _ in enumerate(range(10), start=1):
        handled_path = handleFileCollision(fileName=path,
                                           fileCollisionMethod='rename')

        expected_path = '%s_%i%s' % (filename, i, suffix)
        assert handled_path == expected_path

        # We need to write something to the file to create it.
        with open(handled_path, 'w') as f:
            f.write('foo')

    shutil.rmtree(temp_dir)


def test_handleFileCollision_invalid_method():
    fd, path = mkstemp()
    os.close(fd)
    try:
        with pytest.raises(ValueError):
            handleFileCollision(fileName=path,
                                fileCollisionMethod='invalid_value')
    finally:
        if os.path.exists(path):
            os.remove(path)


def test_handleFileCollision_rename_extensionless_file_exists(tmp_path):
    """Renaming an existing extensionless file must append _1 instead of raising OSError."""
    path = tmp_path / "datafile"
    path.write_text("existing")

    handled_path = handleFileCollision(fileName=str(path),
                                       fileCollisionMethod='rename')
    assert handled_path == str(tmp_path / "datafile_1")


def test_handleFileCollision_rename_extensionless_multiple_collisions(tmp_path):
    """Repeated collisions on an extensionless file increment _1, _2, _3."""
    base = tmp_path / "datafile"
    base.write_text("0")

    for i in range(1, 4):
        handled_path = handleFileCollision(fileName=str(base),
                                           fileCollisionMethod='rename')
        expected = tmp_path / f"datafile_{i}"
        assert handled_path == str(expected)
        expected.write_text(str(i))


def test_handleFileCollision_rename_extensionless_sibling_extensions(tmp_path):
    """Extensionless stems (e.g. ExperimentHandler) still avoid sibling .ext collisions."""
    base = tmp_path / "datafile"
    (tmp_path / "datafile.csv").write_text("csv")

    assert handleFileCollision(str(base), "rename") == str(tmp_path / "datafile_1")

    (tmp_path / "datafile_1.psydat").write_text("psydat")
    assert handleFileCollision(str(base), "rename") == str(tmp_path / "datafile_2")


def test_handleFileCollision_rename_extensionless_mixed_collisions(tmp_path):
    """Mixed extensionless and extended siblings both trigger counter increments."""
    base = tmp_path / "datafile"
    base.write_text("plain")
    (tmp_path / "datafile_1.csv").write_text("csv")

    assert handleFileCollision(str(base), "rename") == str(tmp_path / "datafile_2")


def test_handleFileCollision_rename_dot_in_parent_directory(tmp_path):
    """Dots in parent directory names must not be mistaken for file extensions."""
    subdir = tmp_path / "v1.0"
    subdir.mkdir()

    plain = subdir / "datafile"
    plain.write_text("plain")
    assert handleFileCollision(str(plain), "rename") == str(subdir / "datafile_1")

    csv_file = subdir / "results.csv"
    csv_file.write_text("a,b\n1,2\n")
    assert handleFileCollision(str(csv_file), "rename") == str(subdir / "results_1.csv")
    (subdir / "results_1.csv").write_text("a,b\n3,4\n")
    assert handleFileCollision(str(csv_file), "rename") == str(subdir / "results_2.csv")


def test_handleFileCollision_extensionless_overwrite_and_fail(tmp_path):
    """Overwrite and fail modes behave consistently on extensionless files."""
    path = tmp_path / "datafile"
    path.write_text("existing")

    assert handleFileCollision(str(path), "overwrite") == str(path)
    with pytest.raises(OSError):
        handleFileCollision(str(path), "fail")


if __name__ == '__main__':
    test_handleFileCollision_overwrite()
    test_handleFileCollision_fail()
    test_handleFileCollision_rename_file_does_not_exist()
    test_handleFileCollision_rename_file_exists()
    test_handleFileCollision_rename_multiple_files_exists()
    test_handleFileCollision_invalid_method()
