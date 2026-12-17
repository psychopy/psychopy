import io

import numpy as np
import pytest

from psychopy.contrib.quest import QuestObject


def _make_quest(**kwargs):
    params = dict(
        tGuess=0.0,
        tGuessSd=2.0,
        pThreshold=0.82,
        beta=3.5,
        delta=0.01,
        gamma=0.5,
        grain=0.01,
    )
    params.update(kwargs)
    return QuestObject(**params)


def test_pdf_at_uses_integer_index_and_clamps():
    """QuestObject.pdf_at should use integer division and clamp out-of-range thresholds."""
    q = _make_quest()

    # At tGuess the index lands at the center of the prior pdf (dim // 2).
    assert q.pdf_at(q.tGuess) == pytest.approx(q.pdf[q.dim // 2])
    # One grain step above tGuess lands at dim // 2 + 1.
    assert q.pdf_at(q.tGuess + q.grain) == pytest.approx(q.pdf[q.dim // 2 + 1])
    # Extreme values clamp to the ends of self.pdf rather than raising IndexError.
    assert q.pdf_at(-1e6) == pytest.approx(q.pdf[0])
    assert q.pdf_at(1e6) == pytest.approx(q.pdf[-1])


def test_beta_analysis_completes_without_index_error():
    """QuestObject.beta_analysis relies on pdf_at and should write a summary row."""
    q = _make_quest()
    for intensity, response in [(0.0, 1), (-0.5, 0), (0.2, 1), (-0.2, 1), (-0.4, 0)]:
        q.update(intensity, response)

    buf = io.StringIO()
    q.beta_analysis(stream=buf)
    lines = [line.strip() for line in buf.getvalue().splitlines() if line.strip()]
    assert len(lines) == 2
    assert "beta" in lines[0]
    # Second line should contain five numeric fields: logC, sd, beta, sd, gamma.
    fields = [float(tok) for tok in lines[1].split()]
    assert len(fields) == 5
    assert all(np.isfinite(fields))


def test_recompute_with_normalize_pdf_enabled():
    """recompute() should normalize periodically using the trial index, not array ii."""
    q = _make_quest()
    q.normalizePdf = True

    # Run 120 trials so both k == 0 and k == 100 normalization steps execute.
    for trial_idx in range(120):
        intensity = -0.5 + 0.01 * (trial_idx % 20)
        response = 1 if trial_idx % 3 != 0 else 0
        q.update(intensity, response)

    pdf_after_updates = q.pdf.copy()
    q.recompute()

    assert np.sum(q.pdf) == pytest.approx(1.0)
    assert np.allclose(q.pdf, pdf_after_updates)


def test_p_returns_clamped_probabilities_out_of_range():
    """QuestObject.p(x) should clamp to p2[0] and p2[-1], not intensities x2[0]/x2[-1]."""
    q = _make_quest()

    p_low = q.p(q.x2[0] - 10.0)
    p_high = q.p(q.x2[-1] + 10.0)
    p_thresh = q.p(0.0)

    assert p_low == pytest.approx(q.p2[0])
    assert p_high == pytest.approx(q.p2[-1])
    assert 0.0 <= p_low <= 1.0
    assert 0.0 <= p_high <= 1.0
    assert p_thresh == pytest.approx(q.pThreshold, abs=1e-3)


def test_update_rejects_response_equal_to_s2_rows():
    """update() should raise RuntimeError when response == s2.shape[0] (off-by-one)."""
    q = _make_quest()

    with pytest.raises(RuntimeError, match="out of range"):
        q.update(0.0, q.s2.shape[0])

    with pytest.raises(RuntimeError, match="out of range"):
        q.update(0.0, -1)

    assert q.intensity == []
    assert q.response == []


def test_update_clamps_exact_upper_ii_boundary():
    """update() should clamp and warn when ii[-1] == s2.shape[1] instead of raising IndexError."""
    q = _make_quest(tGuess=0.0, grain=0.01)

    # Choose intensity so ii[-1] lands exactly on self.s2.shape[1] (1001 for dim=500).
    boundary_intensity = q.tGuess - (q.dim // 2 + 1) * q.grain

    with pytest.warns(RuntimeWarning, match="out of range"):
        q.update(boundary_intensity, 1)

    pdf_after_update = q.pdf.copy()
    q.recompute()

    assert np.allclose(pdf_after_update, q.pdf)
    assert q.intensity == [boundary_intensity]
    assert q.response == [1]
