# -*- coding: utf-8 -*-
"""Regression tests for bug fixes in psychopy.tools.imagetools."""

import numpy as np
from PIL import Image
import pytest

from psychopy.tools.imagetools import (
    HaarCascadeObjectRecognizer,
    image2array,
    makeImageAuto,
)


@pytest.mark.imagetools
def test_makeImageAuto_returns_pil_image():
    """Verify makeImageAuto() scales [-1, 1] float arrays to uint8 and returns a PIL Image."""
    arr = np.array(
        [
            [-1.0, 0.0, 1.0],
            [1.0, 0.0, -1.0],
        ],
        dtype=np.float32,
    )
    img = makeImageAuto(arr)

    assert isinstance(img, Image.Image)
    assert img.mode == 'L'
    assert img.size == (3, 2)  # PIL size is (width, height)
    expected = np.array([[0, 128, 255], [255, 128, 0]], dtype=np.uint8)
    assert np.array_equal(image2array(img), expected)


@pytest.mark.imagetools
def test_haar_convertCoords_unpacks_height_width():
    """Verify HaarCascadeObjectRecognizer._convertCoords() treats imageShape as (height, width)."""
    recognizer = HaarCascadeObjectRecognizer.__new__(HaarCascadeObjectRecognizer)

    # Non-square image: height=480, width=640; point (320, 240) is the exact center
    assert recognizer._convertCoords((320, 240, 40, 20), (480, 640)) == (0, 0, 40, 20)
    # 3-channel shape (height, width, channels) should ignore depth and give same result
    assert recognizer._convertCoords((320, 240, 40, 20), (480, 640, 3)) == (0, 0, 40, 20)
    # Origin (0, 0) maps to (-width // 2, -height // 2)
    assert recognizer._convertCoords((0, 0, 10, 15), (480, 640)) == (-320, -240, 10, 15)


@pytest.mark.imagetools
def test_haar_detectObjects_uses_image_height_width():
    """Verify detectObjects() passes (height, width) image.shape[:2] to _convertCoords."""
    class _DummyClassifier:
        def detectMultiScale(self, image, **kwargs):
            return [(320, 240, 40, 20)]

    recognizer = HaarCascadeObjectRecognizer.__new__(HaarCascadeObjectRecognizer)
    recognizer._classifier = _DummyClassifier()
    recognizer._scaleFactor = 1.1
    recognizer._minNeighbors = 5
    recognizer._minSize = (30, 30)
    recognizer._flags = 0

    frame = np.zeros((480, 640), dtype=np.uint8)
    results = recognizer.detectObjects(frame)

    assert len(results) == 1
    assert results[0]['rect'] == (0, 0, 40, 20)
    assert results[0]['size'] == (40, 20)
