#!/usr/bin/env python
# -*- coding: utf-8 -*-

# Part of the PsychoPy library
# Copyright (C) 2002-2018 Jonathan Peirce (C) 2019-2025 Open Science Tools Ltd.
# Distributed under the terms of the GNU General Public License (GPL).

"""Frame slots in GPU memory shared by the web browser server and stimulus.

The server allocates each slot's memory, and two semaphores per slot, with
Vulkan (see `_vkshare`) and both processes import them into OpenGL as
textures, so frames are passed without copying them through the CPU. Who may
use a slot follows the same messages as frames in shared memory (`frame` and
`release`, see `_protocol`), and the semaphores order the GPU's work to match:

* the server renders into a slot, signals its *ready* semaphore and sends
  `frame`; the stimulus waits on *ready* before drawing it;
* the stimulus signals the slot's *done* semaphore once it no longer draws it
  and sends `release`; the server waits on *done* before rendering into it
  again.

Each side only waits on a semaphore after the message saying the other side
has signalled it (and flushed), as waiting on one nobody signals stalls the
GPU.

A new set of slots is first checked: the server fills each with a color, and
the stimulus reads them back, so a driver that can't share memory this way is
found before any frame is lost, and the stimulus falls back to frames in
shared memory.

The server imports this module as a script, without importing PsychoPy (see
`_glext`).
"""

import ctypes
import os
import sys

if __package__:
    from ._glext import GL
else:  # imported by the server, as a script
    from _glext import GL

_WINDOWS = sys.platform == 'win32'
if _WINDOWS:
    import _winapi

__all__ = ['GPUShareError', 'GLSlots', 'checkColor', 'closeHandles']

# the semaphores carry no layout transitions between APIs (only OpenGL uses
# the textures), so the general layout is used throughout
_LAYOUT = GL.GL_LAYOUT_GENERAL_EXT


class GPUShareError(RuntimeError):
    """Frames can't be shared on the GPU."""


def checkColor(slot):
    """Color (RGBA bytes) a slot is filled with to check it was shared."""
    return (40 + 70 * slot) % 256, 200 - 50 * slot, 90 + slot, 255


