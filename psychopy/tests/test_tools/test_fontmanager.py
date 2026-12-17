# -*- coding: utf-8 -*-
"""
Tests for psychopy.tools.fontmanager: which copy of a font is used when
there's more than one.

"""
import shutil
import sys
from pathlib import Path

import pytest

from psychopy import prefs
from psychopy.tools import fontmanager
from psychopy.tools.fontmanager import FontManager, findFontFiles

FONT_FILE = Path(prefs.paths['assets']) / "fonts" / "IndieFlower-Regular.ttf"
FAMILY = "Indie Flower"


@pytest.fixture
def fonts(tmp_path):
    """A FontManager and two copies of a font file, with the manager's
    (class-wide) font lists put back afterwards, so the copies, which are
    deleted with `tmp_path`, aren't left in them. The manager isn't
    initialised, as that searches for every font again."""
    manager = FontManager.__new__(FontManager)
    savedInfos = {family: {style: list(infos)
                           for style, infos in styles.items()}
                  for family, styles in manager._fontInfos.items()}
    savedStyles = list(manager.fontStyles)
    savedGLFonts = dict(manager._glFonts)
    copies = []
    for name in ("a", "b"):
        folder = tmp_path / name
        folder.mkdir()
        copies.append(Path(shutil.copy(FONT_FILE, folder)))
    yield manager, copies
    manager._fontInfos.clear()
    manager._fontInfos.update(savedInfos)
    manager.fontStyles[:] = savedStyles
    manager._glFonts.clear()
    manager._glFonts.update(savedGLFonts)


def usedPath(manager):
    return Path(manager.getFontsMatching(FAMILY, fallback=False)[0].path)


def test_last_added_copy_is_used(fonts):
    manager, (first, second) = fonts
    manager.addFontFile(first)
    assert usedPath(manager) == first
    manager.addFontFile(second)
    assert usedPath(manager) == second
    # adding a known file again makes it the one used, without a duplicate
    manager.addFontFile(first)
    assert usedPath(manager) == first
    paths = [Path(info.path)
             for info in manager.getFontsMatching(FAMILY, fallback=False)]
    assert paths.count(first) == 1
    assert paths.count(second) == 1


def test_same_file_spelled_differently_isnt_duplicated(fonts):
    manager, (first, second) = fonts
    manager.addFontFile(first)
    manager.addFontFile(second)
    manager.addFontFile(str(first.parent / ".." / "a" / first.name))
    paths = [fontmanager._pathKey(info.path)
             for info in manager.getFontsMatching(FAMILY, fallback=False)]
    assert paths.count(fontmanager._pathKey(first)) == 1
    assert paths[0] == fontmanager._pathKey(first)


def test_font_directory_is_used(fonts):
    manager, (first, second) = fonts
    manager.addFontFile(first)
    manager.addFontDirectory(second.parent)
    assert usedPath(manager) == second


def test_getFont_loads_the_copy_used(fonts):
    manager, (first, second) = fonts
    manager.addFontFile(first)
    fromFirst = manager.getFont(FAMILY, size=20)
    assert Path(fromFirst.filename) == first
    # copies have the same name, but aren't the same cached font
    manager.addFontFile(second)
    fromSecond = manager.getFont(FAMILY, size=20)
    assert Path(fromSecond.filename) == second
    assert fromSecond is not fromFirst


def test_findFontFiles_order(tmp_path):
    """System (or given) folders come before the app's, then the user's, then
    the current folder's, so the most specific copy is added last; files are
    in order of path within a folder."""
    given = tmp_path / "given"
    local = tmp_path / "experiment" / "fonts"
    for folder in (given, local):
        folder.mkdir(parents=True)
    for name in ("b.ttf", "a.ttf"):
        shutil.copy(FONT_FILE, given / name)
    shutil.copy(FONT_FILE, local / "c.ttf")

    found = [Path(p) for p in findFontFiles(
        [given], recursive=False, currentDir=tmp_path / "experiment")]

    def firstIndexIn(folder):
        folder = Path(folder).resolve()
        return next(i for i, p in enumerate(found)
                    if folder in Path(p).resolve().parents)

    assert found[:2] == [given / "a.ttf", given / "b.ttf"]
    assert found[-1].name == "c.ttf"
    appFonts = Path(prefs.paths['assets']) / "fonts"
    assert 2 <= firstIndexIn(appFonts) < len(found) - 1
    userFonts = Path(prefs.paths['fonts'])
    if any(userFonts.resolve() in p.resolve().parents for p in found):
        assert firstIndexIn(appFonts) < firstIndexIn(userFonts)
    # the list given isn't added to
    folders = [given]
    findFontFiles(folders, recursive=False)
    assert folders == [given]


@pytest.mark.parametrize("platform, folders", [
    ("darwin", "_OSXFontDirectories"),
    ("linux", "_X11FontDirectories"),
])
def test_default_folder_lists_arent_added_to(monkeypatch, platform, folders):
    monkeypatch.setattr(sys, "platform", platform)
    before = list(getattr(fontmanager, folders))
    findFontFiles(recursive=False)
    findFontFiles(recursive=False)
    assert getattr(fontmanager, folders) == before
