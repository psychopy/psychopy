"""
This simple Coder demo demonstrates how to integrate a Pupil Labs Neon eye-tracker with 
a PsychoPy Coder experiment. The experiment connects to the eye-tracker, presents a visual
stimulus on the screen, and monitors the participant's gaze. The task terminates when the 
participant looks at the stimulus for a specified duration. 
"""

# --- Import relevant packages ---
from psychopy import visual, event, core  # Visual creates window and visual stimulus, event detects keyboard presses such as Escape,core provides PsychoPy's core experiment functionality
import psychopy.iohub as io # To communicate with the eye-tracker
from psychopy.tools.monitorunittools import convertToPix
from psychopy_eyetracker_pupil_labs.pupil_labs.stimuli import AprilTagFrameStim # For April Tags
import numpy as np

# --- Create a PsychoPy window ---
win = visual.Window(
    size= (1512, 982), fullscr=True, screen=0,
     winType='pyglet', allowGUI=False, allowStencil=True,
     monitor='testMonitor', color=[0,0,0], colorSpace='rgb',
     backgroundImage='', backgroundFit='none',
     blendMode='avg', useFBO=True,
     units='pix',
)

# --- Setup ---
ioConfig = {}

ioConfig['eyetracker.hw.pupil_labs.neon.EyeTracker'] = {
    'name': 'eyetracker',
    'runtime_settings': {
        'companion_address': '192.168.1.96',
        'companion_port': '8080',
    },
}

ioServer = None
eyetracker = None
recording_started = False


# Connect to eyetracker
ioServer = io.launchHubServer(window=win, **ioConfig)
eyetracker = ioServer.getDevice('eyetracker')

#--- create square stimulus ---
square = visual.Rect(
    win=win,
    name='target_square',
    width=200,
    height=200,
    pos=(0, 0),
    fillColor='white',
    lineColor='white'
)

# --- create gaze detection ROI ---
roi = visual.ROI(
    win,
    name='square_roi',
    device=eyetracker,
    debug=False,
    shape='rectangle',
    pos=(0, 0),
    size=(200, 200),
    anchor='center'
)

#--- create the AprilTag frame---
tagFrame = AprilTagFrameStim(
    win=win,
    name='tag_frame',
    units='norm',
    pos=(0, 0),
    size=[2, 2],
    anchor='center',
    h_count=4,
    v_count=3,
    marker_size=0.125,
    marker_units='height',
    contrast=1.0
)

#--- register the screen surface --- 
win_size_pix = convertToPix(
    np.array([2, 2]),
    [0, 0],
    'norm',
    win
)

eyetracker.register_surface(tagFrame.marker_verts, win_size_pix)

# ---start recording ---
eyetracker.setRecordingState(True)

# ---draw stimulus on screen and end when participant looks at it ---
gaze_duration = 0.5 # seconds the participant must look 
look_start = None

while True:
    # Press Escape to exit.
    if 'escape' in event.getKeys(keyList=['escape']):
        break

    # Draw the AprilTag markers and square.
    tagFrame.draw()
    square.draw()
    win.flip()

    # Check whether gaze is inside the square.
    if roi.isLookedIn:
         current_time = core.getTime()
         
         if look_start is None:
            look_start = current_time
         elif current_time - look_start >= gaze_duration:
            break
         else:
            look_start = None

# Stop eye-tracking recording and end the experiment
eyetracker.setRecordingState(False)
ioServer.quit()
win.close()
core.quit()