class GLSlots:
    """Shared frame slots, imported into the current OpenGL context.

    Make, use and delete it with that context (or one sharing its objects)
    current.

    Parameters
    ----------
    width, height : int
        Size of the frames in pixels.
    memSize : int
        Size of each slot's memory in bytes.
    memFds, readyFds, doneFds : list of int
        Handles of each slot's memory and semaphores: file descriptors, or NT
        handles on Windows. They are handed over, so the caller mustn't close
        them, even if this raises (OpenGL takes file descriptors it imports,
        and NT handles are closed here once imported, as it keeps its own
        reference to what they are for).
    interpolate : bool
        Whether to interpolate linearly when drawing the textures scaled.

    Raises
    ------
    GPUShareError
        If importing them fails.

    """
    def __init__(self, width, height, memSize, memFds, readyFds, doneFds,
                 interpolate=True):
        self.width = int(width)
        self.height = int(height)
        self.nSlots = len(memFds)
        n = self.nSlots
        self.memories = (ctypes.c_uint * n)()
        self.textures = (ctypes.c_uint * n)()
        self.ready = (ctypes.c_uint * n)()
        self.done = (ctypes.c_uint * n)()
        self._framebuffers = None
        self._interpolate = bool(interpolate)
        self._filterNeedsUpdate = False
        if _WINDOWS:
            def importMemory(memory, handle):
                GL.glImportMemoryWin32HandleEXT(
                    memory, int(memSize), GL.GL_HANDLE_TYPE_OPAQUE_WIN32_EXT,
                    handle)

            def importSemaphore(semaphore, handle):
                GL.glImportSemaphoreWin32HandleEXT(
                    semaphore, GL.GL_HANDLE_TYPE_OPAQUE_WIN32_EXT, handle)
        else:
            def importMemory(memory, fd):
                GL.glImportMemoryFdEXT(
                    memory, int(memSize), GL.GL_HANDLE_TYPE_OPAQUE_FD_EXT, fd)

            def importSemaphore(semaphore, fd):
                GL.glImportSemaphoreFdEXT(
                    semaphore, GL.GL_HANDLE_TYPE_OPAQUE_FD_EXT, fd)
        GL.getErrors()
        try:
            GL.glCreateMemoryObjectsEXT(n, self.memories)
            dedicated = ctypes.c_int(1)
            for i in range(n):
                GL.glMemoryObjectParameterivEXT(
                    self.memories[i], GL.GL_DEDICATED_MEMORY_OBJECT_EXT,
                    ctypes.byref(dedicated))
                importMemory(self.memories[i], memFds[i])
            GL.glGenTextures(n, self.textures)
            for i in range(n):
                GL.glBindTexture(GL.GL_TEXTURE_2D, self.textures[i])
                GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_TILING_EXT,
                                   GL.GL_OPTIMAL_TILING_EXT)
                GL.glTexStorageMem2DEXT(
                    GL.GL_TEXTURE_2D, 1, GL.GL_RGBA8, self.width, self.height,
                    self.memories[i], 0)
                self._applyFilter()
                GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S,
                                   GL.GL_CLAMP_TO_EDGE)
                GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T,
                                   GL.GL_CLAMP_TO_EDGE)
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
            GL.glGenSemaphoresEXT(n, self.ready)
            GL.glGenSemaphoresEXT(n, self.done)
            for i in range(n):
                importSemaphore(self.ready[i], readyFds[i])
                importSemaphore(self.done[i], doneFds[i])
        except GL.GLException as err:  # e.g. a function the driver lacks
            self.delete()
            raise GPUShareError(str(err))
        finally:
            if _WINDOWS:
                closeHandles(list(memFds) + list(readyFds) + list(doneFds))
        errors = GL.getErrors()
        if errors:
            self.delete()
            raise GPUShareError("Importing shared frames failed (OpenGL "
                                "errors {})".format([hex(e) for e in errors]))

    def _applyFilter(self):
        texFilter = GL.GL_LINEAR if self._interpolate else GL.GL_NEAREST
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER,
                           texFilter)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER,
                           texFilter)

    @property
    def interpolate(self):
        """Whether to interpolate linearly when drawing scaled (`bool`),
        applied as each texture is next bound."""
        return self._interpolate

    @interpolate.setter
    def interpolate(self, value):
        if bool(value) != self._interpolate:
            self._interpolate = bool(value)
            self._filterNeedsUpdate = True

    def bind(self, slot):
        """Bind a slot's texture to the active texture unit."""
        GL.glBindTexture(GL.GL_TEXTURE_2D, self.textures[slot])
        if self._filterNeedsUpdate:
            for i in range(self.nSlots):
                GL.glBindTexture(GL.GL_TEXTURE_2D, self.textures[i])
                self._applyFilter()
            self._filterNeedsUpdate = False
            GL.glBindTexture(GL.GL_TEXTURE_2D, self.textures[slot])

    def _semaphoreOp(self, func, semaphores, slot):
        texture = (ctypes.c_uint * 1)(self.textures[slot])
        layout = (ctypes.c_uint * 1)(_LAYOUT)
        func(semaphores[slot], 0, None, 1, texture, layout)

    def waitReady(self, slot):
        """Make the GPU wait until the server has rendered into a slot (only
        after its `frame` message)."""
        self._semaphoreOp(GL.glWaitSemaphoreEXT, self.ready, slot)

    def signalReady(self, slot):
        """Signal that a slot has been rendered into (flush before telling the
        stimulus)."""
        self._semaphoreOp(GL.glSignalSemaphoreEXT, self.ready, slot)

    def waitDone(self, slot):
        """Make the GPU wait until the stimulus has finished with a slot (only
        after its `release` message)."""
        self._semaphoreOp(GL.glWaitSemaphoreEXT, self.done, slot)

    def signalDone(self, slot):
        """Signal that a slot is no longer drawn (flush before telling the
        server)."""
        self._semaphoreOp(GL.glSignalSemaphoreEXT, self.done, slot)

    def framebuffer(self, slot):
        """Framebuffer drawing to a slot's texture, made in the current context
        when first asked for (framebuffers aren't shared between contexts)."""
        if self._framebuffers is None:
            self._framebuffers = (ctypes.c_uint * self.nSlots)()
            GL.glGenFramebuffers(self.nSlots, self._framebuffers)
            previous = ctypes.c_int(0)
            GL.glGetIntegerv(GL.GL_DRAW_FRAMEBUFFER_BINDING,
                             ctypes.byref(previous))
            for i in range(self.nSlots):
                GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, self._framebuffers[i])
                GL.glFramebufferTexture2D(
                    GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0,
                    GL.GL_TEXTURE_2D, self.textures[i], 0)
                status = GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER)
                if status != GL.GL_FRAMEBUFFER_COMPLETE:
                    GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, previous.value)
                    raise GPUShareError(
                        "Shared frame can't be drawn to (framebuffer status "
                        "{})".format(hex(status)))
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, previous.value)
        return self._framebuffers[slot]

    def fillCheckColors(self):
        """Fill each slot with its check color and signal it ready (server)."""
        previous = ctypes.c_int(0)
        GL.glGetIntegerv(GL.GL_DRAW_FRAMEBUFFER_BINDING,
                         ctypes.byref(previous))
        scissor = GL.glIsEnabled(GL.GL_SCISSOR_TEST)
        GL.glDisable(GL.GL_SCISSOR_TEST)
        for i in range(self.nSlots):
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, self.framebuffer(i))
            r, g, b, a = checkColor(i)
            GL.glClearColor(r / 255., g / 255., b / 255., a / 255.)
            GL.glClear(GL.GL_COLOR_BUFFER_BIT)
            self.signalReady(i)
        if scissor:
            GL.glEnable(GL.GL_SCISSOR_TEST)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, previous.value)
        GL.glFlush()

    def readCheckColors(self):
        """Wait for each slot, read its center pixel back, then signal it done
        (stimulus). Stalls until the GPU has finished, so only done once.

        Returns
        -------
        list of tuple
            RGBA bytes read from each slot.

        """
        previousDraw = ctypes.c_int(0)
        previousRead = ctypes.c_int(0)
        GL.glGetIntegerv(GL.GL_DRAW_FRAMEBUFFER_BINDING,
                         ctypes.byref(previousDraw))
        GL.glGetIntegerv(GL.GL_READ_FRAMEBUFFER_BINDING,
                         ctypes.byref(previousRead))
        pixel = (ctypes.c_ubyte * 4)()
        colors = []
        for i in range(self.nSlots):
            self.waitReady(i)
            GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, self.framebuffer(i))
            GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, 1)
            GL.glReadPixels(self.width // 2, self.height // 2, 1, 1,
                            GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, pixel)
            colors.append(tuple(pixel))
            self.signalDone(i)
        GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, previousRead.value)
        GL.glBindFramebuffer(GL.GL_DRAW_FRAMEBUFFER, previousDraw.value)
        GL.glFlush()
        return colors

    def delete(self):
        """Delete the textures, framebuffers, memory and semaphores."""
        try:
            if self._framebuffers is not None:
                GL.glDeleteFramebuffers(self.nSlots, self._framebuffers)
                self._framebuffers = None
            if any(self.textures):
                GL.glDeleteTextures(self.nSlots, self.textures)
            if any(self.ready):
                GL.glDeleteSemaphoresEXT(self.nSlots, self.ready)
            if any(self.done):
                GL.glDeleteSemaphoresEXT(self.nSlots, self.done)
            if any(self.memories):
                GL.glDeleteMemoryObjectsEXT(self.nSlots, self.memories)
        except Exception:  # e.g. the context has gone at exit
            pass
        n = self.nSlots
        self.textures = (ctypes.c_uint * n)()
        self.ready = (ctypes.c_uint * n)()
        self.done = (ctypes.c_uint * n)()
        self.memories = (ctypes.c_uint * n)()


def closeHandles(handles):
    """Close handles which weren't handed to `GLSlots`: file descriptors, or
    NT handles on Windows."""
    for handle in handles:
        try:
            if _WINDOWS:
                _winapi.CloseHandle(handle)
            else:
                os.close(handle)
        except OSError:
            pass
