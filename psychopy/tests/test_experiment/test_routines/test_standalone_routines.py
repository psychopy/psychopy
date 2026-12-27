import ast

import pytest
from pathlib import Path

from psychopy import experiment
from psychopy.experiment.routines._base import BaseStandaloneRoutine


@pytest.mark.stdroutines
class TestStandaloneRoutines:
    @classmethod
    def setup_class(cls):
        cls.routines = experiment.getAllStandaloneRoutines()
        # Make basic experiments with one of each standalone routine
        cls.expPy = experiment.Experiment()
        cls.expJS = experiment.Experiment()

    def setup_method(self):
        """This setup is done for each test individually
        """
        pass

    def teardown_method(self):
        pass

    def test_writing(self):
        # Test both python and JS
        for target, exp in {"PsychoPy": self.expPy, "PsychoJS": self.expJS}.items():
            for name, routine in self.routines.items():
                rt = routine(exp)
                exp.addStandaloneRoutine(name, rt)
                exp.flow.addRoutine(rt, 0)
            # Compile
            exp.writeScript(target=target)
            # Remove routines
            for name, routine in exp.routines.copy().items():
                exp.flow.removeComponent(routine)
                del exp.routines[name]

    def test_save_data_and_end_code_hooks(self):
        saveMarker = "custom_save_data_hook(thisExp)"
        endMarker = "custom_end_experiment_hook(thisExp, win)"

        class HookedRoutine(BaseStandaloneRoutine):
            targets = ["PsychoPy"]

            def writeSaveDataCode(self, buff):
                buff.writeIndentedLines(f"{saveMarker}\n")

            def writeEndCode(self, buff):
                buff.writeIndentedLines(f"{endMarker}\n")

        class NonPythonHookedRoutine(HookedRoutine):
            targets = ["PsychoJS"]

        def getFunctionSources(script):
            tree = ast.parse(script)
            return {
                node.name: ast.get_source_segment(script, node)
                for node in tree.body
                if isinstance(node, ast.FunctionDef)
            }

        # Enabled routine repeated in flow injects each hook once in its target function
        exp = experiment.Experiment()
        rt = HookedRoutine(exp, name="hooked")
        exp.addStandaloneRoutine(rt.name, rt)
        exp.flow.addRoutine(rt, 0)
        exp.flow.addRoutine(rt, 1)
        script = exp.writeScript(target="PsychoPy")
        funcs = getFunctionSources(script)

        assert funcs["saveData"].count(saveMarker) == 1
        assert funcs["saveData"].index("thisExp.saveAsPickle(filename)") < funcs["saveData"].index(saveMarker)
        assert endMarker not in funcs["saveData"]

        assert funcs["endExperiment"].count(endMarker) == 1
        assert funcs["endExperiment"].index("saveData(thisExp)") < funcs["endExperiment"].index(endMarker)
        assert saveMarker not in funcs["endExperiment"]

        assert saveMarker not in funcs["run"]
        assert endMarker not in funcs["run"]
        assert saveMarker not in funcs["quit"]
        assert endMarker not in funcs["quit"]

        # Disabled routine injects neither hook
        rt.params["disabled"].val = True
        disabledScript = exp.writeScript(target="PsychoPy")
        assert saveMarker not in disabledScript
        assert endMarker not in disabledScript

        # Routine without PsychoPy target injects neither hook
        expNonPy = experiment.Experiment()
        rtNonPy = NonPythonHookedRoutine(expNonPy, name="nonPyHooked")
        expNonPy.addStandaloneRoutine(rtNonPy.name, rtNonPy)
        expNonPy.flow.addRoutine(rtNonPy, 0)
        nonPyScript = expNonPy.writeScript(target="PsychoPy")
        assert saveMarker not in nonPyScript
        assert endMarker not in nonPyScript

        # Routine not in flow injects neither hook
        expUnused = experiment.Experiment()
        rtUnused = HookedRoutine(expUnused, name="unused")
        expUnused.addStandaloneRoutine(rtUnused.name, rtUnused)
        unusedScript = expUnused.writeScript(target="PsychoPy")
        assert saveMarker not in unusedScript
        assert endMarker not in unusedScript
