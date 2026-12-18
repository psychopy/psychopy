import numpy as np
import pytest

import psychopy.tools.opengl as GL
from psychopy.visual.dot import DotStim


class _DummyWin:
    """Minimal headless window stub for testing DotStim."""

    def __init__(self, size=(800, 600), units='pix', use_legacy_gl=True):
        self.size = np.array(size)
        self.units = units
        self.colorSpace = 'rgb'
        self.color = [0, 0, 0]
        self.autoLog = False
        self.pixScaleFactor = 1.0
        self.useRetina = False
        self.monitor = None
        self.viewScale = None
        self.viewPos = None
        self.viewOri = 0.0
        self._isMainCurrent = True
        self.winType = 'pyglet'
        self.USE_LEGACY_GL = use_legacy_gl

    def setScale(self, units):
        pass


class _DummyElement:
    """Minimal element stub to exercise DotStim._drawLegacyGL without GL."""

    def __init__(self):
        self.depth = 0
        self.positions = []

    def setPos(self, pos):
        self.positions.append(np.array(pos, dtype=float))

    def draw(self):
        pass

    def setDepth(self, depth):
        self.depth = depth


def test_draw_legacy_gl_updates_dots_once(monkeypatch):
    np.random.seed(0)
    win = _DummyWin(units='pix', use_legacy_gl=True)
    elem = _DummyElement()
    stim = DotStim(
        win,
        units='pix',
        nDots=1,
        coherence=1.0,
        fieldPos=(0.0, 0.0),
        fieldSize=(400.0, 400.0),
        fieldShape='sqr',
        dotLife=-1,
        dir=0.0,
        speed=5.0,
        element=elem,
        autoLog=False,
    )

    monkeypatch.setattr(stim, '_selectWindow', lambda w: None)
    monkeypatch.setattr(GL, 'glPushMatrix', lambda: None)
    monkeypatch.setattr(GL, 'glPopMatrix', lambda: None)

    update_calls = 0
    real_update = stim._update_dotsXY

    def counted_update():
        nonlocal update_calls
        update_calls += 1
        return real_update()

    monkeypatch.setattr(stim, '_update_dotsXY', counted_update)

    # Place the single dot at the origin so one eastward step moves x to +5.
    stim._verticesBase[:] = [[0.0, 0.0]]
    stim.draw()

    assert update_calls == 1
    assert stim._verticesBase[0, 0] == pytest.approx(5.0)
    assert stim._verticesBase[0, 1] == pytest.approx(0.0)


@pytest.mark.parametrize(
    'n_dots, coherence, expected_signal',
    [
        (49, 1.0 / 49.0, 1),
        (22, 15.0 / 22.0, 15),
        (29, 1.0 / 29.0, 1),
        (10, 0.0, 0),
        (10, 1.0, 10),
    ],
)
def test_coherence_setter_avoids_float_truncation(n_dots, coherence, expected_signal):
    np.random.seed(1)
    win = _DummyWin(units='pix')
    stim = DotStim(
        win,
        units='pix',
        nDots=n_dots,
        coherence=coherence,
        fieldSize=(100.0, 100.0),
        autoLog=False,
    )
    assert int(stim._signalDots.sum()) == expected_signal
    assert stim.coherence == pytest.approx(expected_signal / n_dots)


def test_refresh_dots_normalizes_vertices_by_field_size():
    np.random.seed(2)
    win = _DummyWin(units='pix')
    stim = DotStim(
        win,
        units='pix',
        nDots=40,
        coherence=0.5,
        fieldPos=(0.0, 0.0),
        fieldSize=(200.0, 100.0),
        fieldShape='sqr',
        autoLog=False,
    )

    stim.refreshDots()

    expected_vertices = stim._verticesBase / stim.fieldSize
    assert np.allclose(stim.vertices, expected_vertices)
    assert np.all(np.abs(stim.vertices) <= 0.5)
    assert np.all(np.abs(stim.verticesPix[:, 0]) <= 100.0)
    assert np.all(np.abs(stim.verticesPix[:, 1]) <= 50.0)


@pytest.mark.parametrize('noise_dots', ['direction', 'walk', 'position'])
@pytest.mark.parametrize('signal_dots', ['same', 'different'])
def test_refresh_dots_resizes_internal_arrays_when_ndots_changes(noise_dots, signal_dots):
    np.random.seed(3)
    win = _DummyWin(units='pix')
    stim = DotStim(
        win,
        units='pix',
        nDots=10,
        coherence=0.5,
        fieldSize=(100.0, 100.0),
        dotLife=5,
        dir=90.0,
        speed=2.0,
        noiseDots=noise_dots,
        signalDots=signal_dots,
        autoLog=False,
    )

    for new_count in (24, 6):
        stim.nDots = new_count
        stim.refreshDots()

        assert stim._verticesBase.shape == (new_count, 2)
        assert stim._deadDots.shape == (new_count,)
        assert stim._dotsLife.shape == (new_count,)
        assert stim._signalDots.shape == (new_count,)
        assert stim._dotsDir.shape == (new_count,)
        assert int(stim._signalDots.sum()) == int(round(stim.coherence * new_count))
        assert np.allclose(stim._dotsDir[stim._signalDots], np.deg2rad(90.0))

        stim._update_dotsXY()
        assert stim.verticesPix.shape == (new_count, 2)
