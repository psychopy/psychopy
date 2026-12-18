# -*- coding: utf-8 -*-
"""Regression tests for `Microphone.saveClips`."""
from pathlib import Path

from psychopy.sound.microphone import Microphone


class _StubClip:
    """Minimal stand-in for `AudioClip` that records save destinations."""

    def __init__(self, label, savedCalls):
        self.label = label
        self._savedCalls = savedCalls

    def save(self, filepath):
        path = Path(filepath)
        path.write_text(self.label, encoding="utf-8")
        self._savedCalls.append((self.label, path))


class _MicrophoneStandIn(Microphone):
    """Hardware-free `Microphone` preserving `saveClips`, `bank`, and `getClipFilename`."""

    def __init__(self, recordingFolder, name="mic", recordingExt="wav"):
        self.name = name
        self.recordingFolder = Path(recordingFolder)
        self.recordingExt = recordingExt
        self.device = None
        self._bound = False  # not recording, as `Microphone.__init__` leaves it
        self._recordingBuffer = []
        self.clips = {}
        self.scripts = {}
        self.lastClip = None
        self.lastScript = None

    def __del__(self):
        pass


def test_saveClips_clear_true_saves_all_clips_and_empties_list(tmp_path):
    savedCalls = []
    mic = _MicrophoneStandIn(recordingFolder=tmp_path)
    clips = [_StubClip(f"clip-{i}", savedCalls) for i in range(4)]
    mic.clips["trial"] = list(clips)

    mic.saveClips(clear=True)

    expected = [
        ("clip-0", tmp_path / "recording_mic_trial.wav"),
        ("clip-1", tmp_path / "recording_mic_trial_1.wav"),
        ("clip-2", tmp_path / "recording_mic_trial_2.wav"),
        ("clip-3", tmp_path / "recording_mic_trial_3.wav"),
    ]
    assert savedCalls == expected
    for label, path in expected:
        assert path.read_text(encoding="utf-8") == label
    assert mic.clips["trial"] == []


def test_saveClips_clear_false_saves_all_and_retains_clips(tmp_path):
    savedCalls = []
    mic = _MicrophoneStandIn(recordingFolder=tmp_path)
    clips = [_StubClip(f"clip-{i}", savedCalls) for i in range(4)]
    mic.clips["trial"] = list(clips)

    mic.saveClips(clear=False)

    assert [label for label, _ in savedCalls] == [
        "clip-0",
        "clip-1",
        "clip-2",
        "clip-3",
    ]
    assert mic.clips["trial"] == clips


def test_saveClips_multiple_tags_clear_true(tmp_path):
    savedCalls = []
    mic = _MicrophoneStandIn(recordingFolder=tmp_path)
    mic.clips["blockA"] = [_StubClip(f"a-{i}", savedCalls) for i in range(3)]
    mic.clips["blockB"] = [_StubClip(f"b-{i}", savedCalls) for i in range(4)]
    mic.clips["single"] = [_StubClip("s-0", savedCalls)]

    mic.saveClips(clear=True)

    expected = [
        ("a-0", tmp_path / "recording_mic_blockA.wav"),
        ("a-1", tmp_path / "recording_mic_blockA_1.wav"),
        ("a-2", tmp_path / "recording_mic_blockA_2.wav"),
        ("b-0", tmp_path / "recording_mic_blockB.wav"),
        ("b-1", tmp_path / "recording_mic_blockB_1.wav"),
        ("b-2", tmp_path / "recording_mic_blockB_2.wav"),
        ("b-3", tmp_path / "recording_mic_blockB_3.wav"),
        ("s-0", tmp_path / "recording_mic_single.wav"),
    ]
    assert savedCalls == expected
    assert mic.clips["blockA"] == []
    assert mic.clips["blockB"] == []
    assert mic.clips["single"] == []


def test_saveClips_multiple_tags_clear_false(tmp_path):
    savedCalls = []
    mic = _MicrophoneStandIn(recordingFolder=tmp_path)
    clipsA = [_StubClip(f"a-{i}", savedCalls) for i in range(2)]
    clipsB = [_StubClip(f"b-{i}", savedCalls) for i in range(3)]
    mic.clips["blockA"] = list(clipsA)
    mic.clips["blockB"] = list(clipsB)

    mic.saveClips(clear=False)

    assert len(savedCalls) == 5
    assert mic.clips["blockA"] == clipsA
    assert mic.clips["blockB"] == clipsB
