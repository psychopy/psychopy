#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Regression tests for required field handling in psychopy.gui.qtgui.Dlg.

Covers required=True, asterisk (*) and |req pipe syntax in Dlg.addField,
automatic asterisk labeling, requiredMsg visibility, and validation before
showing the dialog (PsychoPy Discourse #46420).
"""

import pytest

from psychopy.gui import qtgui


@pytest.mark.needs_qt
class TestDlgRequiredFieldsQt:
    def test_required_kwarg_disables_ok_and_marks_label(self):
        dlg = qtgui.Dlg("test")
        f1 = dlg.addField("label1", required=True)
        f2 = dlg.addField("label2")

        assert f1.required is True
        assert f2.required is False
        assert dlg.inputFieldNames == ["label1*", "label2"]
        assert dlg.okBtn.isEnabled() is False
        assert dlg.requiredMsg.isHidden() is False
        assert dlg.validate() is False

        f1.setText("filled")
        assert dlg.validate() is True
        assert dlg.okBtn.isEnabled() is True

    def test_asterisk_and_pipe_req_syntax_in_add_field(self):
        dlg = qtgui.Dlg("test")
        f1 = dlg.addField("label1*")
        f2 = dlg.addField("label2|req")
        f3 = dlg.addField("label3")

        assert f1.required is True
        assert f2.required is True
        assert f3.required is False
        assert dlg.inputFieldNames == ["label1*", "label2*", "label3"]
        assert dlg.okBtn.isEnabled() is False
        assert dlg.requiredMsg.isHidden() is False

        f1.setText("a")
        assert dlg.validate() is False
        assert dlg.okBtn.isEnabled() is False

        f2.setText("b")
        assert dlg.validate() is True
        assert dlg.okBtn.isEnabled() is True

    def test_no_required_fields_hides_required_message(self):
        dlg = qtgui.Dlg("test")
        assert dlg.requiredMsg.isHidden() is True
        assert dlg.okBtn.isEnabled() is True

        dlg.addField("optional")
        assert dlg.requiredMsg.isHidden() is True
        assert dlg.okBtn.isEnabled() is True

    def test_required_with_initial_value_enables_ok_and_shows_message(self):
        dlg = qtgui.Dlg("test")
        f1 = dlg.addField("participant", initial="001", required=True)

        assert f1.required is True
        assert dlg.inputFieldNames == ["participant*"]
        assert dlg.okBtn.isEnabled() is True
        assert dlg.requiredMsg.isHidden() is False

    def test_escaped_asterisk_is_not_required(self):
        dlg = qtgui.Dlg("test")
        f1 = dlg.addField(r"note\*")

        assert f1.required is False
        assert dlg.okBtn.isEnabled() is True
        assert dlg.requiredMsg.isHidden() is True

    def test_fixed_field_with_asterisk_does_not_block_ok(self):
        dlg = qtgui.Dlg("test")
        f1 = dlg.addFixedField("version*", label="version*", initial="")

        assert f1.required is False
        assert dlg.okBtn.isEnabled() is True

    def test_exec_validates_before_displaying_dialog(self, monkeypatch):
        dlg = qtgui.Dlg("test", pos=(0, 0))
        f1 = dlg.addField("label1", required=True)
        # Simulate external mutation after addField and before show/exec_
        f1.setText("ready")
        assert dlg.okBtn.isEnabled() is False

        monkeypatch.setattr(qtgui.QtWidgets.QDialog, "show", lambda self: None)
        monkeypatch.setattr(qtgui.QtWidgets.QDialog, "exec", lambda self: 1)

        result = dlg.show()
        assert result == dlg.data
        assert dlg.okBtn.isEnabled() is True
