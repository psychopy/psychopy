# -*- coding: utf-8 -*-
# Part of the PsychoPy library
# Copyright (C) 2026 Open Science Tools Ltd.
# Distributed under the terms of the GNU General Public License (GPL).
"""System wide keyboard event capture on Linux using the kernel evdev interface.

Under Wayland, applications can not observe input that is sent to other
applications, so the X11 RECORD based keyboard hook (pyXHook) only sees key
events while an XWayland window (such as a PsychoPy window) has focus. This
module instead reads keyboard events directly from ``/dev/input/event*``,
which works regardless of the display server and also provides kernel
timestamps for each event.

Reading ``/dev/input/event*`` requires read permission on the device nodes,
which by default are owned by ``root:input`` with mode ``0660``. Either add
the user to the ``input`` group::

    sudo usermod -aG input $USER

or grant read access to the ``psychopy`` group with a udev rule, e.g. in
``/etc/udev/rules.d/99-psychopy-input.rules``::

    SUBSYSTEM=="input", KERNEL=="event*", ENV{ID_INPUT_KEYBOARD}=="1", RUN+="/usr/bin/setfacl -m g:psychopy:r $env{DEVNAME}"

and then log out and back in (or reboot). Note that either option allows any
process run by that user to read all keyboard input.

Key events are translated into iohub key / char values using the X keymap
(via XWayland when running under Wayland), as PsychoPy windows are X11
windows. The evdev key code + 8 is the X key code for the key.
"""

import errno
import fcntl
import glob
import os
import select
import struct
import threading
import time
import unicodedata
import ctypes as ct

from .computer import Computer
from ..constants import EventConstants, ModifierKeyCodes
from ..errors import print2err, printExceptionDetailsToStdErr

# --- Linux input subsystem constants (linux/input.h, linux/input-event-codes.h)

EV_SYN = 0x00
EV_KEY = 0x01
EV_LED = 0x11
EV_MAX = 0x1f

KEY_ENTER = 28
KEY_A = 30
KEY_Z = 44
KEY_CAPSLOCK = 58
KEY_NUMLOCK = 69
KEY_SCROLLLOCK = 70
KEY_MAX = 0x2ff

# BTN_* codes share the EV_KEY event type, but are not keyboard keys.
_BUTTON_CODE_RANGES = ((0x100, 0x160), (0x2c0, 0x2f0))

LED_NUML = 0x00
LED_CAPSL = 0x01
LED_SCROLLL = 0x02
LED_MAX = 0x0f

KEY_RELEASE = 0
KEY_PRESS = 1
KEY_REPEAT = 2

# struct input_event {struct timeval time; __u16 type; __u16 code; __s32 value;}
_INPUT_EVENT = struct.Struct('llHHi')

# ioctl request encoding (asm-generic/ioctl.h, as used on x86 and arm)
_IOC_WRITE = 1
_IOC_READ = 2


def _IOC(direction, nr, size):
    return (direction << 30) | (size << 16) | (ord('E') << 8) | nr


def EVIOCGNAME(length):
    return _IOC(_IOC_READ, 0x06, length)


def EVIOCGLED(length):
    return _IOC(_IOC_READ, 0x19, length)


def EVIOCGBIT(ev_type, length):
    return _IOC(_IOC_READ, 0x20 + ev_type, length)


EVIOCSCLOCKID = _IOC(_IOC_WRITE, 0xa0, struct.calcsize('i'))

# X11 constants
_X_KEYPRESS = 2
_X_KEYRELEASE = 3
_X_SHIFT_MAP_INDEX = 0
_X_LOCK_MAP_INDEX = 1
_X_KEYCODE_OFFSET = 8

# X keysym names (lower case) that map to iohub modifier key names.
_MODIFIER_KEY_NAMES = {
    'shift_l': 'lshift',
    'shift_r': 'rshift',
    'control_l': 'lctrl',
    'control_r': 'rctrl',
    'alt_l': 'lalt',
    'alt_r': 'ralt',
    'super_l': 'lcmd',
    'super_r': 'rcmd',
    'caps_lock': 'capslock',
    'num_lock': 'numlock',
    'scroll_lock': 'scrolllock',
}

# iohub modifier names that reflect a lock state rather than a held key.
_LOCK_MODIFIERS = ('capslock', 'numlock', 'scrolllock')

_DEV_GLOB = '/dev/input/event*'


def _testBit(bitmask, bit):
    byte = bit // 8
    return byte < len(bitmask) and bool(bitmask[byte] & (1 << (bit % 8)))


