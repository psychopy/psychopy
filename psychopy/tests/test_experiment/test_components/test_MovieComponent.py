import pytest

from psychopy import experiment
from psychopy.experiment.components.movie import MovieComponent


def _compileMovieExperiment(updates='constant', **params):
    """Compile an experiment with one Routine holding one Movie Component,
    made with the params given and its movie file set to update as given, to
    a Python script."""
    exp = experiment.Experiment()
    exp.name = "TestMovieComponentExp"
    rt = exp.addRoutine(routineName='trial')
    exp.flow.addRoutine(rt, 0)
    comp = MovieComponent(
        exp=exp, parentName='trial', name='movie', movie='movie.mp4',
        **params)
    comp.params['movie'].updates = updates
    rt.append(comp)

    return comp, exp.writeScript(target="PsychoPy")


class TestMovieComponent:

    def test_defaultBackendIsPyAV(self):
        """New Movie Components play their movie with PyAV, the one decoder
        library sure to be installed (`ffpyplayer` has no wheels for newer
        Python versions)."""
        comp, script = _compileMovieExperiment()

        assert comp.params['backend'].val == 'pyav'
        assert 'pyav' in comp.params['backend'].allowedVals
        assert "movieLib='pyav'" in script

    @pytest.mark.parametrize('updates', ['constant', 'set every repeat'])
    @pytest.mark.parametrize('backend', ['pyav', 'ffpyplayer', 'opencv', 'vlc'])
    def test_backendCompilesToMovieStim(self, backend, updates):
        """Each backend `MovieStim` supports compiles to a `MovieStim` using
        it, rather than to one of the movie classes which have since moved
        out to the `psychopy-legacy` plugin, or to one using another
        backend."""
        _, script = _compileMovieExperiment(updates=updates, backend=backend)

        assert "MovieStim2" not in script
        assert "MovieStim3" not in script
        assert "VlcMovieStim" not in script
        assert "movie = visual.MovieStim(" in script
        assert "movieLib='{}'".format(backend) in script
        assert "movie.play()" in script
        compile(script, 'TestMovieComponentExp.py', 'exec')
        if updates == 'set every repeat':
            # one stimulus, given the movie for each repeat as it starts
            assert script.count("visual.MovieStim(") == 1
            assert "movie.setMovie(" in script

    @pytest.mark.parametrize(
        'backend,stim_cls',
        [('moviepy', 'MovieStim3'), ('avbin', 'MovieStim')],
    )
    def test_legacyBackendSetEveryRepeatDefinesMovieBeforeUse(
        self, backend, stim_cls
    ):
        """Legacy backends recreate the stimulus on each repeat and must still
        bind the component name before `Routine(..., components=[...])` and
        before any other 'set every repeat' parameter updates."""
        exp = experiment.Experiment()
        exp.name = "TestLegacyMovieExp"
        rt = exp.addRoutine(routineName='trial')
        exp.flow.addRoutine(rt, 0)
        comp = MovieComponent(
            exp=exp, parentName='trial', name='movie', movie='movie.mp4',
            backend=backend)
        comp.params['movie'].updates = 'set every repeat'
        comp.params['pos'].updates = 'set every repeat'
        rt.append(comp)

        script = exp.writeScript(target="PsychoPy")
        compile(script, 'TestLegacyMovieExp.py', 'exec')

        assert "movie.setMovie(" not in script
        assert "VlcMovieStim" not in script

        init_idx = script.index(
            '# --- Initialize components for Routine "trial" ---'
        )
        prepare_idx = script.index(
            '# --- Prepare to start Routine "trial" ---'
        )
        comp_list_idx = script.index('components=[movie]')
        update_idx = script.index(
            '# update component parameters for each repeat'
        )
        create_idx = script.index(f"movie = visual.{stim_cls}(")
        replace_idx = script.index('trial.components[0] = movie')
        set_pos_idx = script.index('movie.setPos(')
        loop_idx = script.index('for thisComponent in trial.components:')

        assert init_idx < script.index('movie = None') < prepare_idx
        assert prepare_idx < comp_list_idx < update_idx
        assert update_idx < create_idx < replace_idx < set_pos_idx < loop_idx

    def test_hardwareDecodingOffByDefault(self):
        """Movies are decoded in software unless asked otherwise, and scripts
        are then written as they were before the option existed."""
        comp, script = _compileMovieExperiment()

        assert comp.params['hardwareDecoding'].val is False
        assert 'hardwareDecoding' not in script

    @pytest.mark.parametrize('value', [True, 'True'])
    def test_hardwareDecodingCompiles(self, value):
        """Asking for hardware decoding (as set in Builder, or loaded from an
        experiment file as text) is passed on to `MovieStim`, in a script
        which compiles."""
        _, script = _compileMovieExperiment(hardwareDecoding=value)

        assert "hardwareDecoding=True" in script
        compile(script, 'TestMovieComponentExp.py', 'exec')

    @pytest.mark.parametrize('value', [False, 'False'])
    def test_hardwareDecodingOff(self, value):
        """Hardware decoding turned off, including as text from an experiment
        file, leaves it out."""
        _, script = _compileMovieExperiment(hardwareDecoding=value)

        assert 'hardwareDecoding' not in script

    def test_hardwareDecodingOnlyWithPyAV(self):
        """Hardware decoding is only shown for, and passed on with, the PyAV
        backend, the only one which does it."""
        comp, script = _compileMovieExperiment(
            backend='opencv', hardwareDecoding=True)

        assert 'hardwareDecoding' not in script
        assert {"dependsOn": "backend", "condition": "in ['pyav']",
                "param": "hardwareDecoding", "true": "show",
                "false": "hide"} in comp.depends

    def test_hardwareDecodingBackendsMatchReaders(self):
        """The backends the option is shown for are those whose readers
        decode with hardware (which the component doesn't import, see
        `HARDWARE_DECODING_BACKENDS`)."""
        from psychopy.experiment.components import movie
        from psychopy.visual import movies

        assert list(movie.HARDWARE_DECODING_BACKENDS) == \
            movies.hardwareDecodingBackends()

    def test_hardwareDecodingSavedAndLoaded(self, tmp_path):
        """The setting is kept in the experiment file, and experiments saved
        before it existed load with it off."""
        comp, _ = _compileMovieExperiment(hardwareDecoding=True)
        path = tmp_path / 'withSetting.psyexp'
        comp.exp.saveToXML(str(path))

        exp = experiment.Experiment()
        exp.loadFromXML(str(path))
        loaded = exp.routines['trial'].getComponentFromName('movie')
        assert loaded.params['hardwareDecoding']
        assert "hardwareDecoding=True" in exp.writeScript(target="PsychoPy")

        # as written before the setting existed
        text = path.read_text(encoding='utf-8')
        at = text.index('name="hardwareDecoding"')
        start = text.rindex('<Param', 0, at)
        end = text.index('/>', at) + 2
        path.write_text(text[:start] + text[end:], encoding='utf-8')
        assert 'hardwareDecoding' not in path.read_text(encoding='utf-8')
        exp = experiment.Experiment()
        exp.loadFromXML(str(path))
        loaded = exp.routines['trial'].getComponentFromName('movie')
        assert not loaded.params['hardwareDecoding']
        assert 'hardwareDecoding' not in exp.writeScript(target="PsychoPy")

    def test_extractAudioTrackOffByDefault(self):
        """Movie audio is streamed unless asked otherwise, and scripts are
        then written as they were before the option existed."""
        comp, script = _compileMovieExperiment()

        assert comp.params['extractAudioTrack'].val is False
        assert 'extractAudioTrack' not in script

    @pytest.mark.parametrize('backend', ['pyav', 'opencv'])
    @pytest.mark.parametrize('value', [True, 'True'])
    def test_extractAudioTrackCompiles(self, backend, value):
        """Asking to extract the audio track (as set in Builder, or loaded
        from an experiment file as text) is passed on to `MovieStim` for the
        backends whose audio PsychoPy plays, in a script which compiles."""
        _, script = _compileMovieExperiment(
            backend=backend, extractAudioTrack=value)

        assert "extractAudioTrack=True" in script
        compile(script, 'TestMovieComponentExp.py', 'exec')

    @pytest.mark.parametrize('value', [False, 'False'])
    def test_extractAudioTrackOff(self, value):
        """Extracting the audio track turned off, including as text from an
        experiment file, leaves it out."""
        _, script = _compileMovieExperiment(extractAudioTrack=value)

        assert 'extractAudioTrack' not in script

    def test_extractAudioTrackOnlyWithOwnAudio(self):
        """The option is only shown for, and passed on with, the backends
        whose audio PsychoPy plays itself, rather than the decoder."""
        comp, script = _compileMovieExperiment(
            backend='ffpyplayer', extractAudioTrack=True)

        assert 'extractAudioTrack' not in script
        assert {"dependsOn": "backend",
                "condition": "in ['pyav', 'opencv']",
                "param": "extractAudioTrack", "true": "show",
                "false": "hide"} in comp.depends

    def test_extractAudioTrackOnlyWithAudio(self):
        """The option is disabled, and not passed on, with no audio."""
        comp, script = _compileMovieExperiment(
            noAudio=True, extractAudioTrack=True)

        assert 'extractAudioTrack' not in script
        assert {"dependsOn": "No audio", "condition": "==False",
                "param": "extractAudioTrack", "true": "enable",
                "false": "disable"} in comp.depends

    def test_extractAudioTrackBackendsPlayOwnAudio(self):
        """The backends the option is shown for are those `MovieStim` plays
        the audio of itself (which the component doesn't import, see
        `AUDIO_TRACK_BACKENDS`)."""
        from psychopy.experiment.components import movie
        from psychopy.visual import movies

        for backend in movie.AUDIO_TRACK_BACKENDS:
            assert backend in movies.SUPPORTED_VIDEO_LIBS
        # the others play the audio themselves
        for backend in ('ffpyplayer', 'vlc'):
            assert backend not in movie.AUDIO_TRACK_BACKENDS

    def test_extractAudioTrackSavedAndLoaded(self, tmp_path):
        """The setting is kept in the experiment file, and experiments saved
        before it existed load with it off."""
        comp, _ = _compileMovieExperiment(extractAudioTrack=True)
        path = tmp_path / 'withSetting.psyexp'
        comp.exp.saveToXML(str(path))

        exp = experiment.Experiment()
        exp.loadFromXML(str(path))
        loaded = exp.routines['trial'].getComponentFromName('movie')
        assert loaded.params['extractAudioTrack']
        assert "extractAudioTrack=True" in exp.writeScript(target="PsychoPy")

        # as written before the setting existed
        text = path.read_text(encoding='utf-8')
        at = text.index('name="extractAudioTrack"')
        start = text.rindex('<Param', 0, at)
        end = text.index('/>', at) + 2
        path.write_text(text[:start] + text[end:], encoding='utf-8')
        exp = experiment.Experiment()
        exp.loadFromXML(str(path))
        loaded = exp.routines['trial'].getComponentFromName('movie')
        assert not loaded.params['extractAudioTrack']
        assert 'extractAudioTrack' not in exp.writeScript(target="PsychoPy")
