"""Tests for StairHandler and MultiStairHandler saveAsText with extraInfo (issue #2832)."""

from psychopy import data


def test_stairhandler_save_as_text_with_extrainfo(tmp_path):
    """StairHandler.saveAsText writes reversalIntensities and extraInfo without TypeError."""
    info = {
        "observer": "sub01",
        "highGamma": 3.0,
        "lowGamma": 0.8,
        "nTrials": 4,
    }
    stair = data.StairHandler(
        startVal=info["highGamma"],
        nTrials=info["nTrials"],
        stepSizes=[0.5, 0.1],
        stepType="lin",
        nUp=1,
        nDown=1,
        extraInfo=info,
        autoLog=False,
    )
    for i, _val in enumerate(stair):
        stair.addResponse(i % 2)

    out_path = tmp_path / "gamma_hi.tsv"
    stair.saveAsText(str(out_path), fileCollisionMethod="overwrite")

    saved = out_path.read_text(encoding="utf-8-sig")
    assert "reversalIntensities=" in saved
    assert "intensities=" in saved
    assert "responses=" in saved
    assert "'observer':\n'sub01'" in saved
    assert "'highGamma':\n3.0" in saved


def test_multistair_save_as_text_with_extrainfo(tmp_path):
    """MultiStairHandler.saveAsText exports extraInfo cleanly for each condition."""
    conditions = [
        {
            "label": "lo",
            "startVal": 0.8,
            "nReversals": 1,
            "extraInfo": {"observer": "p1"},
        },
        {
            "label": "hi",
            "startVal": 3.0,
            "nReversals": 1,
            "extraInfo": {"observer": "p1"},
        },
    ]
    stairs = data.MultiStairHandler(
        stairType="simple",
        method="sequential",
        conditions=conditions,
        nTrials=3,
        autoLog=False,
    )
    for i, (_intensity, _cond) in enumerate(stairs):
        stairs.addResponse((i // 2) % 2)

    out_base = tmp_path / "multi_out"
    stairs.saveAsText(str(out_base), fileCollisionMethod="overwrite")

    lo_txt = (tmp_path / "multi_out_lo").read_text(encoding="utf-8-sig")
    hi_txt = (tmp_path / "multi_out_hi").read_text(encoding="utf-8-sig")
    assert "'observer':\n'p1'" in lo_txt
    assert "'observer':\n'p1'" in hi_txt
