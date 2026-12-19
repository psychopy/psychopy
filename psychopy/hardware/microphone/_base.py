# -*- coding: utf-8 -*-

"""Device interfaces for physical microphone devices.

"""

# Part of the PsychoPy library
# Copyright (C) 2002-2018 Jonathan Peirce (C) 2019-2025 Open Science Tools Ltd.
# Distributed under the terms of the GNU General Public License (GPL).

__all__ = [
    "MicrophoneResponse",
    "BaseMicrophoneDevice",
]

import time
import numpy as np
import psychopy.logging as logging
from psychopy.preferences import prefs
from psychopy import logging as logging, prefs, core
from psychopy.hardware.exceptions import DeviceNotConnectedError
from psychopy.localization import _translate
from psychopy.hardware import BaseDevice, BaseResponse, BaseResponseDevice
from psychopy.sound.audiodevice import AudioDeviceInfo, AudioDeviceStatus
from psychopy.tools import systemtools as st
from psychopy.tools.audiotools import SAMPLE_RATE_48kHz


class MicrophoneResponse(BaseResponse):
    """Base class for microphone responses, used by listeners attached to MicrophoneDevice 
    instances.
    """
    pass


class BaseMicrophoneDevice(BaseDevice):
    """Base class for microphone devices.

    This class opens a stream to a physical microphone device and passes the data to 
    clients of type `psychopy.sound.Microphone`. Whether samples are passed to clients 
    is determined by the requested start time of each client; if the current time of 
    the stream is before the requested start time of a client, samples will not be passed 
    to that client.

    """
    # How much of the latest audio (s) is kept for `getCurrentVolume()`, and the latest samples
    # themselves (`None` until any arrive). A block from the stream (or a read of it) may hold
    # only a few ms of audio, shorter than the time frame asked for.
    _recentSecs = 2.0
    _recentSamples = None
    # Longest to wait (s), once the stream has started capturing, for the
    # device to give sound rather than silence (see `_waitOutWarmUp`), 0 not
    # to wait
    _warmUpTimeout = 1.5

    @staticmethod
    def isAvailable():
        """Whether the audio library this backend uses can be loaded.

        `MicrophoneDevice` skips backends which aren't available, moving on to
        the next one in the `audioLib` preference.

        Returns
        -------
        bool
            True if the backend can be used.
        """
        return True

    @staticmethod
    def chooseDefaultDevice(devices):
        """Choose which of the given capture devices to use when none was
        asked for: the system's default input device, if it's among them, or
        else the first of them.

        Parameters
        ----------
        devices : list of AudioDeviceInfo
            Capture devices to choose from, as listed by the backend's
            `getDevices`. Must not be empty.

        Returns
        -------
        AudioDeviceInfo
            The chosen device.

        """
        from psychopy.sound import audiodevice

        default = audiodevice.getDefaultInputDevice()
        i = audiodevice.findDefaultDevice(
            [(dev.deviceName, dev.hostAPIName) for dev in devices], default)
        if i is not None:
            return devices[i]
        if default is not None:
            logging.warning(
                f"The system's default audio input device ({default[0]}, {default[1]}) isn't "
                f"among the recording devices found, using '{devices[0].deviceName}' instead."
            )

        return devices[0]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._recording = None
        self._stream = None
        self._isStarted = False

        # settings for the mic interface
        self._sampleRateHz = kwargs.get('sampleRateHz', SAMPLE_RATE_48kHz) 
        self._channels = kwargs.get('channels', 1)

        # sampling settings
        self._pollingInterval = kwargs.get('pollingInterval', 0.1)
        self._absStreamStartTime = -1.0  # absolute time the stream was started

        # Real-time buffer for storing the latest audio samples from the stream. This is
        # used for computing various properties of the incoming audio, e.g. current volume 
        # level. This updates every time the stream is polled for new audio data, and is 
        # cleared when the stream is closed.
        self._rtBuffer = []  

        # List of Microphone objects attached to this device stream. If present, the stream will
        # remain open until all attached Microphone objects have been removed. When samples
        # are recorded, they will be written to the recording buffer of each attached Microphone
        # object according to the requested start time of each Microphone.
        self._clients = []

        # Time the newest sample the stream has delivered was captured, in this
        # device's timebase. Used by `waitForSamples()` to tell when a
        # recording's samples have all arrived.
        self._absLastBlockEndTime = float('-inf')

        # listeners for liason
        self.listeners = []
    
    # --- device management methods ---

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
            If True, then upon adding the listener, start up an asynchronous loop to 
            dispatch messages.

        """
        # add listener as normal
        listener = BaseResponseDevice.addListener(
            self, listener, startLoop=startLoop)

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
        # if mic is not recording, there's nothing to dispatch
        if not self.isStarted:
            return
        
        # poll the mic now
        self.poll()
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

    # --- methods for managing the microphone stream ---

    @property
    def isOpen(self):
        """Whether the microphone stream is currently open (`bool`).
        """
        return self._stream is not None

    @property
    def isStarted(self):
        """Whether the microphone stream is currently started and taking samples (`bool`).
        """
        return self._isStarted

    def open(self):
        """Open the microphone device for recording.

        This intializes a stream to the physical microphone device and prepares it 
        for recording. The stream will remain open until `close()` is called, or 
        until all attached Microphone clients have been removed.

        """
        raise NotImplementedError("open() method must be implemented by subclass")
    
    def close(self):
        """Close the microphone device and release any resources.
        """
        raise NotImplementedError("close() method must be implemented by subclass")

    def start(self, *args, **kwargs):
        """Start the taking samples from the microphone. Alias of `open()`.
        """
        try:
            self.open()
        except NotImplementedError:
            NotImplementedError(
                'Called start() on a MicrophoneDevice subclass that does not ' \
                'implement open().')
    
    def stop(self, *args, **kwargs):
        """Stop recording audio from the microphone. Alias of `close()`.
        """
        try:
            self.close()
        except NotImplementedError:
            NotImplementedError(
                'Called stop() on a MicrophoneDevice subclass that does not '
                'implement close().')
    
    def poll(self):
        """Poll the microphone device for new audio data.

        This method should be called at regular intervals while the microphone stream 
        is open in order to process incoming audio data and pass it to attached
        Microphone clients. Be aware that not all backends require polling to be done
        manually.

        """
        raise NotImplementedError("poll() method must be implemented by subclass")
    
    # --- methods for managing attached Microphone clients ---

    @property
    def clients(self):
        """Microphone objects presently attached to this device stream (`list`).
        
        If present, the stream will remain open until all attached Microphone objects 
        have been removed.

        """
        return self._clients
    
    @property
    def clientCount(self):
        """The number of Microphone objects presently attached to this device 
        stream (`int`).
        """
        return len(self._clients)
    
    @property
    def canClose(self):
        """Whether the stream can be closed, i.e. whether there are any attached 
        Microphone clients that are currently using this stream.
        """
        return self.clientCount == 0

    def bind(self, mic):
        """Bind a Microphone object to this device stream.

        If an object of type `psychopy.sound.Microphone` is bound to this stream, 
        audio data will be written to the recording buffer of that object according 
        to the requested start time.

        Parameters
        ----------
        mic : `psychopy.sound.Microphone`
            The microphone object to bind.

        """
        # check if the microphone is already attached
        for m in self._clients:
            if m is mic:
                logging.warning(
                    "Attempted to bind a Microphone object to a stream that " \
                    "it is already bound to."
                )
                return
            
        self._clients.append(mic)

    def unbind(self, mic):
        """Unbind a Microphone object from this device stream.

        Parameters
        ----------
        mic : `psychopy.sound.Microphone`
            The microphone object to unbind.

        """
        # probably better to use `set()` here, maybe later we can do that
        for i, m in enumerate(self._clients):
            if m is mic:
                del self._clients[i]
                return
        
        logging.warning(
            "Attempted to unbind a Microphone object from a stream that " \
            "it is not bound to."
        )

    def _getRecordingSlice(self, client, absBlockStartTime, nSamples):
        """Get which samples of a block from the stream belong to a client's
        recording.

        A block can straddle the requested start or stop time of a recording,
        so only the samples between them are kept: the rest were captured
        before the recording was asked to start or after it was asked to stop.

        Parameters
        ----------
        client : object
            Bound client (e.g. `psychopy.sound.Microphone`), which has the
            attributes `_tRecordingStartRequested` and
            `_tRecordingStopRequested`, in this device's timebase.
        absBlockStartTime : float
            Time the first sample in the block was captured, in this device's
            timebase.
        nSamples : int
            Number of samples in the block.

        Returns
        -------
        slice
            Slice of the block's samples within the recording (empty if none
            are).
        """
        start = round(
            (client._tRecordingStartRequested - absBlockStartTime) * self._sampleRateHz)
        start = min(max(0, start), nSamples)
        stop = nSamples
        if client._tRecordingStopRequested is not None:
            stop = round(
                (client._tRecordingStopRequested - absBlockStartTime) * self._sampleRateHz)
            stop = min(max(start, stop), nSamples)

        return slice(start, stop)

    def _noteFirstSample(self, client, absBlockStartTime, recordingSlice):
        """Note when the first sample of a client's recording was captured.

        Call this with the slice `_getRecordingSlice()` gave for a block before
        its samples are added to the client's recording. The first block to
        add any sets the client's `_tFirstAudioSample` to the capture time of
        its first sample in the recording, in this device's timebase. That is
        the requested start time if the stream was already running then, and
        later if it was not. Clients which line their recording up with
        something else, such as a camera lining its audio track up with its
        video track, read it from there.

        Parameters
        ----------
        client : object
            Bound client, which has the attribute `_nRecordedFrames`.
        absBlockStartTime : float
            Time the first sample in the block was captured, in this device's
            timebase.
        recordingSlice : slice
            Samples of the block within the client's recording.

        """
        if client._nRecordedFrames or \
                recordingSlice.stop <= recordingSlice.start:
            return  # not the first samples of the recording

        client._tFirstAudioSample = \
            absBlockStartTime + recordingSlice.start / self._sampleRateHz

    def waitForSamples(self, untilTime, timeout=0.5):
        """Wait until the stream has delivered the samples captured up to a
        given time.

        Samples reach bound clients some time after they are captured, since
        the device buffers them and the stream hands them over a block at a
        time. A client whose recording has just stopped can call this to make
        sure its recording holds everything up to the stop time before it is
        used.

        Parameters
        ----------
        untilTime : float
            Capture time to wait for, in this device's timebase (e.g. a client's
            `_tRecordingStopRequested`).
        timeout : float
            Longest to wait in seconds, once `untilTime` has passed.

        Returns
        -------
        bool
            `True` if samples up to `untilTime` have been delivered, `False` if
            the wait timed out or the stream is not capturing.

        """
        tStart = time.monotonic()
        # a time still to come has to be waited out before the timeout starts
        maxWait = max(0.0, untilTime - self._getTime()) + timeout
        while self._absLastBlockEndTime < untilTime:
            if not self._isCapturing() or time.monotonic() - tStart > maxWait:
                return False
            self._pollForSamples()
            time.sleep(0.001)

        return True

    def _waitOutWarmUp(self, heardSound, poll=None, interval=0.005):
        """Wait, once the stream has started capturing, for the device to give
        sound rather than silence.

        Some devices give silence (samples of exactly 0) for a while after
        capture starts on them: a webcam's microphone (Live! Cam Sync 1080p,
        Core Audio) gave 0.96-0.97 s of it, through sounddevice and
        Psychtoolbox alike (0.48 s once, after being left closed for 20 s).
        The stream's timestamps carry on as usual through it, so the silence
        stands in for what was captured then, rather than delaying it: a
        recording started then starts silent, by up to a second, and nothing
        says so. That's the device starting up, not the stream: a second
        stream opened on it while one was running got sound from its first
        sample, so waiting here costs nothing for a device already running.

        An input which is silent (a muted microphone, or a virtual device with
        nothing playing into it) can't be told apart from one still starting
        up, so it's waited for until `_warmUpTimeout`, with a warning.

        Parameters
        ----------
        heardSound : callable
            Returns whether the stream has given any sound yet.
        poll : callable or None
            Called each time round, for backends whose stream has to be read
            for its samples.
        interval : float
            How often (s) to check.

        Returns
        -------
        bool
            `True` if the device gave sound in time.

        """
        if not self._warmUpTimeout:
            return heardSound()

        tStart = time.monotonic()
        while not heardSound():
            waited = time.monotonic() - tStart
            if waited >= self._warmUpTimeout:
                logging.warning(
                    "Microphone #{} gave only silence for {:.1f} s after "
                    "starting, so recordings may be silent. That's to be "
                    "expected of a muted microphone or a virtual device; "
                    "otherwise it may be taking longer than that to start "
                    "up.".format(self._device.deviceIndex, waited))
                return False
            if poll is not None:
                poll()
            time.sleep(interval)

        logging.debug(
            "Microphone #{} gave sound {:.3f} s after starting.".format(
                self._device.deviceIndex, time.monotonic() - tStart))

        return True

    def _isCapturing(self):
        """Whether the stream is running and delivering samples (`bool`).
        """
        return self._stream is not None

    def _pollForSamples(self):
        """Get the stream to deliver any samples it is holding, for backends
        which need polling. Backends whose stream delivers samples on its own
        (e.g. from a callback) need do nothing.
        """
        pass

    def unbindAll(self):
        """Unbind all Microphone objects from this device stream.
        """
        self._clients.clear()

    # --- utility methods ---

    def getTime(self):
        """Get the current time of the microphone stream in seconds.

        This is used for determining when to start writing audio data to attached 
        Microphone clients based on their requested start time.

        Returns
        -------
        float
            The current time of the microphone stream in seconds.

        """
        return -1.0

    @property
    def currentVolume(self):
        """Get the current volume level of the microphone input. 
        
        This method is intended to be used for visualizing the input level of 
        the microphone, e.g. in a volume meter.

        Returns
        -------
        float
            The current volume level, see `getCurrentVolume()`.

        """
        return self.getCurrentVolume()

    def _keepRecentSamples(self, samples):
        """Add samples which have arrived from the stream to the latest audio kept for
        `getCurrentVolume()` (see `_recentSecs`)."""
        nKeep = max(1, int(self._recentSecs * self._sampleRateHz))
        recent = self._recentSamples
        if recent is not None and len(recent):
            samples = np.concatenate((recent, samples))
        # (a new array, rather than changed in place, as it's read on other threads)
        self._recentSamples = samples[-nKeep:]

    def getCurrentVolume(self, timeframe=0.2):
        """Get the current volume level of the microphone input. 
        
        This method is intended to be used for visualizing the input level of 
        the microphone, e.g. in a volume meter, or by a sound sensor. It
        doesn't need anything to be recording.

        Parameters
        ----------
        timeframe : float
            Time frame (s) over which to take samples from: the latest this
            long of the audio captured (up to `_recentSecs`). Default is 0.2s.

        Returns
        -------
        float
            Root mean square of the samples, times 10, of the loudest channel.
            This depends on the relative volume of the mic, but should mostly
            be between 0 (total silence) and 1 (very loud). 0 if the microphone
            isn't capturing.

        """
        if not self._isCapturing():
            return 0.0

        recent = self._recentSamples
        if recent is None or not len(recent):
            return 0.0

        nSamples = max(1, int(round(timeframe * self._sampleRateHz)))
        latest = np.asarray(recent[-nSamples:], dtype=np.float64)
        # The loudest channel, as one value which can be compared to a threshold whatever the
        # number of channels. A device may give a silent channel, e.g. a mono mic as stereo.
        rms = np.sqrt(np.mean(np.square(latest), axis=0))

        return round(float(np.max(rms)) * 10.0, 3)
    

if __name__ == "__main__":
    pass
