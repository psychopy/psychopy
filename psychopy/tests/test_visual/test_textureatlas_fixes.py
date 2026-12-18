# -*- coding: utf-8 -*-
"""Unit tests for max_y tracking and vertical resizing in TextureAtlas."""

import numpy as np

from psychopy.visual.textbox.textureatlas import TextureAtlas


def test_get_region_preserves_max_y_on_shorter_glyph():
    """Allocating a shorter glyph on the same row should not reduce max_y."""
    atlas = TextureAtlas(width=64, height=64, depth=1)

    tall_region = atlas.get_region(10, 20)
    assert tall_region == (0, 0, 10, 20)
    assert atlas.max_y == 20

    short_region = atlas.get_region(10, 8)
    assert short_region == (10, 0, 10, 8)
    assert atlas.max_y == 20

    # A glyph extending past y=20 should advance max_y.
    taller_region = atlas.get_region(10, 25)
    assert taller_region == (20, 0, 10, 25)
    assert atlas.max_y == 25


def test_resize_grows_backing_array_and_preserves_pixels():
    """Growing the atlas should allocate new zeroed rows and preserve existing data."""
    atlas = TextureAtlas(width=32, height=16, depth=3)
    region = atlas.get_region(32, 16)
    assert region == (0, 0, 32, 16)

    patch = np.full((16, 32, 3), 123, dtype=np.ubyte)
    atlas.set_region(region, patch)

    atlas.resize(32)
    assert atlas.height == 32
    assert atlas.data.shape == (32, 32, 3)
    assert atlas.data.dtype == np.ubyte
    assert np.array_equal(atlas.data[:16], patch)
    assert np.all(atlas.data[16:] == 0)

    # Regions allocated in the expanded area should be writable without error.
    lower_region = atlas.get_region(16, 10)
    assert lower_region == (0, 16, 16, 10)
    lower_patch = np.full((10, 16, 3), 77, dtype=np.ubyte)
    atlas.set_region(lower_region, lower_patch)
    assert np.array_equal(atlas.data[16:26, :16], lower_patch)
    assert np.array_equal(atlas.data[:16], patch)


def test_resize_shrinks_backing_array_and_preserves_top_rows():
    """Shrinking the atlas should crop rows while retaining top pixels."""
    atlas = TextureAtlas(width=32, height=32, depth=1)
    region = atlas.get_region(16, 8)
    patch = np.full((8, 16, 1), 42, dtype=np.ubyte)
    atlas.set_region(region, patch)

    atlas.resize(16)
    assert atlas.height == 16
    assert atlas.data.shape == (16, 32, 1)
    assert np.array_equal(atlas.data[:8, :16], patch)
