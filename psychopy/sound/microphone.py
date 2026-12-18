#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Audio recording using a microphone.
"""

# Part of the PsychoPy library
# Copyright (C) 2002-2018 Jonathan Peirce (C) 2019-2025 Open Science Tools Ltd.
# Distributed under the terms of the GNU General Public License (GPL).

__all__ = ['Microphone']

from pathlib import Path
from psychopy import logging, clock
from psychopy.constants import NOT_STARTED
from psychopy.hardware import DeviceManager
from psychopy.tools.attributetools import logAttrib
import numpy as np


class Microphone:
    """Class for managing audio capture devices. 
    
    This class provides a high-level interface for recording audio from a 
    microphone, storing clips, and saving them to files. The actual audio 
    capture is handled by a backend-specific device class.
    
    """
    def __init__(
            self,
            device=None,
            sampleRateHz=None,
            channels=None,
            streamBufferSecs=2.0,
            maxRecordingSize=24000,
            policyWhenFull='warn',
            exclusive=False,
            audioRunMode=0,
            name="mic",
            recordingFolder=Path.home(),
            recordingExt="wav",
            # legacy
            audioLatencyMode=None,
    ):
        # store name
        self.name = name

        # store folder
        self.recordingFolder = Path(recordingFolder)

        # store ext (without dot)
        while recordingExt.startswith("."):
            recordingExt = recordingExt[1:]
        self.recordingExt = recordingExt

        # look for device if initialised
        self.device = DeviceManager.getDevice(device)

        # if no matching name, try matching index
        if self.device is None:
            self.device = DeviceManager.getDeviceBy("index", device)

        # if still no match, make a new device
        if self.device is None:
            self.device = DeviceManager.addDevice(
                deviceClass="psychopy.hardware.microphone.MicrophoneDevice", 
                deviceName=device,
                index=device,
                sampleRateHz=sampleRateHz,
                channels=channels,
                streamBufferSecs=streamBufferSecs,
                maxRecordingSize=maxRecordingSize,
                policyWhenFull=policyWhenFull,
                exclusive=exclusive,
                audioRunMode=audioRunMode
            )

        # set policy when full (in case device already existed)
        self.policyWhenFull = policyWhenFull

        # internal variables for managing recording state
        self._tRecordingStartRequested = None
        self._tRecordingStopRequested = None
        self._isPaused = False  # if recordig has been paused
        # whether this is bound to the device, which then writes audio into
        # `_recordingBuffer`: from `record()` until a stopped recording has
        # been collected (see `_finishRecording()`)
        self._bound = False

        # stream object writes samples to this buffer
        self._recordingBuffer = []
        self._nRecordedFrames = 0
        self._active = False  # whether the microphone is currently active (i.e. recording or paused)
        # whether audio for the current recording has started arriving (set by backends which
        # stream into their clients' buffers)
        self._isRecording = False

        # setup clips and transcripts dicts
        self.clips = {}
        self.lastClip = None
        self.scripts = {}
        self.lastScript = None

        # set initial status
        self.status = NOT_STARTED

    def __del__(self):
        self.saveClips()
    
    @staticmethod
    def getAvailableDevices():
        """Get a list of available microphone devices.

        Returns
        -------
        list of dict

        """
        from psychopy.hardware.microphone import MicrophoneDevice
        return MicrophoneDevice.getAvailableDevices()
            
    @property
    def maxRecordingSize(self):
        """
        Until a file is saved, the audio data from a Microphone needs to be stored in RAM. To avoid 
        a memory leak, we limit the amount which can be stored by a single Microphone object. The 
        `maxRecordingSize` parameter defines what this limit is.

        Parameters
        ----------
        value : int
            How much data (in kb) to allow, default is 24mb (so 24,000kb)
        """
        return self.device.maxRecordingSize
    
    @maxRecordingSize.setter
    def maxRecordingSize(self, value):
        # set size
        self.device.maxRecordingSize = value
    
    def setMaxRecordingSize(self, value):
        self.maxRecordingSize = value
        # log
        logAttrib(
            obj=self, log=True, attrib="maxRecordingSize", value=value
        )
    setMaxRecordingSize.__doc__ = maxRecordingSize.__doc__

    # the Builder param has a different name
    setMaxSize = setMaxRecordingSize
    
    @property
    def policyWhenFull(self):
        """
        Until a file is saved, the audio data from a Microphone needs to be stored in RAM. To avoid 
        a memory leak, we limit the amount which can be stored by a single Microphone object. The 
        `policyWhenFull` parameter tells the Microphone what to do when it's reached that limit.

        Parameters
        ----------
        value : str
            One of:
            - "ignore": When full, just don't record any new samples
            - "warn": Same as ignore, but will log a warning
            - "error": When full, will raise an error
            - "rolling": When full, clears the start of the buffer to make room for new samples
        """
        return self.device.policyWhenFull
    
    @policyWhenFull.setter
    def policyWhenFull(self, value):
        self.device.policyWhenFull = value
    
    def setPolicyWhenFull(self, value):
        self.policyWhenFull = value
        # log
        logAttrib(
            obj=self, log=True, attrib="policyWhenFull", value=value
        )
    setPolicyWhenFull.__doc__ = policyWhenFull.__doc__

    @property
    def sampleRateHz(self):
        return self.device.sampleRateHz

    @property
    def recording(self):
        return self.device.recording

    @property
    def recBufferSecs(self):
        return self.device.recBufferSecs

    @property
    def latencyBias(self):
        return self.device.latencyBias

    @latencyBias.setter
    def latencyBias(self, value):
        self.device.latency_bias = value

    @property
    def audioLatencyMode(self):
        return self.device.audioLatencyMode

    @property
    def streamBufferSecs(self):
        return self.device.streamBufferSecs

    @property
    def streamStatus(self):
        return self.device.streamStatus

    @property
    def isRecBufferFull(self):
        return self.device.isRecBufferFull

    @property
    def isStarted(self):
        return self.device.isStarted

    @property
    def isRecording(self):
        return self.device.isRecording

    def start(self, when=None, waitForStart=0, stopTime=None):
        """Start recording audio from the microphone. The recording will continue 
        until stop() is called, or until the optional stopTime is reached.

        Alias of the `record()` method.

        """
        return self.record(when=when, waitForStart=waitForStart, stopTime=stopTime)

    def record(self, when=None, waitForStart=0, stopTime=None):
        """Start recording audio from the microphone. The recording will continue 
        until stop() is called, or until the optional stopTime is reached.

        The end of a stopped recording which hasn't been collected yet (by
        `getRecording()`, `bank()` or `clear()`) is left out from then on.

        Parameters
        ----------
        when : float, `psychopy.visual.Window` or None
            Time at which to start recording, as an absolute time in seconds on
            the clock `psychopy.clock.getTime()` reads, the same as `when` for
            `Sound.play()`. If a `psychopy.visual.Window`
            is passed, recording starts at its next flip. If None (the
            default), or a time which has already passed, recording will start
            immediately.
        waitForStart : float
            If > 0, record() will block until the recording has actually started, and 
            will return the time at which recording started.
        stopTime : float or None
            Time at which to stop recording from the start of the recording in seconds
            (from now, if `when` has already passed).
            If None (the default), recording will continue until stop() is called.

        Returns
        -------
        float
            The time at which recording started, in the timebase used by the 
            microphone device.
            
        """
        # the device schedules in its own timebase, so convert to that
        now = self.getTime()
        if when is None:
            tStart = now
        elif hasattr(when, 'getFutureFlipTime'):
            tStart = now + when.getFutureFlipTime(clock='now')
        else:
            tStart = now + float(when) - clock.getTime()
        # A time which has already passed (including 0) starts the recording
        # now. `stopTime` counts from the start, so from a start in the past
        # it used to cut the recording short by however long ago that was, or
        # leave nothing to record (`when=0` is when the clock started).
        self._tRecordingStartRequested = max(tStart, now)
        # Set after the start, as the device may be writing to us meanwhile if
        # still bound from the last recording: a block in between sees the new
        # start and the old stop, which keeps nothing from it.
        self._tRecordingStopRequested = None
        if stopTime is not None:
            self._tRecordingStopRequested = self._tRecordingStartRequested + stopTime
        # this is a new recording, so no audio for it has arrived yet
        self._isRecording = False

        if not self._bound:
            self.device.bind(self)  # register with device to receive audio data
            self._bound = True

        return self._tRecordingStartRequested

    def stop(self, blockUntilStopped=True, stopTime=None):
        """Stop recording audio from the microphone.

        Samples captured after the stop time are left out of the recording.
        Those captured before it reach this object some time after they are
        captured, so the last of them are still on their way when this
        returns. This doesn't wait for them, so it can be called while
        keeping to a frame rate: `getRecording()` (and so `bank()`) waits for
        them before handing the recording over.

        Parameters
        ----------
        blockUntilStopped : bool
            Not used, kept for compatibility: stopping never blocks.
        stopTime : float or None
            Seconds from now to stop recording at. If `None`, recording stops
            now. A stop already due sooner (e.g. from `record(stopTime=...)`)
            is kept.

        """
        if not self._bound:
            return 0.0  # no recording to stop

        tStop = self.getTime()
        if stopTime is not None:
            tStop += stopTime
        if self._tRecordingStopRequested is not None:
            tStop = min(tStop, self._tRecordingStopRequested)

        # The device stops writing to us at this time. This stays bound until
        # the samples from before then have arrived, see `_finishRecording()`.
        self._tRecordingStopRequested = tStop

        return 0.0

    def pause(self, blockUntilStopped=True, stopTime=None):
        return self.stop(
            blockUntilStopped=blockUntilStopped, stopTime=stopTime
        )

    def open(self):
        """Open the microphone device for recording. Must be called before 
        recording can begin.
        """
        # unregister from device
        # self.device.bind(self)
        return self.device.open()

    def close(self):
        """Close the microphone device and release any resources. Should be 
        called when finished with the device.
        """
        # unregister from device, or it is kept open for us
        self._unbind()

        return self.device.close()

    def reopen(self):
        return self.device.reopen()

    def _finishRecording(self):
        """Wait for the end of a stopped recording to arrive from the device,
        then stop receiving audio from it.

        Does nothing while recording, or before the stop time has passed, so
        that a recording can be looked at while it is still going.

        """
        tStop = self._tRecordingStopRequested
        if not self._bound or tStop is None or tStop > self.getTime():
            return

        waitForSamples = getattr(self.device, 'waitForSamples', None)
        if waitForSamples is not None and not waitForSamples(tStop):
            logging.warning(
                "The microphone did not deliver all the audio up to the end of "
                "the recording, so it may be cut short.")

        self._unbind()

    def _unbind(self):
        """Stop receiving audio from the device."""
        if not self._bound:
            return

        self.device.unbind(self)  # unregister from device to stop receiving audio data
        self._bound = False
        self._tRecordingStartRequested = -1.0  # reset
        self._tRecordingStopRequested = None

    def poll(self):
        """Poll the microphone device for new audio data. This method can be 
        called periodically while recording to check for new audio data.
        """
        # Devices whose stream hands samples over on its own (sounddevice's callback, or the
        # thread reading a Psychtoolbox stream) do nothing here. A Psychtoolbox device with no
        # polling interval reads its stream.
        return self.device.poll()
    
    def getTime(self):
        """Current time in the timebase used by the microphone device. 
        This is used for timestamping recordings and clips.

        Returns
        -------
        float
            Current time in seconds.
        
        """
        return self.device._getTime()

    def saveClips(self, clear=True):
        """
        Save all stored clips to audio files.

        Parameters
        ----------
        clear : bool
            If True, clips will be removed from this object once saved to files.
        """
        # Bank any unfinished recording: one still going, or stopped but not
        # collected yet. Only if there is one, as banking nothing warns that
        # there's no audio, which Builder experiments did on every exit.
        if self._bound or self._recordingBuffer:
            self.bank(tag="unfinished", transcribe=False)
        # iterate through all clips
        for tag in self.clips:
            # (a tag whose clips were saved and cleared by an earlier call has
            # none left, e.g. on exit, after the data were saved)
            if not self.clips[tag]:
                continue
            logging.info(f"Saving {len(self.clips[tag])} audio clips with tag {tag}")
            for i, clip in enumerate(self.clips[tag]):
                # construct filename
                filename = self.getClipFilename(tag, i)
                # save clip
                clip.save(self.recordingFolder / filename)
            # clear
            if clear:
                self.clips[tag].clear()

    def getClipFilename(self, tag, i=0):
        """
        Get the filename for a particular clip.

        Parameters
        ----------
        tag : str
            Tag assigned to the clip when `bank` was called
        i : int
            Index of clip within this tag (default is -1, i.e. the last clip)

        Returns
        -------
        str
            Constructed filename for this clip
        """
        # if there's more than 1 clip with this tag, append a counter
        counter = ""
        if i > 0:
            counter += f"_{i}"
        # construct filename
        filename = f"recording_{self.name}_{tag}{counter}.{self.recordingExt}"

        return filename

    def bank(self, tag=None, transcribe=False, **kwargs):
        """Store current buffer as a clip within the microphone object.

        This method is used internally by the Microphone component in Builder,
        don't use it for other applications. Either `stop()` or `pause()` must
        be called before calling this method.

        Parameters
        ----------
        tag : str or None
            Label for the clip.
        transcribe : bool or str
            Set to the name of a transcription engine (e.g. "GOOGLE") to
            transcribe using that engine, or set as `False` to not transcribe.
        kwargs : dict
            Additional keyword arguments to pass to
            :class:`~psychopy.sound.AudioClip.transcribe()`.

        """
        # make sure the tag exists in both clips and transcripts dicts
        if tag not in self.clips:
            self.clips[tag] = []

        if tag not in self.scripts:
            self.scripts[tag] = []

        # append current recording to clip list according to tag
        lastClip = self.getRecording()
        if lastClip is not None:
            self.lastClip = lastClip
            self.clips[tag].append(lastClip)
        else:
            # if no recording, return the correct number of items
            if transcribe:
                return None, None
            else:
                return None

        # synonymise null values
        nullVals = (
            'undefined', 'NONE', 'None', 'none', 'False', 'false', 'FALSE')
        if transcribe in nullVals:
            transcribe = False

        # append current clip's transcription according to tag
        if transcribe:
            if transcribe in ('Built-in', True, 'BUILT_IN', 'BUILT-IN',
                              'Built-In', 'built-in'):
                engine = "sphinx"
            elif type(transcribe) == str:
                engine = transcribe
            else:
                raise ValueError(
                    "Invalid transcription engine {} specified.".format(
                        transcribe))

            self.lastScript = self.lastClip.transcribe(
                engine=engine, **kwargs)
        else:
            self.lastScript = "Transcription disabled."

        self.scripts[tag].append(self.lastScript)

        # clear recording buffer
        self._recordingBuffer.clear()

        # return banked items
        if transcribe:
            return self.lastClip, self.lastScript
        else:
            return self.lastClip

    def clear(self):
        """Wipe all clips. Deletes previously banked audio clips.
        """
        # otherwise the end of a stopped recording could arrive afterwards
        self._finishRecording()
        # clear clips
        self.clips = {}
        # clear recording
        self._recordingBuffer.clear()

    def flush(self):
        """Get a copy of all banked clips, then clear the clips from storage.
        
        Returns
        -------
        dict
            A dictionary containing all banked clips.

        """
        # get copy of clips dict
        clips = self.clips.copy()
        self.clear()

        return clips

    def getRecording(self):
        """Get the current recording buffer as an AudioClip object.

        Once the recording has stopped, this waits for the last of its samples
        to arrive from the device first (see `stop()`).
        
        Returns
        -------
        AudioClip
            The current recording buffer as an AudioClip object.

        """
        if self.device is None:
            logging.warning("No microphone device found, cannot get recording.")
            return None

        self._finishRecording()

        if not self._recordingBuffer:
            logging.warning("No audio data in recording buffer.")
            return None
        
        # collapse recording buffer into a single array (blocks are trimmed to the requested start
        # time as they're written, so they can be joined as they are)
        self._recordingBuffer = [
            np.concatenate(self._recordingBuffer, axis=0, dtype=np.float32)]

        from psychopy.sound.audioclip import AudioClip

        return AudioClip(
            samples=self._recordingBuffer[0],
            sampleRateHz=self.device.sampleRateHz
            )

    def getCurrentVolume(self, timeframe=0.2):
        """Get the microphone volume.

        Parameters
        ----------
        timeframe : float
            Time frame (s) over which to take samples from: the latest this
            long of the audio captured. Default is 0.2s.

        Returns
        -------
        float
            Current microphone volume, of its loudest channel, see
            `BaseMicrophoneDevice.getCurrentVolume`.

        """
        return self.device.getCurrentVolume(timeframe=timeframe)


if __name__ == "__main__":
    pass
