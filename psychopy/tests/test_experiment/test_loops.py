import codecs
import shutil
import sys
from pathlib import Path
from tempfile import mkdtemp

import numpy as np
import pandas as pd
import pytest

from ..utils import TESTS_DATA_PATH
from psychopy import experiment, core, logging

from psychopy import prefs, core
prefs.hardware['audioLib'] = ['ptb', 'sounddevice']


@pytest.mark.parametrize("target", ["PsychoPy", "PsychoJS"])
@pytest.mark.parametrize("stair_type", ["simple", "QUEST", "questplus"])
def test_multistair_compiles_with_selected_conditions_file(tmp_path, target, stair_type):
    exp = experiment.Experiment()
    exp.filename = str(tmp_path / "staircase.psyexp")
    exp.addRoutine("trial")
    exp.flow.addRoutine(exp.routines["trial"], 0)
    loop = experiment.loops.MultiStairHandler(exp=exp, name="stairs", stairType=stair_type)
    for kind in ("simple", "QUEST", "questplus"):
        path = tmp_path / f"{kind}.csv"
        path.write_text("label,startVal\nlow,0.5\nhigh,0.8\n", encoding="utf-8")
        loop.params[f"conditionsFile_{kind}"].val = path.name
    exp.flow.addLoop(loop, startPos=0, endPos=1)

    script = exp.writeScript(target=target)

    assert any(
        f"{stair_type}.csv" in line and ".importConditions(" in line
        for line in script.splitlines()
    )
    if target == "PsychoPy":
        compile(script, exp.filename, "exec")
    else:
        for kind in ("simple", "QUEST", "questplus"):
            assert (f"{kind}.csv" in script) == (kind == stair_type)


@pytest.mark.parametrize("param_name", ["conditionsFile_QUEST", "conditionsFile"])
def test_multistair_restores_conditions_file_from_xml(tmp_path, monkeypatch, param_name):
    monkeypatch.chdir(tmp_path)
    conditions = tmp_path / "saved-conditions.csv"
    conditions.write_text("label,startVal,trialFeature\nlow,0.5,1\n", encoding="utf-8")
    exp = experiment.Experiment()
    exp.addRoutine("trial")
    exp.flow.addRoutine(exp.routines["trial"], 0)
    loop = experiment.loops.MultiStairHandler(exp=exp, name="stairs", stairType="QUEST")
    if param_name == "conditionsFile":
        loop.params[param_name] = experiment.Param(conditions.name, valType="file")
    else:
        loop.params[param_name].val = conditions.name
    exp.flow.addLoop(loop, startPos=0, endPos=1)

    filename = exp.saveToXML(tmp_path / "saved.psyexp")
    restored = experiment.Experiment()
    restored.loadFromXML(filename)

    assert "trialFeature" in restored.namespace.user
    for target in ("PsychoPy", "PsychoJS"):
        script = restored.writeScript(target=target)
        assert any(
            conditions.name in line and ".importConditions(" in line
            for line in script.splitlines()
        )


class TestLoops:
    @classmethod
    def setup_class(cls):
        """
        Load and run various experiments just once and use the objects / output in later tests
        """
        # Setup temporary dir
        try:
            cls.tempDir = mkdtemp(dir=Path(__file__).root, prefix='psychopy-tests-loops')
        except (PermissionError, OSError):
            # can't write to root on Linux
            cls.tempDir = mkdtemp(prefix='psychopy-tests-loops')
        # List of filenames for experiments to run
        filenames = [
            'testLoopsBlocks',
            'testStaircase',
            'test_current_loop_attr'
        ]
        # Run each experiment to get data
        cls.cases = {}
        for filename in filenames:
            # Copy file to temp dir so it's in the same folder as we want data to output to
            ogExpFile = Path(TESTS_DATA_PATH) / "test_loops" / f"{filename}.psyexp"
            expFile = Path(cls.tempDir) / f"{filename}.psyexp"
            shutil.copy(ogExpFile, expFile)
            # Load experiment from file
            exp = experiment.Experiment()
            exp.loadFromXML(expFile)
            # Change data file output to temp dir
            datafile = (Path(cls.tempDir) / "data" / f"{filename}.csv")
            exp.settings.params['Data filename'].val = f"'data' + os.sep + '{filename}'"
            # Write scripts
            pyScript = exp.writeScript(target="PsychoPy")
            # jsScript = exp.writeScript(target="PsychoJS")  # disabled until all loops work in JS
            # Save Python script to temp dir
            pyScriptFile = Path(cls.tempDir) / f"{filename}.py"
            with codecs.open(str(pyScriptFile), 'w', 'utf-8-sig') as f:
                f.write(pyScript)

            # Run Python script to generate data file
            stdout, stderr = core.shellCall([sys.executable, str(pyScriptFile)], stderr=True)
            # print stdout so the test suite can see it
            print(stdout)
            # log any errors so the test suite can see them
            if stderr:
                logging.error(stderr)
            # error if data didn't save
            if not datafile.is_file():
                raise RuntimeError("Data file wasn't saved. PsychoPy StdErr below:\n" + stderr)
            # Load data file
            data = pd.read_csv(str(datafile)).values.tolist()

            # Store
            cls.cases[filename] = {
                'exp': exp,
                'pyScript': pyScript,
                # 'jsScript': jsScript,  # disabled until all loops work in JS
                'data': data,
                'stdout': stdout,
                'stderr': stderr,
            }
    
    def teardown_class(cls):
        # delete temp folder
        shutil.rmtree(cls.tempDir)

    def test_output_length(self):
        """
        Check that experiments with loops produce data of the correct length
        """
        # Define desired length for each case
        answers = {
            'testLoopsBlocks': 8,  # because 4 'blocks' with 2 trials each (3 stims per trial)
            'testStaircase': 6,  # 5 reps + row for start time of final run
        }
        # Test each case
        for filename, case in self.cases.items():
            if filename in answers:
                assert len(case['data']) == answers[filename], (
                    f"Expected array {answers[filename]} long, received:\n"
                    f"{case['data']}"
                )

    def test_current_loop_attr(self):
        assert "___FAILURE___" not in self.cases['test_current_loop_attr']['stderr'], (
            self.cases['test_current_loop_attr']['stderr']
        )
