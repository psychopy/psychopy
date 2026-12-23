#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Regression tests for ImageStim flip updates in legacy OpenGL display lists.

Covers changing flipHoriz, flipVert, and flip after creation so legacy
OpenGL display lists rebuild on the very next draw (PsychoPy Discourse #47218).
"""

import numpy as np

from psychopy import visual


def _make_quadrant_image():
    """Create a 100x160 RGB image with distinct colors in each quadrant.

    In OpenGL/ImageStim convention (row 0 at bottom), the four quadrants are:
      bottom-left  -> red
      bottom-right -> green
      top-left     -> blue
      top-right    -> white
    """
    im = np.full((100, 160, 3), -1.0, dtype=np.float32)
    # bottom-left: red
    im[:50, :80] = [1.0, -1.0, -1.0]
    # bottom-right: green
    im[:50, 80:] = [-1.0, 1.0, -1.0]
    # top-left: blue
    im[50:, :80] = [-1.0, -1.0, 1.0]
    # top-right: white
    im[50:, 80:] = [1.0, 1.0, 1.0]
    return im


def _sample_region_rgb(frame, y_frac, x_frac):
    h, w = frame.shape[:2]
    ys = slice(int(round(y_frac[0] * h)), int(round(y_frac[1] * h)))
    xs = slice(int(round(x_frac[0] * w)), int(round(x_frac[1] * w)))
    return frame[ys, xs, :3].astype(float).mean(axis=(0, 1))


def _capture_back(win):
    frame = np.asarray(win.getMovieFrame(buffer='back'))
    win.movieFrames.clear()
    return frame


def test_imagestim_flip_updates_display_list():
    win = visual.Window(
        size=(200, 200),
        fullscr=False,
        units='pix',
        color=(-1, -1, -1),
        useFBO=True,
        allowGUI=False,
        checkTiming=False,
        autoLog=False,
    )
    try:
        im = _make_quadrant_image()
        img = visual.ImageStim(win, image=im, units='pix', autoLog=False)

        # Initial draw: top-left blue, top-right white, bottom-left red, bottom-right green
        # Note: getMovieFrame returns top-down image rows (y=0 at top).
        img.draw()
        frame = _capture_back(win)
        win.flip()
        top_left = _sample_region_rgb(frame, (0.32, 0.42), (0.20, 0.30))
        top_right = _sample_region_rgb(frame, (0.32, 0.42), (0.70, 0.80))
        bot_left = _sample_region_rgb(frame, (0.58, 0.68), (0.20, 0.30))
        bot_right = _sample_region_rgb(frame, (0.58, 0.68), (0.70, 0.80))
        assert top_left[2] > 200 and top_left[0] < 50
        assert top_right[0] > 200 and top_right[1] > 200 and top_right[2] > 200
        assert bot_left[0] > 200 and bot_left[1] < 50
        assert bot_right[1] > 200 and bot_right[0] < 50

        # Flip horizontally: top-left becomes white, top-right becomes blue
        img.setFlipHoriz(True, log=False)
        img.draw()
        assert img._needVertexUpdate is False
        if win.USE_LEGACY_GL:
            assert img._needUpdate is False
        frame = _capture_back(win)
        win.flip()
        top_left = _sample_region_rgb(frame, (0.32, 0.42), (0.20, 0.30))
        top_right = _sample_region_rgb(frame, (0.32, 0.42), (0.70, 0.80))
        assert top_left[0] > 200 and top_left[1] > 200 and top_left[2] > 200
        assert top_right[2] > 200 and top_right[0] < 50

        # Flip vertically as well: top-left becomes green, bottom-left becomes white
        img.setFlipVert(True, log=False)
        img.draw()
        assert img._needVertexUpdate is False
        if win.USE_LEGACY_GL:
            assert img._needUpdate is False
        frame = _capture_back(win)
        win.flip()
        top_left = _sample_region_rgb(frame, (0.32, 0.42), (0.20, 0.30))
        bot_left = _sample_region_rgb(frame, (0.58, 0.68), (0.20, 0.30))
        assert top_left[1] > 200 and top_left[0] < 50 and top_left[2] < 50
        assert bot_left[0] > 200 and bot_left[1] > 200 and bot_left[2] > 200

        # Reset both flips via flip property: restores original orientation
        img.flip = [False, False]
        img.draw()
        assert img._needVertexUpdate is False
        if win.USE_LEGACY_GL:
            assert img._needUpdate is False
        frame = _capture_back(win)
        win.flip()
        top_left = _sample_region_rgb(frame, (0.32, 0.42), (0.20, 0.30))
        top_right = _sample_region_rgb(frame, (0.32, 0.42), (0.70, 0.80))
        assert top_left[2] > 200 and top_left[0] < 50
        assert top_right[0] > 200 and top_right[1] > 200 and top_right[2] > 200
    finally:
        win.close()
