#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Unit tests for psychopy.hardware.spatial.TrackerData."""

import numpy as np
import pytest

import psychopy.tools.mathtools as mt
from psychopy.hardware.spatial import TrackerData


def test_trackerdata_init_assigns_accelerations_and_velocities_correctly():
    td = TrackerData(
        absSampleTime=12.5,
        pos=(1.0, 2.0, 3.0),
        ori=(0.0, 0.0, 0.0, 1.0),
        linearVelocity=(0.1, 0.2, 0.3),
        angularVelocity=(0.4, 0.5, 0.6),
        linearAcceleration=(1.1, 1.2, 1.3),
        angularAcceleration=(2.1, 2.2, 2.3),
        compassHeading=45,
    )

    assert td.absSampleTime == 12.5
    assert isinstance(td.absSampleTime, float)
    assert np.allclose(td.linearVelocity, [0.1, 0.2, 0.3])
    assert np.allclose(td.angularVelocity, [0.4, 0.5, 0.6])
    assert np.allclose(td.linearAcceleration, [1.1, 1.2, 1.3])
    assert np.allclose(td.angularAcceleration, [2.1, 2.2, 2.3])
    assert td.compassHeading == 45.0
    assert isinstance(td.compassHeading, float)
    assert isinstance(td.thePose, mt.RigidBodyPose)


def test_trackerdata_pos_ori_posori_getters_and_setters():
    td = TrackerData(
        absSampleTime=1.0,
        pos=(1.0, 2.0, 3.0),
        ori=(0.0, 0.0, 0.0, 1.0),
    )

    assert np.allclose(td.pos, [1.0, 2.0, 3.0])
    assert np.allclose(td.ori, [0.0, 0.0, 0.0, 1.0])
    pos, ori = td.posOri
    assert np.allclose(pos, [1.0, 2.0, 3.0])
    assert np.allclose(ori, [0.0, 0.0, 0.0, 1.0])

    # Prime pose matrix cache, then update pos and ensure matrix reflects update
    _ = td.thePose.getModelMatrix()
    td.pos = (4.0, 5.0, 6.0)
    assert np.allclose(td.pos, [4.0, 5.0, 6.0])
    assert np.allclose(td.thePose.pos, [4.0, 5.0, 6.0])
    assert np.allclose(td.thePose.getModelMatrix()[:3, 3], [4.0, 5.0, 6.0])

    q = (0.0, 0.0, np.sqrt(0.5), np.sqrt(0.5))
    td.ori = q
    assert np.allclose(td.ori, q)
    assert np.allclose(td.thePose.ori, q)

    new_pos = (7.0, 8.0, 9.0)
    new_ori = (0.0, 1.0, 0.0, 0.0)
    td.posOri = (new_pos, new_ori)
    got_pos, got_ori = td.posOri
    assert np.allclose(got_pos, new_pos)
    assert np.allclose(got_ori, new_ori)
    assert np.allclose(td.pos, new_pos)
    assert np.allclose(td.ori, new_ori)


def test_trackerdata_thepose_setter_and_type_check():
    td = TrackerData(absSampleTime=0.0)
    new_pose = mt.RigidBodyPose((10.0, 20.0, 30.0), (0.0, 0.0, 0.0, 1.0))
    td.thePose = new_pose

    assert td.thePose is new_pose
    assert np.allclose(td.pos, [10.0, 20.0, 30.0])

    with pytest.raises(TypeError):
        td.thePose = "not a pose"


def test_trackerdata_imu_setters_and_compass_heading_coercion():
    orig_lin_acc = np.array([1.0, 2.0, 3.0], dtype=float)
    td = TrackerData(absSampleTime=0, linearAcceleration=orig_lin_acc)

    td.absSampleTime = 5
    assert td.absSampleTime == 5.0
    assert isinstance(td.absSampleTime, float)

    td.linearVelocity = (1.0, 2.0, 3.0)
    td.angularVelocity = (4.0, 5.0, 6.0)
    td.linearAcceleration = (7.0, 8.0, 9.0)
    td.angularAcceleration = (10.0, 11.0, 12.0)

    assert np.allclose(td.linearVelocity, [1.0, 2.0, 3.0])
    assert np.allclose(td.angularVelocity, [4.0, 5.0, 6.0])
    assert np.allclose(td.linearAcceleration, [7.0, 8.0, 9.0])
    assert np.allclose(td.angularAcceleration, [10.0, 11.0, 12.0])
    # Mutating via setter should not overwrite the caller's original input array
    assert np.allclose(orig_lin_acc, [1.0, 2.0, 3.0])

    td.compassHeading = 90
    assert td.compassHeading == 90.0
    assert isinstance(td.compassHeading, float)
