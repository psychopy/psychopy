"""Headless regression tests for Aperture orientation, verticesPix, contains, and overlaps."""

import types
import numpy as np
import pytest

from psychopy.visual import aperture as aperture_mod
from psychopy.visual.aperture import Aperture
from psychopy.visual.basevisual import BaseVisualStim, ContainerMixin
from psychopy.visual.shape import ShapeStim


def _make_fake_window():
    return types.SimpleNamespace(
        units="pix",
        size=np.array([800, 600], dtype=float),
        clientSize=np.array([800, 600], dtype=float),
        pixScaleFactor=1.0,
        autoLog=False,
        allowStencil=True,
        stencilTest=False,
        USE_LEGACY_GL=False,
        monitor=None,
        mouseVisible=True,
        winHandle=None,
        setMouseVisible=lambda visible: None,
        backend=types.SimpleNamespace(getMousePos=lambda: (0.0, 0.0)),
        _toDraw=[],
        _toDrawDepths=[],
        _frameBufferResolve=None,
        addEditable=lambda stim: None,
        removeEditable=lambda stim: None,
    )


class _HeadlessImageStim(BaseVisualStim, ContainerMixin):
    """Minimal ImageStim stand-in with real BaseVisualStim/ContainerMixin geometry."""

    created_kwargs = []

    def __init__(self, win, image=None, pos=(0.0, 0.0), size=None, ori=0.0,
                 autoLog=False, units=""):
        _HeadlessImageStim.created_kwargs.append({
            "image": image,
            "pos": pos,
            "size": size,
            "ori": ori,
            "units": units,
        })
        super().__init__(win, units=units, name="headlessImage", autoLog=False)
        self.vertices = None
        self.anchor = "center"
        self.size = size
        self.pos = np.array(pos, float)
        self.ori = float(ori)


@pytest.fixture
def headless_aperture_env(monkeypatch):
    """Suppress OpenGL mask rendering during headless Aperture tests."""
    monkeypatch.setattr(Aperture, "_drawMask", lambda self: None)
    monkeypatch.setattr(_HeadlessImageStim, "created_kwargs", [])


def test_init_forwards_ori_to_shapestim(headless_aperture_env):
    win = _make_fake_window()
    ap = Aperture(win, shape="square", size=(100, 20), pos=(0, 0), ori=90, units="pix")

    assert float(ap._shape.ori) == pytest.approx(90.0)
    # After 90-degree rotation, the 100x20 bar spans y in [-50, 50], x in [-10, 10].
    assert ap.contains((0, 0))
    assert ap.contains((0, 40))
    assert not ap.contains((40, 0))


def test_init_forwards_ori_to_imagestim_and_contains_overlaps(
    headless_aperture_env, monkeypatch, tmp_path
):
    img_path = tmp_path / "aperture_mask.png"
    img_path.write_bytes(b"placeholder")
    monkeypatch.setattr(aperture_mod, "ImageStim", _HeadlessImageStim)

    win = _make_fake_window()
    ap = Aperture(
        win, shape=str(img_path), size=(100, 20), pos=(10, 20), ori=90, units="pix"
    )

    assert len(_HeadlessImageStim.created_kwargs) == 1
    assert _HeadlessImageStim.created_kwargs[0]["ori"] == 90
    assert float(ap._shape.ori) == pytest.approx(90.0)
    assert ap.verticesPix.shape == (4, 2)
    assert ap.contains((10, 20))
    assert ap.contains((10, 60))
    assert not ap.contains((50, 20))

    probe = ShapeStim(
        win, vertices="square", size=(10, 10), pos=(10, 55), units="pix", autoLog=False
    )
    far_probe = ShapeStim(
        win, vertices="square", size=(10, 10), pos=(55, 20), units="pix", autoLog=False
    )
    assert ap.overlaps(probe)
    assert not ap.overlaps(far_probe)


def test_contains_and_overlaps_update_after_pos_size_ori_changes(headless_aperture_env):
    win = _make_fake_window()
    ap = Aperture(win, shape="square", size=(100, 20), pos=(0, 0), ori=0, units="pix")

    # Prime verticesPix before mutating geometry.
    assert ap.contains((40, 0))
    assert not ap.contains((0, 40))

    # Rotate 90 degrees without forcing a stencil reset.
    ap.setOri(90, needReset=False)
    assert ap.contains((0, 40))
    assert not ap.contains((40, 0))

    # Move aperture center without forcing a stencil reset.
    ap.setPos((200, -100), needReset=False)
    assert ap.contains((200, -60))
    assert not ap.contains((0, 0))

    # Shrink aperture size without forcing a stencil reset.
    ap.setSize((20, 20), needReset=False)
    assert ap.contains((200, -100))
    assert not ap.contains((200, -60))

    marker_at_new_pos = ShapeStim(
        win, vertices="square", size=(6, 6), pos=(200, -100), units="pix", autoLog=False
    )
    marker_at_origin = ShapeStim(
        win, vertices="square", size=(6, 6), pos=(0, 0), units="pix", autoLog=False
    )
    assert ap.overlaps(marker_at_new_pos)
    assert not ap.overlaps(marker_at_origin)


def test_concave_shape_aperture_contains_respects_outline(headless_aperture_env):
    win = _make_fake_window()
    # Cross shape has recessed corners that lie inside its bounding box but outside the polygon.
    ap = Aperture(win, shape="cross", size=(100, 100), pos=(0, 0), ori=0, units="pix")

    assert ap.contains((0, 0))
    assert ap.contains((40, 0))
    assert ap.contains((0, 40))
    assert not ap.contains((35, 35))

    # Rotating 45 degrees moves an arm onto the diagonal (35, 35) and leaves (40, 0) outside.
    ap.ori = 45
    assert ap.contains((35, 35))
    assert not ap.contains((40, 0))


def test_contains_updates_after_anchor_change(headless_aperture_env):
    win = _make_fake_window()
    ap = Aperture(win, shape="square", size=(100, 20), units="pix")

    assert ap.contains((-25, 0))
    assert not ap.contains((75, 0))

    ap.anchor = "left"

    assert not ap.contains((-25, 0))
    assert ap.contains((75, 0))


def test_overlaps_with_center_polygon_and_disjoint_polygon(headless_aperture_env):
    win = _make_fake_window()
    ap = Aperture(win, shape="square", size=(100, 100), pos=(0, 0), ori=0, units="pix")

    center_stim = ShapeStim(
        win, vertices="square", size=(10, 10), pos=(0, 0), units="pix", autoLog=False
    )
    outside_stim = ShapeStim(
        win, vertices="square", size=(10, 10), pos=(120, 0), units="pix", autoLog=False
    )

    assert ap.overlaps(center_stim)
    assert not ap.overlaps(outside_stim)

    ap.pos = (120, 0)
    assert ap.overlaps(outside_stim)
    assert not ap.overlaps(center_stim)


def test_image_aperture_contains_and_overlaps_default_ori(
    headless_aperture_env, monkeypatch, tmp_path
):
    img_path = tmp_path / "plain_mask.png"
    img_path.write_bytes(b"placeholder")
    monkeypatch.setattr(aperture_mod, "ImageStim", _HeadlessImageStim)

    win = _make_fake_window()
    ap = Aperture(win, shape=str(img_path), size=(80, 40), pos=(0, 0), units="pix")

    assert ap.contains((0, 0))
    assert ap.contains((30, 0))
    assert not ap.contains((0, 30))

    target = ShapeStim(
        win, vertices="square", size=(10, 10), pos=(35, 0), units="pix", autoLog=False
    )
    assert ap.overlaps(target)