def _isButtonCode(code):
    return any(lo <= code < hi for lo, hi in _BUTTON_CODE_RANGES)


class KeyboardNode:
    """An open evdev keyboard device node."""

    def __init__(self, path, fd, name, clock_id, has_leds):
        self.path = path
        self.fd = fd
        self.name = name
        self.clock_id = clock_id
        self.has_leds = has_leds
        self.pending = b''

    def close(self):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None


def _readName(fd):
    buf = bytearray(256)
    try:
        fcntl.ioctl(fd, EVIOCGNAME(len(buf)), buf)
    except OSError:
        return ''
    return bytes(buf).split(b'\0', 1)[0].decode('utf-8', 'replace')


def _isKeyboard(fd):
    """True if the evdev device has the keys of a typing keyboard."""
    ev_bits = bytearray(EV_MAX // 8 + 1)
    fcntl.ioctl(fd, EVIOCGBIT(0, len(ev_bits)), ev_bits)
    if not _testBit(ev_bits, EV_KEY):
        return False, False
    key_bits = bytearray(KEY_MAX // 8 + 1)
    fcntl.ioctl(fd, EVIOCGBIT(EV_KEY, len(key_bits)), key_bits)
    is_kb = all(_testBit(key_bits, k) for k in (KEY_A, KEY_Z, KEY_ENTER))
    return is_kb, _testBit(ev_bits, EV_LED)


def openKeyboard(path, clock_id=time.CLOCK_MONOTONIC):
    """Open an evdev node if it is a keyboard.

    Returns
    -------
    KeyboardNode or None
        None if the node is not a keyboard.

    Raises
    ------
    OSError
        If the node can not be opened (e.g. ``errno.EACCES``).
    """
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        is_kb, has_leds = _isKeyboard(fd)
    except OSError:
        # not an evdev device
        os.close(fd)
        return None
    if not is_kb:
        os.close(fd)
        return None
    try:
        fcntl.ioctl(fd, EVIOCSCLOCKID, struct.pack('i', clock_id))
    except OSError:
        # Kernel does not support changing the clock; evdev's default
        # clock is CLOCK_REALTIME.
        clock_id = time.CLOCK_REALTIME
    return KeyboardNode(path, fd, _readName(fd), clock_id, has_leds)


def findKeyboards(dev_glob=_DEV_GLOB, clock_id=time.CLOCK_MONOTONIC,
                  exclude=()):
    """Open all readable evdev keyboards.

    Returns
    -------
    tuple
        (list of KeyboardNode, list of paths that could not be opened due to
        missing permission)
    """
    nodes = []
    denied = []
    for path in sorted(glob.glob(dev_glob)):
        if path in exclude:
            continue
        try:
            node = openKeyboard(path, clock_id)
        except OSError as e:
            if e.errno in (errno.EACCES, errno.EPERM):
                denied.append(path)
            continue
        if node is not None:
            nodes.append(node)
    return nodes, denied


def evdevKeyboardAccess(dev_glob=_DEV_GLOB):
    """Check whether any evdev keyboard can be read by this process.

    Returns
    -------
    tuple
        (True if at least one keyboard node is readable,
         list of paths that could not be opened due to missing permission)
    """
    nodes, denied = findKeyboards(dev_glob)
    for n in nodes:
        n.close()
    return len(nodes) > 0, denied


def kernelClockForGetTime():
    """Return the kernel clock id that psychopy.clock.getTime is based on.

    With psychtoolbox installed getTime is PTB's GetSecs, which on Linux is
    based on CLOCK_REALTIME; otherwise it is time.perf_counter, which is based
    on CLOCK_MONOTONIC. Using the same clock for evdev timestamps keeps the
    offset between the two constant.
    """
    from psychopy import clock as _clock
    if abs(_clock.getTime() - time.clock_gettime(time.CLOCK_REALTIME)) < 1.0:
        return time.CLOCK_REALTIME
    return time.CLOCK_MONOTONIC


def measureClockOffset(get_time, clock_id, samples=5):
    """Return ``get_time() - clock_gettime(clock_id)``.

    Uses the sample with the shortest bracketing interval.
    """
    best = None
    for _ in range(samples):
        t0 = get_time()
        k = time.clock_gettime(clock_id)
        t1 = get_time()
        span = t1 - t0
        if best is None or span < best[0]:
            best = (span, (t0 + t1) / 2.0 - k)
    return best[1]


class XKeyTranslator:
    """Translates X key codes into iohub key, char and modifier information
    using the X server's current keymap."""

    def __init__(self):
        from . import xlib
        self._xlib = xlib
        self._dpy = xlib.XOpenDisplay(None)
        if not self._dpy:
            raise RuntimeError('Could not open X display for key translation.')
        self._root = xlib.XDefaultRootWindow(self._dpy)
        self._event = xlib.XKeyEvent()
        self._event.display = self._dpy
        self._event.root = self._root
        self._event.same_screen = 1
        self._keysym = xlib.KeySym()
        self._buf = ct.create_string_buffer(32)
        self._focus = xlib.Window()
        self._revert = ct.c_int()
        self.modifier_masks = {}
        self.numlock_mask = 0
        self.lock_mask = 1 << _X_LOCK_MAP_INDEX
        self.refreshModifierMapping()

    def refreshModifierMapping(self):
        """Read which X key codes act as which X modifier (Shift, Lock,
        Control, Mod1 - Mod5)."""
        xlib = self._xlib
        masks = {}
        mapping = xlib.XGetModifierMapping(self._dpy)
        if not mapping:
            return
        try:
            per_mod = mapping.contents.max_keypermod
            codes = mapping.contents.modifiermap
            for mod_index in range(8):
                for i in range(per_mod):
                    kc = codes[mod_index * per_mod + i]
                    if kc:
                        masks[kc] = masks.get(kc, 0) | (1 << mod_index)
        finally:
            xlib.XFreeModifiermap(mapping)
        numlock_kc = KEY_NUMLOCK + _X_KEYCODE_OFFSET
        self.numlock_mask = masks.get(numlock_kc, 0) & ~(
            1 << _X_SHIFT_MAP_INDEX | self.lock_mask)
        self.modifier_masks = masks

    def focusWindow(self):
        self._xlib.XGetInputFocus(self._dpy, ct.byref(self._focus),
                                  ct.byref(self._revert))
        return int(self._focus.value or 0)

    def _lookup(self, x_keycode, state, x_type):
        ev = self._event
        ev.type = x_type
        ev.keycode = x_keycode
        ev.state = state
        n = self._xlib.XLookupString(ct.byref(ev), self._buf,
                                     len(self._buf) - 1,
                                     ct.byref(self._keysym), None)
        if n <= 0:
            return ''
        return self._buf.raw[:n].decode('utf-8', 'replace')

    def translate(self, x_keycode, state, is_press):
        """Translate an X key code.

        Parameters
        ----------
        x_keycode : int
            X key code (evdev code + 8).
        state : int
            X modifier state mask in effect for the key event.
        is_press : bool
            True for a key press.

        Returns
        -------
        tuple
            (keysym, key, char) where key is the iohub key name and char is
            the text the key produces given the modifier state ('' if none).
        """
        xlib = self._xlib
        x_type = _X_KEYPRESS if is_press else _X_KEYRELEASE
        keysym = xlib.XKeycodeToKeysym(self._dpy, x_keycode, 0)
        name = xlib.XKeysymToString(keysym) if keysym else None
        if isinstance(name, bytes):
            name = name.decode('utf-8', 'replace')
        name = (name or '').lower()

        char = self._lookup(x_keycode, state, x_type)
        if not char or any(unicodedata.category(c) == 'Cc' for c in char):
            char = ''

        if not name:
            key = ''
        elif name.startswith('kp_'):
            key = 'num_' + name[3:]
        elif name in _MODIFIER_KEY_NAMES:
            key = _MODIFIER_KEY_NAMES[name]
        elif char:
            # use the unmodified text of the key as its name, so e.g.
            # shift + 1 is reported as key '1', char '!'
            key = self._lookup(x_keycode, 0, x_type) or name
        else:
            key = name
        return keysym, key, char

    def close(self):
        if self._dpy:
            self._xlib.XCloseDisplay(self._dpy)
            self._dpy = None


class EvdevKeyboardHook(threading.Thread):
    """Reads keyboard events from all evdev keyboards and passes iohub
    keyboard event lists to the KeyDown / KeyUp callbacks.

    Provides the same small interface as the other iohub keyboard hooks that
    ioServer relies on (KeyDown, KeyUp, start, cancel, _running).
    """
    RESCAN_INTERVAL = 2.0
    CLOCK_OFFSET_INTERVAL = 1.0
    SELECT_TIMEOUT = 0.5
    READ_SIZE = _INPUT_EVENT.size * 64

    def __init__(self, translator=None, get_time=None, clock_id=None,
                 dev_glob=_DEV_GLOB):
        threading.Thread.__init__(self, name='iohub-evdev-keyboard',
                                  daemon=True)
        self._running = False
        self.KeyDown = lambda x: True
        self.KeyUp = lambda x: True

        self._dev_glob = dev_glob
        self._get_time = get_time or Computer.getTime
        self._clock_id = (kernelClockForGetTime() if clock_id is None
                          else clock_id)
        self._clock_offsets = {}
        self._last_offset_update = 0.0
        self._translator = translator
        self._nodes = {}
        self._last_scan = 0.0
        self._wake_r, self._wake_w = os.pipe()

        # pressed key name -> auto repeat count
        self.key_states = dict()
        # X key codes of currently held keys
        self._held_keycodes = set()
        self.lock_states = dict(capslock=False, numlock=False,
                                scrolllock=False)
        self._event_field_names = None

    # --- public interface -------------------------------------------------

    def HookKeyboard(self):
        pass

    def isKeyPressed(self, key):
        return self.key_states.get(key, 0)

    def getPressedKeys(self, repeatCounts=False):
        if repeatCounts:
            return self.key_states
        return list(self.key_states.keys())

    def start(self):
        if self._translator is None:
            self._translator = XKeyTranslator()
        self.refreshClockOffsets()
        self._rescan(force=True)
        self._running = True
        threading.Thread.start(self)

    def cancel(self):
        self._running = False
        try:
            os.write(self._wake_w, b'x')
        except OSError:
            pass
        if self.is_alive() and threading.current_thread() is not self:
            self.join(2.0)
        if not self.is_alive():
            self._cleanup()

    @property
    def deviceNames(self):
        return [n.name for n in self._nodes.values()]

    # --- device and clock management -------------------------------------

    def refreshClockOffsets(self):
        clocks = {self._clock_id} | {n.clock_id for n in self._nodes.values()}
        for cid in clocks:
            self._clock_offsets[cid] = measureClockOffset(self._get_time, cid)
        self._last_offset_update = time.monotonic()

    def _rescan(self, force=False):
        now = time.monotonic()
        if not force and now - self._last_scan < self.RESCAN_INTERVAL:
            return
        self._last_scan = now
        nodes, _denied = findKeyboards(self._dev_glob, self._clock_id,
                                       exclude=set(self._nodes.keys()))
        for node in nodes:
            self._nodes[node.path] = node
            if node.clock_id not in self._clock_offsets:
                self._clock_offsets[node.clock_id] = measureClockOffset(
                    self._get_time, node.clock_id)
            if node.has_leds:
                self._readLeds(node)

    def _readLeds(self, node):
        bits = bytearray(LED_MAX // 8 + 1)
        try:
            fcntl.ioctl(node.fd, EVIOCGLED(len(bits)), bits)
        except OSError:
            return
        self.lock_states['numlock'] = _testBit(bits, LED_NUML)
        self.lock_states['capslock'] = _testBit(bits, LED_CAPSL)
        self.lock_states['scrolllock'] = _testBit(bits, LED_SCROLLL)

    def _removeNode(self, node):
        node.close()
        self._nodes.pop(node.path, None)

    def _cleanup(self):
        for node in list(self._nodes.values()):
            self._removeNode(node)
        for fd in (self._wake_r, self._wake_w):
            try:
                os.close(fd)
            except OSError:
                pass
        self._wake_r = self._wake_w = -1
        if self._translator is not None:
            try:
                self._translator.close()
            except Exception:
                pass
            self._translator = None

    # --- event loop ---------------------------------------------------------

    def run(self):
        try:
            while self._running:
                fds = [n.fd for n in self._nodes.values()]
                try:
                    readable, _, _ = select.select(
                        fds + [self._wake_r], [], [], self.SELECT_TIMEOUT)
                except (OSError, ValueError):
                    readable = []
                if not self._running:
                    break
                if readable:
                    logged_time = self._get_time()
                    by_fd = {n.fd: n for n in self._nodes.values()}
                    for fd in readable:
                        node = by_fd.get(fd)
                        if node is not None:
                            self._readNode(node, logged_time)
                if (time.monotonic() - self._last_offset_update
                        > self.CLOCK_OFFSET_INTERVAL):
                    self.refreshClockOffsets()
                self._rescan()
        finally:
            self._running = False
            if threading.current_thread() is self:
                self._cleanup()

    def _readNode(self, node, logged_time):
        try:
            data = os.read(node.fd, self.READ_SIZE)
        except BlockingIOError:
            return
        except OSError as e:
            if e.errno != errno.ENODEV:
                print2err('evdev keyboard: error reading {} ({}): {}'.format(
                    node.path, node.name, e))
            # ENODEV: device was unplugged
            self._removeNode(node)
            return
        self.processData(node, data, logged_time)

    def processData(self, node, data, logged_time):
        """Parse raw evdev input_event data read from a node."""
        data = node.pending + data
        size = _INPUT_EVENT.size
        whole = len(data) - (len(data) % size)
        node.pending = data[whole:]
        for sec, usec, etype, code, value in _INPUT_EVENT.iter_unpack(
                data[:whole]):
            if etype == EV_KEY:
                if _isButtonCode(code):
                    continue
                try:
                    self._handleKey(node, sec + usec / 1.0e6, code, value,
                                    logged_time)
                except Exception:
                    printExceptionDetailsToStdErr()
            elif etype == EV_LED:
                if code == LED_CAPSL:
                    self.lock_states['capslock'] = bool(value)
                elif code == LED_NUML:
                    self.lock_states['numlock'] = bool(value)
                elif code == LED_SCROLLL:
                    self.lock_states['scrolllock'] = bool(value)

    # --- event construction -------------------------------------------------

    def _xState(self):
        """X modifier state mask for the currently held keys and locks."""
        tr = self._translator
        state = 0
        masks = tr.modifier_masks
        for kc in self._held_keycodes:
            state |= masks.get(kc, 0)
        # lock modifiers come from the lock state, not the held keys
        state &= ~(tr.lock_mask | tr.numlock_mask)
        if self.lock_states['capslock']:
            state |= tr.lock_mask
        if self.lock_states['numlock']:
            state |= tr.numlock_mask
        return state

    def _iohubModifiers(self):
        mods = 0
        for lock in _LOCK_MODIFIERS:
            if self.lock_states.get(lock):
                mods |= getattr(ModifierKeyCodes, lock)
        for key in self.key_states:
            if key in _LOCK_MODIFIERS:
                continue
            mod_id = ModifierKeyCodes.getID(key)
            if mod_id:
                mods |= mod_id
        return mods

    def _handleKey(self, node, kernel_time, code, value, logged_time):
        is_press = value != KEY_RELEASE
        x_keycode = code + _X_KEYCODE_OFFSET

        keysym, key, char = self._translator.translate(
            x_keycode, self._xState(), is_press)

        if value == KEY_PRESS:
            self.key_states[key] = 0
            self._held_keycodes.add(x_keycode)
        elif value == KEY_REPEAT:
            self.key_states[key] = self.key_states.get(key, 0) + 1
            self._held_keycodes.add(x_keycode)
        else:
            self.key_states.pop(key, None)
            self._held_keycodes.discard(x_keycode)
        auto_repeat = self.key_states.get(key, 0) if is_press else 0

        modifiers = self._iohubModifiers()

        if value == KEY_PRESS and code in (KEY_CAPSLOCK, KEY_NUMLOCK,
                                           KEY_SCROLLLOCK) and not node.has_leds:
            # No LED feedback from this keyboard, so track the lock ourselves.
            lock = {KEY_CAPSLOCK: 'capslock', KEY_NUMLOCK: 'numlock',
                    KEY_SCROLLLOCK: 'scrolllock'}[code]
            self.lock_states[lock] = not self.lock_states[lock]

        event_time = kernel_time + self._clock_offsets.get(node.clock_id, 0.0)
        if event_time > logged_time:
            event_time = logged_time

        evt = self._makeEvent(
            type=(EventConstants.KEYBOARD_PRESS if is_press
                  else EventConstants.KEYBOARD_RELEASE),
            device_time=kernel_time,
            logged_time=logged_time,
            time=event_time,
            delay=logged_time - event_time,
            auto_repeated=auto_repeat,
            scan_code=x_keycode,
            key_id=keysym,
            key=key,
            modifiers=modifiers,
            window_id=self._translator.focusWindow(),
            char=char,
        )
        if is_press:
            self.KeyDown([evt])
        else:
            self.KeyUp([evt])

    def _makeEvent(self, **values):
        if self._event_field_names is None:
            from .keyboard import KeyboardInputEvent
            self._event_field_names = KeyboardInputEvent.CLASS_ATTRIBUTE_NAMES
        evt = []
        for name in self._event_field_names:
            if name in values:
                evt.append(values[name])
            elif name in ('key', 'char'):
                evt.append('')
            elif name in ('confidence_interval', 'duration'):
                evt.append(0.0)
            else:
                evt.append(0)
        return evt
