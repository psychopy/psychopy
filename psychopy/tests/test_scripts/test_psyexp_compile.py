"""Regression tests for psyexpCompile executable path handling (Issue #4451)."""

from types import SimpleNamespace

from psychopy.scripts import psyexpCompile


class _DummyProc:
    """Stub subprocess.Popen instance returning exit code 0."""

    returncode = 0

    def communicate(self):
        return ("", "")


def test_generate_script_preserves_spaces_in_executable_path(tmp_path, monkeypatch):
    """Verify generateScript passes sys.executable unescaped to Popen when the application path
    contains spaces (such as '/Applications/PsychoPy 3.app/Contents/MacOS/python' on macOS)."""
    legacy_psyexp = tmp_path / "task_legacy.psyexp"
    legacy_psyexp.write_text("<PsychoPy2experiment/>", encoding="utf-8")
    out_js = tmp_path / "task.js"

    fake_exec = "/Applications/PsychoPy 3.app/Contents/MacOS/python"
    captured = {}

    def fake_popen(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return _DummyProc()

    monkeypatch.setattr(psyexpCompile.sys, "platform", "darwin")
    monkeypatch.setattr(psyexpCompile.sys, "executable", fake_exec)
    monkeypatch.setattr(psyexpCompile, "Popen", fake_popen)

    fake_exp = SimpleNamespace(
        settings=SimpleNamespace(params={"Use version": SimpleNamespace(val="2021.2.3")}),
        legacyFilename=legacy_psyexp,
        filename=str(legacy_psyexp),
    )

    result = psyexpCompile.generateScript(exp=fake_exp, outfile=out_js, target="PsychoJS")
    assert result == out_js
    assert captured["cmd"][0] == fake_exec
    assert r"\ " not in captured["cmd"][0]
    assert captured["cmd"] == [
        fake_exec,
        "-m",
        "psychopy.scripts.psyexpCompile",
        str(legacy_psyexp),
        "-o",
        str(out_js),
        "-v",
        "2021.2.3",
    ]
