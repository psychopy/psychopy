"""Regression tests for MicrophoneComponent PsychoJS code generation (Issue #7777)."""

import re

from psychopy import experiment
from psychopy.experiment.components.microphone import MicrophoneComponent
from psychopy.experiment.exports import IndentingBuffer
from psychopy.experiment.loops import TrialHandler


class _MockPsychoJSMic:
    """Mirrors PsychoJS sound.Microphone status and MediaRecorder state transitions."""

    NOT_STARTED = "NOT_STARTED"
    STARTED = "STARTED"
    PAUSED = "PAUSED"
    FINISHED = "FINISHED"
    STOPPED = "STOPPED"

    def __init__(self):
        self.status = self.NOT_STARTED
        self.recorder_state = "inactive"

    def start(self):
        if self.recorder_state != "inactive":
            raise RuntimeError(
                f"InvalidStateError: The MediaRecorder's state is '{self.recorder_state}'."
            )
        self.recorder_state = "recording"
        self.status = self.STARTED

    def pause(self):
        if self.status == self.STARTED:
            if self.recorder_state != "recording":
                raise RuntimeError("Recorder not recording")
            self.recorder_state = "paused"
            self.status = self.PAUSED

    def stop(self):
        if self.status in (self.STARTED, self.PAUSED):
            self.recorder_state = "inactive"
            self.status = self.STOPPED


def _simulate_generated_js_statements(code_str, mic):
    """Execute the generated status assignments and mic method calls in emitted order."""
    token_re = re.compile(
        r"if\s*\(\s*mic\.status\s*===\s*PsychoJS\.Status\.(\w+)\s*\)\s*\{\s*"
        r"mic\.status\s*=\s*PsychoJS\.Status\.(\w+);\s*\}"
        r"|mic\.status\s*=\s*PsychoJS\.Status\.(\w+);"
        r"|(?:await\s+)?mic\.(start|pause|stop)\(\);"
    )
    for match in token_re.finditer(code_str):
        cond_status, target_status, assign_status, method_name = match.groups()
        if cond_status:
            if mic.status == getattr(mic, cond_status):
                mic.status = getattr(mic, target_status)
        elif assign_status:
            mic.status = getattr(mic, assign_status)
        elif method_name:
            getattr(mic, method_name)()


def test_microphone_js_stops_cleanly_across_loop_iterations():
    """Verify generated PsychoJS code pauses and stops MediaRecorder so loops can restart."""
    exp = experiment.Experiment()
    rt = experiment.routines.Routine(name="trial", exp=exp)
    exp.addRoutine("trial", rt)
    mic_comp = MicrophoneComponent(exp=exp, parentName="trial", name="mic", startVal=0.0, stopVal=1.0)
    rt.addComponent(mic_comp)
    exp.flow.addRoutine(rt, 0)
    exp.flow.addLoop(TrialHandler(exp=exp, name="trials", nReps=2), 0, 1)

    start_buff = IndentingBuffer(target="PsychoJS")
    mic_comp.writeStartCodeJS(start_buff)
    start_js = start_buff.getvalue()
    assert "\nmicRecFolder = filename + '_mic_recorded';\n" in start_js

    frame_buff = IndentingBuffer(target="PsychoJS")
    mic_comp.writeFrameCodeJS(frame_buff)
    frame_js = frame_buff.getvalue()

    end_buff = IndentingBuffer(target="PsychoJS")
    mic_comp.writeRoutineEndCodeJS(end_buff)
    end_js = end_buff.getvalue()

    # Extract start block and stop block from writeFrameCodeJS
    start_block, stop_block = frame_js.split("frameRemains =")

    mic = _MockPsychoJSMic()
    for _ in range(2):
        # RoutineBegin resets component status to NOT_STARTED
        mic.status = _MockPsychoJSMic.NOT_STARTED
        # Frame 0: mic starts
        _simulate_generated_js_statements(start_block, mic)
        assert mic.recorder_state == "recording"
        assert mic.status == _MockPsychoJSMic.STARTED

        # Stop frame: mic reaches stopVal
        _simulate_generated_js_statements(stop_block, mic)
        assert mic.recorder_state == "paused"
        assert mic.status == _MockPsychoJSMic.FINISHED

        # RoutineEnd: mic stops so next loop iteration starts from 'inactive'
        _simulate_generated_js_statements(end_js, mic)
        assert mic.recorder_state == "inactive"
        assert mic.status == _MockPsychoJSMic.STOPPED
