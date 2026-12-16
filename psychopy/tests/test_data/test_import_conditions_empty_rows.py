"""Regression tests for blank cells in condition files."""

from datetime import datetime

import openpyxl
import pytest

from psychopy import data


@pytest.mark.parametrize("have_xlrd", [False, True], ids=["openpyxl", "pandas"])
@pytest.mark.parametrize("styled_tail", [False, True], ids=["plain-tail", "styled-tail"])
def test_excel_conditions_preserve_interior_blank_rows(
    tmp_path, monkeypatch, have_xlrd, styled_tail
):
    path = tmp_path / "chooseRule.xlsx"
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(["condition_file", "weight"])
    sheet.append(["shape.xlsx", 1])
    sheet.append(["colour.xlsx", None])
    sheet.append([None, None])
    sheet.append(["number.xlsx", 0])
    sheet.append([None, None])
    if styled_tail:
        # Formatting an empty cell extends the worksheet past the last trial.
        sheet["A60"].number_format = "@"
    workbook.save(path)

    monkeypatch.setattr(data.utils, "haveXlrd", have_xlrd)
    assert data.importConditions(str(path)) == [
        {"condition_file": "shape.xlsx", "weight": 1},
        {"condition_file": "colour.xlsx", "weight": None},
        {"condition_file": None, "weight": None},
        {"condition_file": "number.xlsx", "weight": 0},
    ]


def test_csv_conditions_preserve_blank_records(tmp_path):
    path = tmp_path / "chooseRule.csv"
    path.write_text("condition_file,weight\nshape.xlsx,1\n,\nnumber.xlsx,0\n,\n", encoding="utf-8")

    assert data.importConditions(str(path)) == [
        {"condition_file": "shape.xlsx", "weight": 1},
        {"condition_file": None, "weight": None},
        {"condition_file": "number.xlsx", "weight": 0},
        {"condition_file": None, "weight": None},
    ]


def test_excel_conditions_handle_mixed_scalar_values(tmp_path, monkeypatch):
    path = tmp_path / "dates.xlsx"
    date = datetime(2025, 1, 15)
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(["trial", "date"])
    sheet.append([1, date])
    sheet.append([2, None])
    sheet.append([3, "today"])
    workbook.save(path)

    monkeypatch.setattr(data.utils, "haveXlrd", True)
    assert data.importConditions(str(path)) == [
        {"trial": 1, "date": date},
        {"trial": 2, "date": None},
        {"trial": 3, "date": "today"},
    ]
