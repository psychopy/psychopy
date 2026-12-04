#!/usr/bin/env python
# -*- coding: utf-8 -*-

# Part of the PsychoPy library
# Copyright (C) 2002-2018 Jonathan Peirce (C) 2019-2025 Open Science Tools Ltd.
# Distributed under the terms of the GNU General Public License (GPL).

"""OpenGL for sharing frames between processes on the GPU.

Frames can be passed from the web browser server to the stimulus without
leaving the GPU, as textures in memory both processes import with the
`GL_EXT_memory_object` extensions, synchronized with semaphores imported with
the `GL_EXT_semaphore` ones (see `_gpushare`), as file descriptors (`_fd`)
or, on Windows, NT handles (`_win32`).

Both processes use PsychoPy's OpenGL bindings (`psychopy.tools.opengl`), as
`GL`. The server imports this module as a script, without importing PsychoPy,
so it loads its own copy of them by path, which it can as they only use the
standard library.
"""

import importlib.util
import sys
from pathlib import Path

__all__ = ['GL', 'SHARING_EXTENSIONS', 'supportsSharing', 'uuids']

# name the server's copy of the bindings is loaded as
_STANDALONE_NAME = '_psychopy_opengl'


def _loadStandalone():
    """Load `psychopy.tools.opengl` without importing PsychoPy (whose
    `__init__` imports pyglet and loads the preferences)."""
    if _STANDALONE_NAME in sys.modules:
        return sys.modules[_STANDALONE_NAME]
    package = Path(__file__).resolve().parents[2] / 'tools' / 'opengl'
    spec = importlib.util.spec_from_file_location(
        _STANDALONE_NAME, package / '__init__.py',
        submodule_search_locations=[str(package)])
    if spec is None or spec.loader is None:
        raise ImportError("Can't load the OpenGL bindings from {}".format(
            package))
    module = importlib.util.module_from_spec(spec)
    sys.modules[_STANDALONE_NAME] = module  # for its relative imports
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[_STANDALONE_NAME]
        raise
    return module


if __package__:  # in PsychoPy, as `psychopy.visual.web._glext`
    from psychopy.tools import opengl as GL
else:  # in the server, as a script
    GL = _loadStandalone()

# extensions both processes need to share frames on the GPU, importing NT
# handles on Windows and file descriptors elsewhere
if sys.platform == 'win32':
    SHARING_EXTENSIONS = (
        'GL_EXT_memory_object', 'GL_EXT_memory_object_win32',
        'GL_EXT_semaphore', 'GL_EXT_semaphore_win32')
else:
    SHARING_EXTENSIONS = (
        'GL_EXT_memory_object', 'GL_EXT_memory_object_fd', 'GL_EXT_semaphore',
        'GL_EXT_semaphore_fd')


def supportsSharing():
    """Whether the current context can share frames on the GPU (`bool`)."""
    return set(SHARING_EXTENSIONS) <= GL.gl_info.get_extensions()


def uuids():
    """UUIDs of the device and driver of the current context, which must match
    between processes sharing memory.

    Returns
    -------
    tuple
        `(deviceUUID, driverUUID)` as hex strings.

    """
    device = (GL.GLubyte * GL.GL_UUID_SIZE_EXT)()
    driver = (GL.GLubyte * GL.GL_UUID_SIZE_EXT)()
    GL.glGetUnsignedBytei_vEXT(GL.GL_DEVICE_UUID_EXT, 0, device)
    GL.glGetUnsignedBytevEXT(GL.GL_DRIVER_UUID_EXT, driver)
    return bytes(device).hex(), bytes(driver).hex()
