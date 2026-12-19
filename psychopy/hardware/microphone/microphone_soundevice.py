# -*- coding: utf-8 -*-

"""SoundDevice interface for microphones.
"""

# Part of the PsychoPy library
# Copyright (C) 2002-2018 Jonathan Peirce (C) 2019-2025 Open Science Tools Ltd.
# Distributed under the terms of the GNU General Public License (GPL).

__all__ = [
    "SoundDeviceMicrophoneDevice",
]

import math
import sys
import time
from ._base import BaseMicrophoneDevice, MicrophoneResponse
import numpy as np
from psychopy import logging as logging
from psychopy.hardware.exceptions import DeviceNotConnectedError
from psychopy.localization import _translate
from psychopy.hardware import BaseResponseDevice
from psychopy.sound.audiodevice import AudioDeviceInfo, getSoundDeviceHostAPI, \
    rankDevicesByHostAPI
from psychopy.sound.exceptions import AudioInvalidCaptureDeviceError, AudioInvalidDeviceError, \
    AudioStreamError
from psychopy.tools import systemtools as st

    
class SoundDeviceMicrophoneDevice(BaseMicrophoneDevice, aliases=["mic", "microphone"]):
    """Microphone device class for the SoundDevice audio library.

    This class is used internally by `MicrophoneDevice` when the SoundDevice
    audio library is selected. Users usually do not create instances of this
    class themselves.

    Parameters
    ----------
    streamLatency : float, str or None
        Input latency to ask PortAudio for, in seconds, or one of its names
        for it ('low' or 'high'). This sets how much audio the stream can hold
        while waiting to hand it over, so how long it can be held up without
        dropping samples. With WASAPI, 'low' (a 22 ms buffer, measured) dropped
        8-20 ms of audio every few minutes, without reporting it, while 0.05 s
        (60 ms) dropped none, and samples arrived no later with it: WASAPI
        hands them over as they come in, however much room there is. With
        Core Audio, 'low' (7 ms, in blocks of 4 ms) dropped the audio
        captured while the callback was held up, whenever it was by more than
        that: 7-20 ms of it about 10 times a minute while a camera recorded,
        and once in 50 s with nothing else running, again without reporting
        it. Asked for 0.05 s, it hands samples over in blocks of 47 ms
        instead, the last of each block about as soon after capture as before
        (3.5 ms, against 2.9), and dropped none with callbacks held up by as
        much, or by up to 43 ms on purpose. So
        `None`, the default, asks for 0.05 s with WASAPI and Core Audio, and
        'low' with every other host API, where a number of seconds means
        something else (measured on Windows, same microphone): with MME and
        DirectSound, 0.05 s gets a *smaller* buffer than 'low' (7 vs 13 ms,
        12.5 vs 30 ms), and with WDM-KS it sets how often the callback is
        called, so samples arrive up to 50 ms after capture rather than 10 ms.
        ALSA, JACK and PulseAudio haven't been measured.

    """
    # Block times are worked out by counting samples, at the rate and from the
    # start that a fit to the stream's timestamps against the count gives (see
    # `_getBlockStartTime`). The fit weights blocks less the longer ago they
    # were, by exp(-age / this) (s): longer averages out more of the
    # timestamps' jitter, shorter follows the drift between the sound card's
    # clock and the host's more closely as it changes. (A drift creeping by
    # 10 ppm over 5 min put times up to 0.07 ms out at 30 s, 0.11 ms at 60 s.)
    _blockTimeFitSecs = 30.0
    # Drift estimates larger than this (as a fraction) are taken to be wrong:
    # sound cards' clocks are good to within 100 ppm or so.
    _maxClockDrift = 1e-3
    # Blocks timestamped this far (s) from where counting puts them are left
    # out of the fit: their callbacks were held up, or samples have gone
    # missing ...
    _blockTimeMaxError = 0.005
    # ... which is when this many in a row are off by the same amount (to
    # within `_blockTimeMaxError`), so the count is moved on by that much.
    # Held up callbacks catch up instead, each arriving closer to where the
    # count puts it.
    _blockTimeMaxErrorBlocks = 3

    # The stream's timestamps are taken to be on `_getTime()`'s clock once a
    # callback's time is within this much (s) of it, and are converted to it
    # otherwise (see `_getStreamClockOffset`). A clock of the stream's own
    # starts at 0 when the stream does, so is as far off as the host has been
    # up; a held up callback is late by a few ms.
    _sameClockTolerance = 1.0
    # A stream with a clock of its own has its timestamps converted by the
    # offset between that clock and `_getTime()`'s, averaged over this long
    # (s): it drifts (by -70 to +91 ppm, measured), and it jitters (1.4-1.9 ms
    # SD) ...
    _streamClockFitSecs = 2.0
    # ... and callbacks putting it this much (s) further off were held up, so
    # are left out.
    _streamClockMaxError = 0.02
    # Host APIs which `None` for `streamLatency` asks for 0.05 s with, rather
    # than 'low' (see `streamLatency` in the class docstring)
    _hostAPIsNeedingRoom = ('WASAPI', 'Core Audio')

    # whether the stream's timestamps are on `_getTime()`'s clock, and if not,
    # how far behind it they are (s); found from its callbacks, see `open()`
    _streamClockSame = False
    _streamClockOffset = None
    _streamClockCount = 0

    def __init__(
            self,
            index=None,
            sampleRateHz=None,
            channels=None,
            streamBufferSecs=2.0,
            maxRecordingSize=-1,
            policyWhenFull='warn',
            exclusive=False,
            audioRunMode=1,
            streamLatency=None,
            # legacy
            audioLatencyMode=None
        ):
        super().__init__()
        
        try:
            import sounddevice  # load and check
        except ImportError:
             raise ModuleNotFoundError(
                "Microphone audio capture requires package `sounddevice` to "
                "be installed.")

        from psychopy.hardware import DeviceManager

        # numericise index if needed
        if isinstance(index, str):
            try:
                index = int(index)
            except ValueError:
                pass

        # get information about the selected device
        if isinstance(index, AudioDeviceInfo):
            # if already an AudioDeviceInfo object, great!
            self._device = index
        elif index in (-1, None):
            # get all devices
            _devices = SoundDeviceMicrophoneDevice.getDevices()
            # if there are none, error
            if not len(_devices):
                raise DeviceNotConnectedError(
                    _translate(
                        "Could not choose default recording device as no recording "
                        "devices are connected."
                    ), 
                    deviceClass=SoundDeviceMicrophoneDevice
                )

            # use the system's default input device (or the first one listed,
            # if it can't be found)
            defaultDevice = self.chooseDefaultDevice(_devices)
            # Try and get the best match which are compatible with the user's
            # specified settings.
            if sampleRateHz is not None or channels is not None:
                self._device = self.findBestDevice(
                    index=defaultDevice.deviceIndex,
                    sampleRateHz=sampleRateHz,
                    channels=channels
                )
            else:
                self._device = defaultDevice
            
            # Check if the default device settings are differnt than the ones 
            # specified by the user, if so, warn them that the default device
            # settings are overwriting their settings.
            if channels is None:
                channels = self._device.inputChannels
            elif channels != self._device.inputChannels:
                logging.warning(
                    "Number of channels specified ({}) does not match the "
                    "default device's number of input channels ({}).".format(
                        channels, self._device.inputChannels))
                channels = self._device.inputChannels

            if sampleRateHz is None:
                sampleRateHz = self._device.defaultSampleRate
            elif sampleRateHz != self._device.defaultSampleRate:
                logging.warning(
                    "Sample rate specified ({}) does not match the default "
                    "device's sample rate ({}).".format(
                        sampleRateHz, self._device.defaultSampleRate))
                sampleRateHz = self._device.defaultSampleRate

        elif isinstance(index, str):
            # if given a str that's a name from DeviceManager, get info from device
            device = DeviceManager.getDevice(index)
            # try to duplicate and fail if not found
            if isinstance(device, SoundDeviceMicrophoneDevice):
                self._device = device._device
            else:
                # if not found, find best match
                self._device = self.findBestDevice(
                    index=index,
                    sampleRateHz=sampleRateHz,
                    channels=channels
                )
        else:
            # get best match
            self._device = self.findBestDevice(
                index=index,
                sampleRateHz=sampleRateHz,
                channels=channels
            )

        devInfoText = ('Using audio device #{} ({}) for audio capture. '
            'Full spec: {}').format(
                self._device.deviceIndex, 
                self._device.deviceName, 
                self._device)
        
        logging.info(devInfoText)
        self._warnAboutTiming()

        # error if specified device is not suitable for capture
        if not self._device.isCapture:
            raise AudioInvalidCaptureDeviceError(
                'Specified audio device not suitable for audio recording. '
                'Has no input channels.')

        # get these values from the configured device
        self._channels = self._device.inputChannels
        logging.debug('Set recording channels to {} ({})'.format(
            self._channels, 'stereo' if self._channels > 1 else 'mono'))

        self._sampleRateHz = self._device.defaultSampleRate
        logging.debug('Set stream sample rate to {} Hz'.format(
            self._sampleRateHz))

        # Latency to ask PortAudio for (see `streamLatency` in the class
        # docstring). This is not the same thing as Psychtoolbox's
        # `audioLatencyMode`, which is an enum: `sounddevice` wants either one
        # of its own names or a number of seconds, and passing the mode number
        # through means asking for one or two *seconds* of input latency.
        self._audioLatencyMode = 2 if exclusive else 1
        # a number only means "this much room" with some host APIs, so only
        # ask for one with those (see the class docstring for what it does
        # elsewhere)
        if streamLatency is None:
            hostAPIName = str(self._device.hostAPIName)
            needsRoom = any(
                name in hostAPIName for name in self._hostAPIsNeedingRoom)
            streamLatency = 0.05 if needsRoom else 'low'
        self._streamLatency = streamLatency
        logging.debug(
            'Set audio latency mode to {}, requesting {!r} stream '
            'latency'.format(self._audioLatencyMode, self._streamLatency))
        # how long after being captured samples arrive, see `_getInputLatency`
        self._inputLatency = 0.0
        # for counting samples to timestamp blocks, see `_getBlockStartTime`
        self._resetBlockClock()

        # Kept for signature compatibility with the other backends. This device
        # hands samples straight to its clients from the stream callback rather
        # than holding an internal buffer, so there is nothing to size here.
        assert isinstance(streamBufferSecs, (float, int))
        self._streamBufferSecs = float(streamBufferSecs)

        self._audioRunMode = int(audioRunMode)

        # listeners must exist before the stream opens, since the callback can
        # start dispatching to them as soon as it does
        self.listeners = []

        # open stream
        self._stream = None
        self._opening = self._closing = False
        # whether the stream has given any sound yet, see `open()`
        self._heardSound = False

        self.open()

    def _warnAboutTiming(self):
        """Warn if the device's host API is known to time blocks badly.

        PortAudio's PulseAudio host API delivers blocks in bursts and
        timestamps them on a clock of its own, which drifts and jitters (see
        `_getStreamClockOffset`). Converted to the host's clock, they're still
        5-6 ms SD from where counting samples puts them, so the count is moved
        on for samples gone missing which weren't (146 times a second,
        measured), and recordings start and stop a few ms from when they were
        asked to. The same microphone through ALSA was timed to within 0.04 ms.
        """
        if self._device.hostAPIName != 'PulseAudio':
            return

        logging.warning(
            "Microphone device #{} ({}) uses PortAudio's PulseAudio host API, which "
            "timestamps audio poorly: recordings are likely to start and stop several "
            "milliseconds from when asked to. For accurate timing, use an ALSA device "
            "instead (e.g. 'pipewire' or 'default', which still go through the sound "
            "server).".format(self._device.deviceIndex, self._device.deviceName))

    def __hash__(self):
        # hash based on device index and name (which should be unique identifiers 
        # for the physical device)
        return hash((self._device.deviceIndex, self._device.deviceName))
    
    @property
    def sampleRateHz(self):
        """The sample rate of the audio stream in Hz. This is determined by the
        device and cannot be changed by the user.

        Returns
        -------
        float
            Sample rate of the audio stream in Hz.

        """
        return self._sampleRateHz

    @property
    def channels(self):
        """The number of audio channels in the input stream. This is determined by
        the device and cannot be changed by the user.

        Returns
        -------
        int
            Number of audio channels in the input stream.

        """
        return self._channels

    def _resetBlockClock(self):
        """Start counting samples again from the next block, see
        `_getBlockStartTime`."""
        # blocks held back by the last count go to the clients as it had them
        heldBlocks = getattr(self, '_heldBlocks', None)
        if heldBlocks:
            for samples, _, tBlock in heldBlocks:
                self._deliverBlock(samples, tBlock)
        # blocks held back from the clients until it's known whether samples
        # went missing before them, see `_passOnBlock`
        self._heldBlocks = []
        self._countStep = 0.0  # how far the count was last moved on (s)
        self._tFirstCountedSample = None  # capture time of the first sample counted
        self._nCountedSamples = 0  # samples counted since then
        self._blockErrorsOff = []  # how far off the last blocks in a row were
        # Fit of how late the blocks' timestamps are (against counting from
        # the first at the nominal rate) to their positions in the count (s),
        # weighting blocks less the longer ago they were: the weights' total,
        # weighted means, and weighted sums of products of deviations from them
        self._blockFitWeight = 0.0
        self._blockFitMeanX = self._blockFitMeanY = 0.0
        self._blockFitSxx = self._blockFitSxy = self._blockFitSyy = 0.0
        self._blockClockDrift = 0.0  # drift taken out, from the fit's slope

    def _moveBlockClock(self, step, frames):
        """Move the sample count on by `step` (s), for samples which went
        missing, see `_getBlockStartTime`.

        Parameters
        ----------
        step : float
            How far the last blocks were from where the count put them (s).
        frames : int
            Number of samples in the last block.
        """
        # Whole blocks go missing with WASAPI (when the buffer holds a whole
        # number of them), so a step within the timestamps' own jitter of a
        # whole number of blocks is taken to be that, leaving the jitter out.
        # The jitter is how far the timestamps are from the fit, or how far
        # those of the blocks which showed the step are from each other, if
        # further. Core Audio drops however much was captured while the
        # callback was held up instead, and timestamps blocks well enough to
        # measure that to within 0.01 ms, where rounding it to whole blocks
        # would put the count up to half a block out.
        errors = self._blockErrorsOff[-self._blockTimeMaxErrorBlocks:]
        jitter = max(
            3.0 * self._getBlockTimeJitter(), max(errors) - min(errors))
        blockDuration = frames / self._sampleRateHz
        nBlocks = round(step / blockDuration)
        offWhole = abs(step - nBlocks * blockDuration)
        if nBlocks and offWhole <= min(jitter, self._blockTimeMaxError / 2):
            step = nBlocks * blockDuration
        logging.debug(
            "Microphone blocks timestamped {:.1f} ms from where counting samples puts them, "
            "moving the count on by {:.2f} ms".format(
                self._blockErrorsOff[-1] * 1000, step * 1000))
        self._tFirstCountedSample += step
        self._countStep = step  # for `_passOnBlock`
        self._blockErrorsOff = []

    def _getBlockTimeJitter(self):
        """Get how far the blocks' timestamps are from the fit the count is
        kept to (s, as a standard deviation), see `_fitBlockTime`. This is 0
        until enough blocks have been fitted to tell."""
        if self._blockFitWeight <= 2.0 or self._blockFitSxx <= 0:
            return 0.0

        residual = self._blockFitSyy - \
            self._blockFitSxy ** 2 / self._blockFitSxx

        return math.sqrt(max(residual, 0.0) / (self._blockFitWeight - 2.0))

    def _getCountedBlockTime(self, positionSecs):
        """Get the time counting puts a sample at, from its position in the
        count (s at the nominal sample rate), see `_getBlockStartTime`."""
        lateness = self._blockFitMeanY + \
            self._blockClockDrift * (positionSecs - self._blockFitMeanX)

        return self._tFirstCountedSample + positionSecs + lateness

    def _fitBlockTime(self, positionSecs, estimate, frames):
        """Take a block's timestamp into the fit the count is kept to, see
        `_getBlockStartTime`.

        Parameters
        ----------
        positionSecs : float
            Position of the block's first sample in the count (s at the
            nominal sample rate).
        estimate : float
            Time the stream's timestamps put the block's first sample at.
        frames : int
            Number of samples in the block.
        """
        x = positionSecs
        y = estimate - self._tFirstCountedSample - positionSecs
        # older blocks weigh less, by as much as this block's length ages them
        decay = np.exp(-frames / self._sampleRateHz / self._blockTimeFitSecs)
        self._blockFitWeight = self._blockFitWeight * decay + 1.0
        self._blockFitSxx *= decay
        self._blockFitSxy *= decay
        self._blockFitSyy *= decay
        dx = x - self._blockFitMeanX
        dy = y - self._blockFitMeanY
        self._blockFitMeanX += dx / self._blockFitWeight
        self._blockFitMeanY += dy / self._blockFitWeight
        self._blockFitSxx += dx * (x - self._blockFitMeanX)
        self._blockFitSxy += dx * (y - self._blockFitMeanY)
        self._blockFitSyy += dy * (y - self._blockFitMeanY)

        # The slope is the drift. Until there are enough blocks to tell it
        # from the timestamps' jitter, it's mostly that, so none of it is
        # taken out until it's three times its standard error, and all of it
        # once it's well clear of that (as Psychtoolbox's drift is).
        drift = 0.0
        if self._blockFitWeight > 2.0 and self._blockFitSxx > 0:
            drift = self._blockFitSxy / self._blockFitSxx
            if abs(drift) > self._maxClockDrift:
                drift = 0.0  # not believable
            elif drift:
                residual = max(self._blockFitSyy - drift * self._blockFitSxy, 0.0)
                driftVar = residual / (self._blockFitWeight - 2.0) / self._blockFitSxx
                drift *= max(0.0, 1.0 - 9.0 * driftVar / drift ** 2)
        self._blockClockDrift = drift

    def _resetStreamClock(self):
        """Find out the stream's clock again from its next callback, see
        `_getStreamClockOffset`."""
        self._streamClockSame = False
        self._streamClockOffset = None
        self._streamClockCount = 0

    def _getStreamClockOffset(self, streamTime, hostTime, frames):
        """Get how far the stream's clock is behind `_getTime()`'s, from a
        callback's time on each.

        PortAudio's timestamps are on the host's monotonic clock, as
        `_getTime()` is, with most host APIs (ALSA, measured). PortAudio's
        PulseAudio host API has a clock of its own instead, which starts at 0
        when the stream does, drifts from the host's (by -70 to +91 ppm) and
        jitters (1.4-1.9 ms SD), as measured against the host's clock read
        alongside it. Asking the stream for its time when it's opened won't
        do to find out which a stream has: with ALSA hw devices, asking before
        its first callback had it fail from then on. So it's found from the
        callbacks instead, which give the stream's time: if one comes within
        `_sameClockTolerance` of `_getTime()`, the clocks are the same, and
        the timestamps are left as they are from then on. Otherwise, how far
        behind the stream's clock is gets averaged over the callbacks, over
        `_streamClockFitSecs`, leaving out those held up (as their offset is
        more than `_streamClockMaxError` over the average). One less than the
        average by as much means it was taken from held up callbacks, so it's
        started again from there.

        Parameters
        ----------
        streamTime : float
            Time the callback was called, on the stream's clock.
        hostTime : float
            Time from `_getTime()`, read in the callback.
        frames : int
            Number of samples in the block.

        Returns
        -------
        float
            How far the stream's clock is behind `_getTime()`'s (s), to add to
            its timestamps.
        """
        if self._streamClockSame:
            return 0.0

        offset = hostTime - streamTime
        if abs(offset) < self._sameClockTolerance:
            if self._streamClockOffset is not None:
                logging.debug(
                    "Microphone stream timestamps are on the host's clock after all")
            self._streamClockSame = True
            self._streamClockOffset = None
            return 0.0

        if self._streamClockOffset is None or \
                offset < self._streamClockOffset - self._streamClockMaxError:
            if self._streamClockOffset is None:
                logging.info(
                    "Microphone stream timestamps are on a clock of their own, {:.3f} s "
                    "off from the host's, so are converted to it".format(offset))
            self._streamClockOffset = offset
            self._streamClockCount = 1
        elif offset <= self._streamClockOffset + self._streamClockMaxError:
            # an average of all the callbacks so far, until there's been
            # `_streamClockFitSecs` of them
            self._streamClockCount += 1
            weight = max(
                1.0 - math.exp(-frames / self._sampleRateHz / self._streamClockFitSecs),
                1.0 / self._streamClockCount)
            self._streamClockOffset += weight * (offset - self._streamClockOffset)

        return self._streamClockOffset

    def _estimateBlockStartTime(self, timedat, frames):
        """Estimate the time the first sample of a block was captured from the
        stream's timestamps for it, in the same timebase as `_getTime()`.

        The timestamps are on the stream's clock, which may not be
        `_getTime()`'s, so are converted to it (see `_getStreamClockOffset`).
        PortAudio gives this as `inputBufferAdcTime`, but some host APIs don't
        report it properly: WASAPI gives a time after the callback was even
        called (measured at `currentTime` + one block, which put samples about
        50 ms later than Psychtoolbox's timestamps for the same samples), and
        others give 0. A block can only reach the callback after its last
        sample was captured, so when the reported time says otherwise it's
        estimated instead, from when the callback was called, the stream's
        input latency (see `_getInputLatency`) and the length of the block
        (about 8 ms later than Psychtoolbox's timestamps, on the same measure).

        Parameters
        ----------
        timedat : CData
            Timing information about the callback, as the stream gives it.
        frames : int
            Number of samples in the block.

        Returns
        -------
        float
            Time the first sample in the block was captured.
        """
        blockDuration = frames / self._sampleRateHz
        hostNow = self._getTime()
        if timedat.currentTime:
            offset = self._getStreamClockOffset(timedat.currentTime, hostNow, frames)
            now = timedat.currentTime + offset
            adcTime = timedat.inputBufferAdcTime + offset if timedat.inputBufferAdcTime else 0.0
        else:
            # A host API which doesn't give the time of the callback says
            # nothing of which clock the capture time is on, so that's no use
            # either.
            now = hostNow
            adcTime = 0.0
        # trust the reported time if the block could have been captured by then
        if 0 < adcTime <= now - blockDuration:
            return adcTime

        return now - self._inputLatency - blockDuration

    def _getBlockStartTime(self, timedat, frames, status=None):
        """Get the time the first sample of a block from the stream was
        captured, in the same timebase as `_getTime()`.

        Each block's own timestamps (see `_estimateBlockStartTime`) are only
        good to about a millisecond: they're taken from when the callback was
        called, which varies from block to block (0.6 ms SD, measured with
        WASAPI). The samples themselves come at a steady rate, so blocks are
        timed by counting samples instead, from when the first one was
        captured, and at a rate which keeps the count to the host's clock as
        the sound card's drifts from it (by 33-39 ppm, or 2-2.3 ms a minute,
        as measured). Both come from a fit to the timestamps against the count
        (`_fitBlockTime`), weighting blocks less the longer ago they were (see
        `_blockTimeFitSecs`), and the rate only once it's clear of its error.

        A recording's length is how far apart the times of its first and last
        samples are, so this keeps them steady: averaging the timestamps over
        a second instead (and counting at the nominal rate) moved block times
        by 30 us SD over half a second, which put 47% of 0.5 s recordings more
        than a sample out, live. Replaying that stream's timestamps, it's 0.9%
        once the first 20 s have been fitted (0.3% from 30 s on, for simulated
        streams, and 14% of 5 s recordings, against 70%), and block times are
        within 0.009 ms SD of the sample clock, against 0.033 ms.

        When samples go missing, with or without an input overflow to say so,
        blocks keep arriving steadily off from where the count puts them, and
        the count is moved on by that much. With WASAPI, whole blocks go
        missing when the stream's buffer holds a whole number of them, as its
        default one does (see `streamLatency` in the class docstring), so the
        step is rounded to whole blocks, which keeps the count exact. Callbacks
        which were held up are left out, as are the blocks that come all at
        once after them. Measured against a stream which didn't lose any
        samples, by holding up the callback on purpose: the count was 0.1 ms
        or less out from the block after the step was found, where starting
        it again put blocks up to 5 ms late for the next second. The 2-3
        blocks before that are still timed by the old count here, but are
        held back from the clients until it's known which, and go to them as
        the new count times them, after silence in place of the samples which
        went missing (see `_passOnBlock`). With a buffer of
        some blocks and a part (as 'low' gives, 22 ms), the part is left over
        after the loss, which puts blocks later than they were captured by up
        to a block (2 ms, measured), and that can't be told from the callbacks.

        Parameters
        ----------
        timedat : CData
            Timing information about the callback, as the stream gives it.
        frames : int
            Number of samples in the block.
        status : CallbackFlags or None
            Status of the callback, as the stream gives it. Not used: an input
            overflow is found from the blocks after it, as is any other loss.

        Returns
        -------
        float
            Time the first sample in the block was captured.
        """
        self._countStep = 0.0  # not moved on yet, see `_passOnBlock`
        estimate = self._estimateBlockStartTime(timedat, frames)

        # An input overflow is handled as any other samples going missing: the
        # blocks after it come all at once, so this one's timestamp is no
        # better a guess of when it was captured than the count's.

        positionSecs = self._nCountedSamples / self._sampleRateHz
        if self._tFirstCountedSample is None:
            # start counting from this block
            self._tFirstCountedSample = estimate
            self._fitBlockTime(positionSecs, estimate, frames)
        else:
            counted = self._getCountedBlockTime(positionSecs)
            if abs(estimate - counted) <= self._blockTimeMaxError:
                self._blockErrorsOff = []
                self._fitBlockTime(positionSecs, estimate, frames)
            else:
                # A callback which was held up is left out. Several in a row
                # off by the same amount means samples have gone missing.
                self._blockErrorsOff.append(estimate - counted)
                errors = self._blockErrorsOff[-self._blockTimeMaxErrorBlocks:]
                if (len(errors) == self._blockTimeMaxErrorBlocks and
                        max(errors) - min(errors) <= self._blockTimeMaxError):
                    self._moveBlockClock(float(np.median(errors)), frames)

        blockStartTime = self._getCountedBlockTime(positionSecs)
        self._nCountedSamples += frames

        return blockStartTime

    def _callback(self, indata, frames, timedat, status):
        """Callback function for the sounddevice stream. This is called whenever
        new audio data is available from the stream.

        Parameters
        ----------
        indata : ndarray
            The recorded audio data.
        frames : int
            The number of frames in `indata`.
        timedat : CData
            Timing information about the callback.
        status : CallbackFlags
            Status of the callback.

        """
        if self._closing or self._opening:
            # if we're in the middle of opening or closing, ignore any callbacks 
            # as they may be unstable
            return
        
        if status:
            logging.warning(f"SoundDevice stream callback returned with status: {status}")
        
        if len(indata):
            # Keep the latest audio for `getCurrentVolume()`, which is used for
            # volume meters and sound sensors. This is done for every block,
            # whether or not anything is recording.
            self._rtBuffer = indata.copy()
            self._keepRecentSamples(self._rtBuffer)

        if not len(indata):
            return

        # for `open()`, which waits for the device to warm up
        if not self._heardSound and np.any(indata):
            self._heardSound = True

        # compute the absolute time the block started
        positionSecs = self._nCountedSamples / self._sampleRateHz
        absBlockStartTime = self._getBlockStartTime(timedat, frames, status)

        self._passOnBlock(indata, positionSecs, absBlockStartTime)

    def _passOnBlock(self, samples, positionSecs, absBlockStartTime):
        """Pass a block on to the clients, once it's known when it was
        captured.

        When samples go missing, it takes `_blockTimeMaxErrorBlocks` blocks in
        a row to tell, see `_getBlockStartTime`, and until then those blocks
        are timed by the count as it was, as if their callbacks had been held
        up instead. So blocks the count can't account for are held back from
        the clients until it's known which. If samples went missing, they go
        to the clients timed by the count as it has been moved on, after
        silence in place of the samples which went missing, so that a
        recording keeps its length and the rest of it stays in time.
        Otherwise they go as they were timed.

        Parameters
        ----------
        samples : ndarray
            Samples in the block, as the stream gave them.
        positionSecs : float
            Position of the block's first sample in the count (s at the
            nominal sample rate), as of when it arrived.
        absBlockStartTime : float
            Time the count puts the block's first sample at, see
            `_getBlockStartTime`.

        """
        step, self._countStep = self._countStep, 0.0
        if step:
            # Samples went missing before the blocks which showed it, the ones
            # held back and this one, which the count now puts later by
            # `step`. Positive, that's samples gone, so silence takes their
            # place. Negative, the count had been moved on too far before, so
            # there is nothing to fill.
            heldBlocks, self._heldBlocks = self._heldBlocks, []
            reTimed = [
                (heldSamples, self._getCountedBlockTime(heldPosition))
                for heldSamples, heldPosition, _ in heldBlocks]
            reTimed.append((samples, absBlockStartTime))
            nMissing = round(step * self._sampleRateHz)
            if nMissing > 0:
                silence = np.zeros(
                    (nMissing,) + samples.shape[1:], dtype=samples.dtype)
                self._deliverBlock(
                    silence, reTimed[0][1] - nMissing / self._sampleRateHz)
            for blockSamples, tBlock in reTimed:
                self._deliverBlock(blockSamples, tBlock)
            return

        if self._blockErrorsOff:
            # This block isn't where the count puts it, so may be the first of
            # those showing samples went missing. Only the last few can be,
            # so blocks before those go on as they were timed. The stream
            # reuses its buffer, so the samples are kept as a copy.
            self._heldBlocks.append(
                (samples.copy(), positionSecs, absBlockStartTime))
            nHeld = self._blockTimeMaxErrorBlocks - 1
            while len(self._heldBlocks) > nHeld:
                heldSamples, _, tBlock = self._heldBlocks.pop(0)
                self._deliverBlock(heldSamples, tBlock)
            return

        # where the count puts it, so any held back were held up callbacks,
        # and are where the count put them too
        heldBlocks, self._heldBlocks = self._heldBlocks, []
        for heldSamples, _, tBlock in heldBlocks:
            self._deliverBlock(heldSamples, tBlock)
        self._deliverBlock(samples, absBlockStartTime)

    def _deliverBlock(self, samples, absBlockStartTime):
        """Write the samples of a block from the stream to the recording
        buffers of the clients whose recordings they fall within.

        Parameters
        ----------
        samples : ndarray
            Samples in the block.
        absBlockStartTime : float
            Time the first sample in the block was captured.

        """
        frames = len(samples)
        absBlockEndTime = absBlockStartTime + (frames / self._sampleRateHz)

        if self._clients:
            # iterate over attached microphone objects and write data to their 
            # recording buffers if we're past the requested start time
            for mic in self._clients:
                reqStartTime = mic._tRecordingStartRequested
                reqStopTime = mic._tRecordingStopRequested
                if reqStartTime < absBlockEndTime and (
                        reqStopTime is None or absBlockStartTime < reqStopTime):
                    
                    # drop samples from before the requested start or after the requested stop
                    recordingSlice = self._getRecordingSlice(
                        mic, absBlockStartTime, frames)
                    block = samples[recordingSlice]
                    self._noteFirstSample(
                        mic, absBlockStartTime, recordingSlice)
                    mic._isRecording = True
                    if len(block):
                        mic._recordingBuffer.append(block.copy())
                        mic._nRecordedFrames += len(block)

                    if reqStopTime is not None and absBlockEndTime >= reqStopTime:
                        mic._isRecording = False

        # only once the clients have their samples, see `waitForSamples()`
        self._absLastBlockEndTime = absBlockEndTime

    def _isCapturing(self):
        """Whether the stream is running and delivering samples (`bool`).
        """
        return self._stream is not None and bool(self._stream.active)

    @property
    def index(self):
        """Index of the device this microphone is using (`int` or `str`).
        """
        return self._device.deviceIndex

    def open(self):
        """Open the stream for this microphone device.
        """
        if self._stream is not None and self._stream.active:
            logging.warning(
                "Attempted to open microphone stream which is already open."
            )
            return
        
        try:
            import sounddevice as sd
        except (ModuleNotFoundError, ImportError):
            msg = (
                "Failed to open microphone stream because the 'sounddevice' library is "
                "not installed."
            )
            logging.error(msg)
            raise DeviceNotConnectedError(
                _translate(msg),
                deviceClass=SoundDeviceMicrophoneDevice) from None

        # before the stream is open, which may have the device to itself
        self._inputLatency = self._getInputLatency(sd)

        # open a stream for this device
        try:
            self._stream = sd.InputStream(
                samplerate=self._sampleRateHz,
                channels=self._channels,
                device=self._device.deviceIndex,
                latency=self._streamLatency,
                callback=self._callback,
                blocksize=0,  # use default blocksize
                dtype='float32',  # use 32-bit float for recording
            )
        except Exception as e:
            logging.error(f"Error occurred while opening microphone stream: {e}")
            raise AudioStreamError(
                "An error occurred while opening the microphone stream. See logs for details."
            ) from e
        if self._inputLatency is None:
            self._inputLatency = float(self._stream.latency)
        # a new stream's samples are counted from its first block, and its
        # clock found out from its first callbacks
        self._resetBlockClock()
        self._resetStreamClock()
        # nor is the volume taken from an earlier stream's audio
        self._recentSamples = None
        self._heardSound = False

        self._stream.start()
        # a device starting up may give silence at first (see
        # `_waitOutWarmUp`), which recordings started now would start with
        self._waitOutWarmUp(lambda: self._heardSound)

    def _getInputLatency(self, sd):
        """Get how long after being captured samples arrive from the stream,
        as far as PortAudio can say, which is used to timestamp blocks when the
        stream's own timestamps can't be (see `_estimateBlockStartTime`).

        That's the latency PortAudio gives a stream with its lowest latency,
        'low'. A stream asked for more latency (see `streamLatency`) gives more,
        but that's room to hold samples, which with WASAPI doesn't hold them up:
        the time from capture to callback was the same with 22 and 60 ms, as
        measured against Psychtoolbox's timestamps for the same samples. So a
        stream with 'low' latency is opened here to ask, unless this one is.

        Parameters
        ----------
        sd : module
            The `sounddevice` module.

        Returns
        -------
        float or None
            Latency in seconds, or `None` to use the open stream's.
        """
        if self._streamLatency == 'low':
            return None

        try:
            probe = sd.InputStream(
                samplerate=self._sampleRateHz,
                channels=self._channels,
                device=self._device.deviceIndex,
                latency='low',
                dtype='float32',
            )
        except Exception as err:
            logging.debug(
                "Couldn't open a low latency stream to find the input latency, "
                "using the stream's own: {}".format(err))
            return None

        try:
            return float(probe.latency)
        finally:
            probe.close()

    def close(self):
        """Close the stream for this microphone device.
        """
        # if we have microphones attached to this stream, don't close it until 
        # all microphones have been removed
        if self._clients:
            return 

        if self._stream is None:
            logging.warning(
                "Attempted to close microphone stream which is already closed."
            )
            return

        try:
            self._stream.stop()
            self._stream.close()
        except Exception as e:
            logging.error(f"Error occurred while closing microphone stream: {e}")
            raise AudioStreamError(
                "An error occurred while closing the microphone stream. See logs for details."
            ) from e
    
    def getRecording(self):
        """Get the recorded audio data.

        **Not supported by this backend.** This device does not keep a recording
        of its own: it writes samples straight into the buffer of each client
        bound to it, each of which has its own recording window. Ask the client
        for its recording instead, for example
        `psychopy.sound.Microphone.getRecording()`.

        Raises
        ------
        NotImplementedError
            Always.

        """
        raise NotImplementedError(
            "`SoundDeviceMicrophoneDevice` does not hold a recording of its "
            "own. Samples are written to the clients bound to this device, so "
            "call `getRecording()` on the client (e.g. the `Microphone` or "
            "`Camera` object) which requested the recording.")

    def _getTime(self):
        """Get current time in the timebase blocks are timestamped in.

        That's the host's monotonic clock, which PortAudio's timestamps are on
        with most host APIs; those with a clock of their own have theirs
        converted to it (see `_getStreamClockOffset`).

        Returns
        -------
        float
            Current time in seconds.

        """
        return time.monotonic()
    
    def record(self, when=None, waitForStart=0, stopTime=None):
        """Start recording from the microphone. This method is an alias for `start()`.
        
        **Deprecated**: No longer in use. Recordings are now managed by the 
        microphone objects attached to this device. Call `start()` on the 
        microphone object to begin recording, and `stop()` to end recording.

        """
        pass

    def start(self, when=None, waitForStart=0, stopTime=None):
        """Start recording from the microphone. Alias for `record()`.

        **Deprecated**: No longer in use. Recordings are now managed by the 
        microphone objects attached to this device. Call `start()` on the 
        microphone object to begin recording, and `stop()` to end recording.

        """
        self.record(when=when, waitForStart=waitForStart, stopTime=stopTime)
    
    def stop(self, *args, **kwargs):
        """Stop recording from the microphone.

        **Deprecated**: No longer in use. Recordings are now managed by the 
        microphone objects attached to this device. Call `stop()` on the 
        microphone object to end recording.

        """
        pass

    def pause(self):
        """Pause recording from the microphone. Can be resumed with `record()`."""
        pass

    def poll(self):
        """Poll the microphone for new data. 
        """
        pass  # nop

    @staticmethod
    def queryDevices():
        """Query devices using device manager.
        
        Returns
        -------
        list of dict 
            List of available microphone devices where configurations are given as
            dicts in a format similar to PTB.

        """
        try:
            import sounddevice as sd
        except (ModuleNotFoundError, ImportError):
            msg = (
                "Failed to query audio output devices because the 'sounddevice' library is "
                "not installed."
            )
            logging.error(msg)
            raise DeviceNotConnectedError(
                _translate(msg),
                deviceClass=SoundDeviceMicrophoneDevice)

        # only list devices from one host API (WASAPI on Windows), so that a
        # name means one device
        hostAPI = getSoundDeviceHostAPI()
        hostAPINames = [api['name'] for api in sd.query_hostapis()]

        devices = []
        for dev in sd.query_devices():
            # skip devices with no input channels, i.e. anything we cannot
            # capture from
            if dev['max_input_channels'] == 0:
                continue
            if hostAPI is not None and dev['hostapi'] != hostAPI:
                continue

            hostAPIName = hostAPINames[dev['hostapi']]

            # build a dict with the same keys as psychtoolbox for consistency
            devDict = {
                'DeviceIndex': dev['index'],
                'HostAudioAPIId': dev['hostapi'],
                'HostAudioAPIName': hostAPIName,
                'DeviceName': dev['name'],
                'NrInputChannels': dev['max_input_channels'],
                'NrOutputChannels': dev['max_output_channels'],
                'LowInputLatency': dev['default_low_input_latency'],
                'HighInputLatency': dev['default_high_input_latency'],
                'LowOutputLatency': dev['default_low_output_latency'],
                'HighOutputLatency': dev['default_high_output_latency'], 
                'DefaultSampleRate': dev['default_samplerate']
            }
            devices.append(devDict)

        # On Linux, PortAudio's PulseAudio host API comes last, so isn't
        # chosen by default: its timestamps put blocks several ms out (see
        # `_warnAboutTiming`)
        return rankDevicesByHostAPI(devices)

    def findBestDevice(self, index, sampleRateHz, channels):
        """
        Find the closest match among the microphone profiles listed by psychtoolbox as valid.

        Parameters
        ----------
        index : int
            Index of the device
        sampleRateHz : int
            Sample rate of the device
        channels : int
            Number of audio channels in input stream

        Returns
        -------
        AudioDeviceInfo
            Device info object for the chosen configuration

        Raises
        ------
        logging.Warning
            If an exact match can't be found, will use the first match to the device index and
            raise a warning.
        KeyError
            If no match is found whatsoever, will raise a KeyError
        """
        # start off with no chosen device and no fallback
        fallbackDevice = None
        chosenDevice = None
        # iterate through device profiles
        for profile in self.getDevices():
            # if same index, keep as fallback (the first, if a name matches several)
            if fallbackDevice is None and index in (profile.deviceIndex, profile.deviceName):
                fallbackDevice = profile
            # if same everything, we got it!
            if all((
                index in (profile.deviceIndex, profile.deviceName),
                profile.defaultSampleRate == sampleRateHz,
                profile.inputChannels == channels,
            )):
                chosenDevice = profile

        if chosenDevice is None and fallbackDevice is not None:
            # if no exact match found, use fallback and raise warning
            logging.warning(
                f"Could not find exact match for specified parameters (index={index}, sampleRateHz="
                f"{sampleRateHz}, channels={channels}), falling back to best approximation ("
                f"index={fallbackDevice.deviceIndex}, "
                f"name={fallbackDevice.deviceName},"
                f"sampleRateHz={fallbackDevice.defaultSampleRate}, "
                f"channels={fallbackDevice.inputChannels})"
            )
            chosenDevice = fallbackDevice
        elif chosenDevice is None:
            # if no index match found, raise error
            raise DeviceNotConnectedError(
                _translate(
                    "Could not find any audio recording device with index {index}", 
                ).format(index=index), 
                deviceClass=SoundDeviceMicrophoneDevice
            )

        return chosenDevice

    def isSameDevice(self, other):
        """
        Determine whether this object represents the same physical microphone as a given other
        object.

        Parameters
        ----------
        other : SoundDeviceMicrophoneDevice, dict
            Other SoundDeviceMicrophoneDevice to compare against, or a dict of params (which must 
            include `index` as a key)

        Returns
        -------
        bool
            True if the two objects represent the same physical device
        """
        if isinstance(other, type(self)):
            # if given another object, get index
            index = other.index
        elif isinstance(other, dict) and "index" in other:
            # if given a dict, get index from key
            index = other['index']
        else:
            # if the other object is the wrong type or doesn't have an index, it's not this
            return False

        return index in (self.index, self._device.deviceName)

    @staticmethod
    def getDevices():
        """Get a `list` of audio capture device (i.e. microphones) descriptors.
        On Windows, only WASAPI devices are used.

        Returns
        -------
        list
            List of `AudioDevice` descriptors for suitable capture devices. If
            empty, no capture devices have been found.

        """
        allDevs = SoundDeviceMicrophoneDevice.queryDevices()

        # make sure we have an array of descriptors
        allDevs = [allDevs] if isinstance(allDevs, dict) else allDevs

        # create list of descriptors only for capture devices
        devObjs = []
        for dev in allDevs:
            # descriptors share PTB's format, but were queried with sounddevice
            desc = AudioDeviceInfo.createFromPTBDesc(dev)
            desc.audioLib = 'sounddevice'
            devObjs.append(desc)
        inputDevices = [desc for desc in devObjs if desc.isCapture]

        return inputDevices

    @staticmethod
    def isAvailable():
        """Whether `sounddevice` can be imported, which this backend needs.
        """
        try:
            import sounddevice  # noqa: F401
        except (ImportError, OSError):  # OSError if PortAudio itself is missing
            return False

        return True

    @staticmethod
    def getAvailableDevices():
        """Get available microphone devices using sounddevice.

        Devices are listed by sounddevice itself rather than by Psychtoolbox, so
        names, sample rates and channels are those this backend will open.

        Returns
        -------
        list of dict
            List of available microphone devices where configurations are given as
            dicts in a format similar to PTB.

        """
        # skip in vm
        if st.isVM_CI():  # GitHub actions VM does not have a sound device
            return []

        devices = []
        for profile in SoundDeviceMicrophoneDevice.getDevices():
            device = {
                'deviceName': profile.deviceName,
                'deviceClass': "psychopy.hardware.microphone.MicrophoneDevice",
                # use the name as index, which is stable between sessions
                'index': profile.deviceName,
                'sampleRateHz': profile.defaultSampleRate,
                'channels': profile.inputChannels,
            }
            devices.append(device)

        return devices
    
    def addListener(self, listener, startLoop=False):
        """
        Add a listener, which will receive all the same messages as this device.

        Parameters
        ----------
        listener : str or psychopy.hardware.listener.BaseListener
            Either a Listener object, or use one of the following strings to create one:
            - "liaison": Create a LiaisonListener with DeviceManager.liaison as the server
            - "print": Create a PrintListener with default settings
            - "log": Create a LoggingListener with default settings
        startLoop : bool
            If True, then upon adding the listener, start up an asynchronous loop to dispatch messages.
        """
        # add listener as normal
        listener = BaseResponseDevice.addListener(self, listener, startLoop=startLoop)
        # if we're starting a listener loop, start recording
        if startLoop:
            self.start()
        
        return listener

    def clearListeners(self):
        """
        Remove any listeners from this device.

        Returns
        -------
        bool
            True if completed successfully
        """
        # clear listeners as normal
        resp = BaseResponseDevice.clearListeners(self)
        # stop recording
        self.stop()

        return resp

    def dispatchMessages(self, clear=True):
        """
        Dispatch current volume as a MicrophoneResponse object to any attached listeners.

        Parameters
        ----------
        clear : bool
            If True, will clear the recording up until now after dispatching the volume. This is
            useful if you're just sampling volume and aren't wanting to store the recording.

        """
        # If the stream is not running there is nothing to report. This checks
        # the stream rather than `isStarted`, which belongs to the backends that
        # start and stop recording on the device itself; this one streams
        # continuously from the moment it is opened.
        if self._stream is None or not self._stream.active:
            return
        
        # create a response object
        message = MicrophoneResponse(
            logging.defaultClock.getTime(),
            self.getCurrentVolume(),
            device=self,
        )

        # dispatch to listeners
        for listener in self.listeners:
            listener.receiveMessage(message)
        
        return message

if __name__ == "__main__":
    pass

