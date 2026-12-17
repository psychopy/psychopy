# -*- coding: utf-8 -*-
"""Regression tests for `AudioClip.rms` channel selection."""
import numpy as np
import pytest

from psychopy.sound import AudioClip, SAMPLE_RATE_48kHz


def _makeStereoClip():
    samples = np.column_stack(
        [
            np.array([0.25, -0.25, 0.25, -0.25], dtype=np.float32),
            np.array([0.75, -0.75, 0.75, -0.75], dtype=np.float32),
        ]
    )
    return AudioClip(samples=samples, sampleRateHz=SAMPLE_RATE_48kHz)


def _makeMonoClip():
    samples = np.array([[0.5], [-0.5], [0.5], [-0.5]], dtype=np.float32)
    return AudioClip(samples=samples, sampleRateHz=SAMPLE_RATE_48kHz)


def test_rms_stereo_channel_0():
    clip = _makeStereoClip()
    val = clip.rms(channel=0)
    assert isinstance(val, np.float32)
    assert np.isclose(val, 0.25)


def test_rms_stereo_channel_1():
    clip = _makeStereoClip()
    val = clip.rms(channel=1)
    assert isinstance(val, np.float32)
    assert np.isclose(val, 0.75)


def test_rms_mono_channel_0():
    clip = _makeMonoClip()
    val = clip.rms(channel=0)
    assert isinstance(val, np.float32)
    assert np.isclose(val, 0.5)


def test_rms_channel_none_stereo_and_mono():
    stereo = _makeStereoClip()
    stereoRms = stereo.rms(channel=None)
    assert isinstance(stereoRms, np.ndarray)
    assert stereoRms.shape == (2,)
    assert np.allclose(stereoRms, [0.25, 0.75])

    mono = _makeMonoClip()
    monoRms = mono.rms(channel=None)
    assert isinstance(monoRms, np.float32)
    assert np.isclose(monoRms, 0.5)


@pytest.mark.parametrize("channel", [-1, 2])
def test_rms_stereo_out_of_bounds_raises(channel):
    clip = _makeStereoClip()
    with pytest.raises(AssertionError):
        clip.rms(channel=channel)


@pytest.mark.parametrize("channel", [-1, 1])
def test_rms_mono_out_of_bounds_raises(channel):
    clip = _makeMonoClip()
    with pytest.raises(AssertionError):
        clip.rms(channel=channel)
