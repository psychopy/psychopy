#!/usr/bin/env python
# -*- coding: utf-8 -*-

import importlib.util
import subprocess
import sys

import pytest

# pretend that PyQt6 is installed but its DLLs can't be loaded
brokenPyQt6 = """
import sys

class BrokenPyQt6:
    def find_spec(self, name, path=None, target=None):
        if name.startswith("PyQt6."):
            raise ImportError("DLL load failed")

sys.meta_path.insert(0, BrokenPyQt6())
from psychopy.gui import qtgui
print(qtgui.haveQt)
"""


@pytest.mark.needs_qt
@pytest.mark.skipif(
    not (importlib.util.find_spec("PyQt5") and importlib.util.find_spec("PyQt6")),
    reason="needs both PyQt5 and PyQt6"
)
def test_fallbackToPyQt5():
    """
    Check that PyQt5 is used if PyQt6 is installed but can't be loaded.
    """
    result = subprocess.run(
        [sys.executable, "-c", brokenPyQt6], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.split()[-1] == "PyQt5"
