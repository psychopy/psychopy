from pathlib import Path

from psychopy.demos import coder


def test_testSoundLatency_removed_from_builtin_demos():
    """Verify testSoundLatency.py was removed after migration to psychopy-labjack."""
    demos = coder.listDemos()
    hardware_demos = demos.get("hardware", {})
    assert "testSoundLatency" not in hardware_demos

    old_demo = Path(coder.__file__).parent / "hardware" / "testSoundLatency.py"
    assert not old_demo.exists()


def test_soundStimuli_no_stale_testSoundLatency_reference():
    """Verify soundStimuli.py no longer points to the removed hardware demo path."""
    sound_stimuli = Path(coder.__file__).parent / "stimuli" / "soundStimuli.py"
    content = sound_stimuli.read_text(encoding="utf-8")
    assert "hardware > testSoundLatency.py" not in content
    assert "psychopy-labjack" in content


def test_plugin_coder_demos_discoverable(tmp_path):
    """Verify PluginDemos subclasses remain discoverable via listDemos()."""
    plugin_demo = tmp_path / "testSoundLatency.py"
    plugin_demo.write_text("# dummy plugin demo\n", encoding="utf-8")

    plugin_label = "__test_labjack_plugin__"
    try:
        class _DummyLabjackDemos(coder.PluginDemos):
            label = plugin_label
            demos = coder.scanFolder(tmp_path)

        demos = coder.listDemos()
        assert plugin_label in demos
        assert demos[plugin_label] == {"testSoundLatency": str(plugin_demo.absolute())}
    finally:
        coder.PluginDemos.demos.pop(plugin_label, None)
