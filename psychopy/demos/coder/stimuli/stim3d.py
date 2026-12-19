#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Demo for 3D stimulus classes.

This demonstrates how to load a 3D model from a Wavefront OBJ file, render it,
set lighting and adjust materials.

Press `q` to quit.

"""
import os

from psychopy import core, event
import psychopy.visual as visual
from psychopy.visual import (
    LightSource, BlinnPhongMaterial, ObjMeshStim, SphereStim)
import psychopy.tools.mathtools as mt

# open a window to render the shape
win = visual.Window((800, 600))
win.scrWidthPIX = 800  # set if you don't have a monitor profile, stim sizes may be incorrect

# distance from the observer to draw objects, note -Z is away from the observer
objDist = -5.0

# Load the teapot model. Loading an OBJ file can be slow, so do it before any
# time-critical part of your experiment.
teapotPath = os.path.join(os.path.dirname(__file__), 'teapot.obj')
teapot = ObjMeshStim(win, teapotPath)

# the model is about 6 units wide, scale it down to fit the scene
teapot.thePose.modelScale = 0.3

# The model's origin is the center of its base, so lower the teapot to center it
# in view. Position is set by editing the stimuli's rigid body class.
teapot.thePose.pos = (0, -0.45, objDist)

# create a grey material and assign it, the model has no material file of its
# own. Grey avoids washing out to white where the colored lights overlap.
teapot.material = BlinnPhongMaterial(
    win, diffuseColor=(0, 0, 0), specularColor=(0, 0, 0), shininess=50.0)

# setup scene lights, placed in front of the teapot
lightDist = objDist + 2.0
redLight = LightSource(
    win,
    pos=(0, 0.8, lightDist),
    diffuseColor='red',
    specularColor='red',
    lightType='point')
greenLight = LightSource(
    win,
    pos=(-1.0, -0.5, lightDist),
    diffuseColor='lightgreen',
    specularColor='lightgreen',
    lightType='point')
blueLight = LightSource(
    win,
    pos=(1.0, -0.5, lightDist),
    diffuseColor='blue',
    specularColor='blue',
    lightType='point')

# assign the lights to the scene
win.lights = [redLight, greenLight, blueLight]

# Draw spheres at the positions of the light sources to show them. Note that the
# spheres themselves are not emitting light, just made to appear so.
redSphere = SphereStim(win, radius=0.05)
redSphere.thePose.pos = redLight.pos
redSphere.material = BlinnPhongMaterial(win, emissionColor='red')

greenSphere = SphereStim(win, radius=0.05)
greenSphere.thePose.pos = greenLight.pos
greenSphere.material = BlinnPhongMaterial(win, emissionColor='lightgreen')

blueSphere = SphereStim(win, radius=0.05)
blueSphere.thePose.pos = blueLight.pos
blueSphere.material = BlinnPhongMaterial(win, emissionColor='blue')

# text to overlay
message = visual.TextStim(
    win, text="Press 'q' to quit.", pos=(0, -0.8), units='norm')

# tip the teapot towards the observer so the lid can be seen
tilt = mt.quatFromAxisAngle((1, 0, 0), 20.0)

angle = 0.0  # initial angle for the teapot rotation
spinAxis = (0, 1, 0)  # spin around the teapot's vertical axis

while 'q' not in event.getKeys():
    # set the projection, must be done every frame prior to drawing 3D stimuli
    win.setPerspectiveView()

    win.useLights = True  # enable lighting

    # spin the teapot about its vertical axis by angle, then tilt it
    spin = mt.quatFromAxisAngle(spinAxis, angle)
    teapot.thePose.ori = mt.multQuat(tilt, spin)

    # draw the teapot
    teapot.draw()

    # Disable lights for 2D stimuli and light source shapes, or else colors will
    # be modulated.
    win.useLights = False

    # Disabling lighting will cause these not to appear shaded by other light
    # sources in the scene.
    redSphere.draw()
    greenSphere.draw()
    blueSphere.draw()

    win.resetEyeTransform()  # reset the transformation to draw 2D stimuli

    message.draw()

    win.flip()

    angle += 0.5  # rotate the teapot by 0.5 degrees next frame

win.close()
core.quit()
