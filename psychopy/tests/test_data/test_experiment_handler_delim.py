# -*- coding: utf-8 -*-
"""Tests for ExperimentHandler default delimiter handling and Builder codegen."""

from pathlib import Path
import re

import pytest

from psychopy import data, experiment


def _make_handler(tmp_path, name='delim_test', **kwargs):
    exp = data.ExperimentHandler(
        name=name,
        savePickle=False,
        saveWideText=True,
        dataFileName=str(tmp_path / name),
        **kwargs,
    )
    exp.addData('stim', 'A')
    exp.addData('rt', 0.42)
    exp.nextEntry()
    return exp


class TestExperimentHandlerDelim:
    def test_save_uses_configured_semicolon_delim(self, tmp_path):
        exp = _make_handler(tmp_path, name='save_semi', delim='semicolon')
        saved = exp.save()
        exp.abort()

        assert len(saved) == 1
        out_path = Path(saved[0])
        assert out_path.suffix == '.csv'
        lines = out_path.read_text(encoding='utf-8-sig').splitlines()
        assert lines[0] == 'thisRow.t;notes;stim;rt'
        assert lines[1] == ';;A;0.42'

    def test_close_fallback_save_uses_configured_delim(self, tmp_path):
        exp = _make_handler(tmp_path, name='close_semi', delim='semicolon')
        exp.close()

        out_path = tmp_path / 'close_semi.csv'
        assert out_path.exists()
        lines = out_path.read_text(encoding='utf-8-sig').splitlines()
        assert lines[0] == 'thisRow.t;notes;stim;rt'
        assert lines[1] == ';;A;0.42'

    def test_save_as_wide_text_defaults_to_handler_delim_and_allows_override(self, tmp_path):
        exp = _make_handler(tmp_path, name='override_test', delim='semicolon')
        try:
            default_path = tmp_path / 'from_handler.csv'
            exp.saveAsWideText(str(default_path))
            lines = default_path.read_text(encoding='utf-8-sig').splitlines()
            assert lines[0] == 'thisRow.t;notes;stim;rt'
            assert lines[1] == ';;A;0.42'

            comma_path = tmp_path / 'explicit_comma.csv'
            exp.saveAsWideText(str(comma_path), delim='comma')
            comma_lines = comma_path.read_text(encoding='utf-8-sig').splitlines()
            assert comma_lines[0] == 'thisRow.t,notes,stim,rt'
            assert comma_lines[1] == ',,A,0.42'

            auto_path = tmp_path / 'explicit_auto.csv'
            exp.saveAsWideText(str(auto_path), delim='auto')
            auto_lines = auto_path.read_text(encoding='utf-8-sig').splitlines()
            assert auto_lines[0] == 'thisRow.t,notes,stim,rt'
            assert auto_lines[1] == ',,A,0.42'
        finally:
            exp.abort()

    def test_default_auto_delim_uses_comma_for_csv_and_tab_for_tsv(self, tmp_path):
        exp = data.ExperimentHandler(savePickle=False, saveWideText=False)
        try:
            assert exp.delim == 'auto'
            exp.addData('stim', 'B')
            exp.addData('rt', 0.55)
            exp.nextEntry()

            csv_path = tmp_path / 'default_auto.csv'
            exp.saveAsWideText(str(csv_path))
            csv_lines = csv_path.read_text(encoding='utf-8-sig').splitlines()
            assert csv_lines[0] == 'thisRow.t,notes,stim,rt'
            assert csv_lines[1] == ',,B,0.55'

            tsv_path = tmp_path / 'default_auto.tsv'
            exp.saveAsWideText(str(tsv_path))
            tsv_lines = tsv_path.read_text(encoding='utf-8-sig').splitlines()
            assert tsv_lines[0] == 'thisRow.t\tnotes\tstim\trt'
            assert tsv_lines[1] == '\t\tB\t0.55'
        finally:
            exp.abort()

    def test_legacy_instance_without_delim_attr_defaults_to_auto(self, tmp_path):
        exp = _make_handler(tmp_path, name='legacy_no_delim')
        try:
            if 'delim' in exp.__dict__:
                del exp.__dict__['delim']
            out_path = tmp_path / 'legacy.csv'
            exp.saveAsWideText(str(out_path))
            lines = out_path.read_text(encoding='utf-8-sig').splitlines()
            assert lines[0] == 'thisRow.t,notes,stim,rt'
        finally:
            exp.abort()

    @pytest.mark.parametrize('delim', ['auto', 'comma', 'semicolon', 'tab'])
    def test_settings_component_passes_delim_to_experiment_handler(self, delim):
        exp = experiment.Experiment()
        exp.settings.params['Data file delimiter'].val = delim
        script = exp.writeScript(target='PsychoPy')

        compile(script, 'test_delim_exp.py', 'exec')
        match = re.search(
            r'thisExp = data\.ExperimentHandler\((.*?)\n\s*\)',
            script,
            re.DOTALL,
        )
        assert match is not None
        assert f"delim='{delim}'" in match.group(1)
