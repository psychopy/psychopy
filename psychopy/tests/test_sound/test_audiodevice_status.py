# -*- coding: utf-8 -*-
"""Regression tests for `AudioDeviceStatus` properties."""
from psychopy.sound.audiodevice import AudioDeviceStatus


_INITIAL_VALUES = {
    "active": True,
    "state": 3,
    "requestedStartTime": 1.1,
    "startTime": 2.2,
    "captureStartTime": 3.3,
    "requestedStopTime": 4.4,
    "estimatedStopTime": 5.5,
    "currentStreamTime": 6.6,
    "elapsedOutSamples": 700,
    "positionSecs": 8.8,
    "recordedSecs": 9.9,
    "readSecs": 10.1,
    "schedulePosition": 11.2,
    "xRuns": 12,
    "totalCalls": 13,
    "timeFailed": 14.4,
    "bufferSize": 1024,
    "cpuLoad": 0.25,
    "predictedLatency": 0.015,
    "latencyBias": 0.005,
    "sampleRate": 48000,
    "outDeviceIndex": 2,
    "inDeviceIndex": 4,
    "audioLib": "ptb",
}

_UPDATED_VALUES = {
    "active": False,
    "state": 2,
    "requestedStartTime": 101.1,
    "startTime": 102.2,
    "captureStartTime": 103.3,
    "requestedStopTime": 104.4,
    "estimatedStopTime": 105.5,
    "currentStreamTime": 106.6,
    "elapsedOutSamples": 1700,
    "positionSecs": 108.8,
    "recordedSecs": 109.9,
    "readSecs": 110.1,
    "schedulePosition": 111.2,
    "xRuns": 112,
    "totalCalls": 113,
    "timeFailed": 114.4,
    "bufferSize": 2048,
    "cpuLoad": 0.75,
    "predictedLatency": 0.035,
    "latencyBias": 0.015,
    "sampleRate": 96000,
    "outDeviceIndex": 5,
    "inDeviceIndex": 6,
    "audioLib": "sounddevice",
}


def test_audiodevice_status_constructor_all_fields_distinct():
    status = AudioDeviceStatus(**_INITIAL_VALUES)

    for field, expected in _INITIAL_VALUES.items():
        assert getattr(status, field) == expected, (
            f"Field {field!r} returned {getattr(status, field)!r}, expected {expected!r}"
        )

    assert status.isPlayback is True
    assert status.isCapture is True
    assert status.isDuplex is True


def test_audiodevice_status_property_setters_do_not_clobber_other_fields():
    expected = dict(_INITIAL_VALUES)
    status = AudioDeviceStatus(**expected)

    for field, newValue in _UPDATED_VALUES.items():
        setattr(status, field, newValue)
        expected[field] = newValue
        for checkField, expectedVal in expected.items():
            actualVal = getattr(status, checkField)
            assert actualVal == expectedVal, (
                f"After setting {field!r}={newValue!r}, field {checkField!r} "
                f"was {actualVal!r} instead of {expectedVal!r}"
            )


def test_audiodevice_status_createFromPTBDesc():
    desc = {
        "Active": 1,
        "State": 1,
        "RequestedStartTime": 10.5,
        "StartTime": 10.6,
        "CaptureStartTime": 10.7,
        "RequestedStopTime": 20.5,
        "EstimatedStopTime": 20.8,
        "CurrentStreamTime": 15.2,
        "ElapsedOutSamples": 48000,
        "PositionSecs": 1.0,
        "RecordedSecs": 0.5,
        "ReadSecs": 0.25,
        "SchedulePosition": 0.75,
        "XRuns": 3,
        "TotalCalls": 42,
        "TimeFailed": 0.01,
        "BufferSize": 512,
        "CPULoad": 0.12,
        "PredictedLatency": 0.008,
        "LatencyBias": 0.002,
        "SampleRate": 48000,
        "OutDeviceIndex": 1,
        "InDeviceIndex": 2,
    }

    status = AudioDeviceStatus.createFromPTBDesc(desc)

    assert status.active is True
    assert status.state == 1
    assert status.isPlayback is True
    assert status.isCapture is False
    assert status.isDuplex is False
    assert status.requestedStartTime == 10.5
    assert status.startTime == 10.6
    assert status.captureStartTime == 10.7
    assert status.requestedStopTime == 20.5
    assert status.estimatedStopTime == 20.8
    assert status.currentStreamTime == 15.2
    assert status.elapsedOutSamples == 48000
    assert status.positionSecs == 1.0
    assert status.recordedSecs == 0.5
    assert status.readSecs == 0.25
    assert status.schedulePosition == 0.75
    assert status.xRuns == 3
    assert status.totalCalls == 42
    assert status.timeFailed == 0.01
    assert status.bufferSize == 512
    assert status.cpuLoad == 0.12
    assert status.predictedLatency == 0.008
    assert status.latencyBias == 0.002
    assert status.sampleRate == 48000
    assert status.outDeviceIndex == 1
    assert status.inDeviceIndex == 2
    assert status.audioLib == "ptb"
