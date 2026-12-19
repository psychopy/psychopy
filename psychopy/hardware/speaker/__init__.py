# -*- coding: utf-8 -*-

"""Classes and functions managing physical speaker devices for audio playback.
"""

# Part of the PsychoPy library
# Copyright (C) 2002-2018 Jonathan Peirce (C) 2019-2025 Open Science Tools Ltd.
# Distributed under the terms of the GNU General Public License (GPL).

__all__ = [
    "SpeakerDevice",
]

import importlib.metadata
from psychopy.preferences import prefs
from psychopy import logging


class SpeakerDevice:

    # selected backend
    backend = None
    # known backends
    backends = {
        'ptb': importlib.metadata.EntryPoint(
            name="ptb", 
            value="psychopy.hardware.speaker.speaker_psychtoolbox:PsychtoolboxSpeakerDevice", 
            group="psychopy.hardware.speaker.backends"
        ),
        'sounddevice': importlib.metadata.EntryPoint(
            name="sounddevice", 
            value="psychopy.hardware.speaker.speaker_sounddevice:SoundDeviceSpeakerDevice", 
            group="psychopy.hardware.speaker.backends"
        )
    }
    # alias backend names
    backends['psychtoolbox'] = backends['ptb']
    backends['sd'] = backends['sounddevice']

    def __new__(cls, *args, **kwargs):
        backend = cls.resolveBackend()

        return backend(*args, **kwargs)

    @classmethod
    def _findBackendName(cls, name):
        """
        Get the name a backend is stored under in `backends`, ignoring case, so that the
        `audioLib` pref and `backend` can give e.g. "PTB" for the "ptb" backend.

        Parameters
        ----------
        name : str
            Name of the backend to find.

        Returns
        -------
        str or None
            Key of the backend in `backends`, or None if there's no such backend.
        """
        if not isinstance(name, str):
            return None
        # use an exact match if there is one
        if name in cls.backends:
            return name
        # otherwise look for one which only differs in case
        for key in cls.backends:
            if key.lower() == name.lower():
                return key

        return None

    @classmethod
    def resolveBackend(cls):
        backend = cls.backend
        # if backend is None, get from prefs
        if backend is None:
            backend = prefs.hardware['audioLib']
        # handle list
        if isinstance(backend, (list, tuple)):
            # get the first valid backend
            valid = [
                cls._findBackendName(val) for val in backend
                if cls._findBackendName(val) is not None
            ]
            # otherwise get the first backend
            backend = valid[0] if valid else backend[0]
        # if not present, error
        name = cls._findBackendName(backend)
        if name is None:
            raise ModuleNotFoundError(
                f"Invalid value '{backend}' for {cls.__name__}.backend, known backends are: {list(cls.backends)}"
            )
        # use the name it's stored under, as the given one may differ in case
        backend = name

        # import backend
        try:
            loaded = cls.backends[backend].load()
            # some backends import without their audio library, and only fail when used
            if hasattr(loaded, "isAvailable") and not loaded.isAvailable():
                raise ImportError(f"The {backend} speaker backend is not available.")
            return loaded
        except ImportError:
            # if backend fails to import, remove it from .backends
            del cls.backends[backend]
            # if there's no backends left, error
            if not len(cls.backends):
                raise ImportError(
                    "All audio backends failed to load."
                )
            # try next option: the failed backend is no longer in .backends, so if following the
            # `audioLib` pref (or a list) resolving again gets the next one in that order
            requested = cls.backend
            if requested is None:
                requested = prefs.hardware['audioLib']
            if not (
                isinstance(requested, (list, tuple))
                and any(cls._findBackendName(val) is not None for val in requested)
            ):
                # nothing requested is left, so use any backend which is
                cls.backend = list(cls.backends)[0]
            # log
            logging.warning(
                f"Failed to load {backend} speaker backend, trying the next one..."
            )

            return cls.resolveBackend()

    @staticmethod
    def getAvailableDevices():
        return SpeakerDevice.resolveBackend().getAvailableDevices()

    @classmethod
    def __getattr__(cls, key):
        return getattr(cls.resolveBackend(), key)

# get sound backends from plugins
for ep in importlib.metadata.entry_points(group="psychopy.hardware.speaker.backends"):
    SpeakerDevice.backends[ep.name] = ep
