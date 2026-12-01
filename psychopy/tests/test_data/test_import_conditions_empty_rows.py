"""Regression tests for empty-row filtering in data.importConditions (Issue #4552)."""

import openpyxl

from psychopy import data


def test_import_conditions_ignores_empty_rows(tmp_path, monkeypatch):
    """Verify trailing and blank Excel and CSV rows whose cells are all None are excluded
    while partially populated rows and falsy values (such as 0) are preserved."""
    xlsx_path = tmp_path / "chooseRule.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["condition_file", "weight"])
    ws.append(["shape.xlsx", 1])
    ws.append(["colour.xlsx", None])
    ws.append([None, None])
    ws.append([None, None])
    ws.append(["number.xlsx", 0])
    for _ in range(10):
        ws.append([None, None])
    wb.save(xlsx_path)

    expected = [
        {"condition_file": "shape.xlsx", "weight": 1},
        {"condition_file": "colour.xlsx", "weight": None},
        {"condition_file": "number.xlsx", "weight": 0},
    ]

    # Exercise openpyxl fallback reader
    monkeypatch.setattr(data.utils, "haveXlrd", False)
    conds_openpyxl = data.importConditions(str(xlsx_path))
    assert [dict(row) for row in conds_openpyxl] == expected

    # Exercise pandas reader
    monkeypatch.setattr(data.utils, "haveXlrd", True)
    conds_pandas = data.importConditions(str(xlsx_path))
    assert [dict(row) for row in conds_pandas] == expected

    # Exercise CSV reader with blank lines
    csv_path = tmp_path / "chooseRule.csv"
    csv_path.write_text(
        "condition_file,weight\nshape.xlsx,1\ncolour.xlsx,\n,\nnumber.xlsx,0\n,\n",
        encoding="utf-8",
    )
    conds_csv = data.importConditions(str(csv_path))
    assert [dict(row) for row in conds_csv] == expected
