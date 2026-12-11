import numpy as np
import pytest

from algorithms.clahe import apply_clahe


def make_test_image():
    return np.tile(
        np.linspace(80, 120, 128, dtype=np.uint8),
        (128, 1)
    )


def test_output_shape():
    image = make_test_image()
    result = apply_clahe(image)

    assert result.shape == image.shape


def test_output_dtype():
    image = make_test_image()
    result = apply_clahe(image)

    assert result.dtype == np.uint8


def test_image_changed():
    image = make_test_image()
    result = apply_clahe(image)

    assert not np.array_equal(image, result)


def test_original_unchanged():
    image = make_test_image()
    original = image.copy()

    apply_clahe(image)

    assert np.array_equal(image, original)


def test_uint16_image():
    image = make_test_image().astype(np.uint16) * 256
    result = apply_clahe(image)

    assert result.dtype == np.uint16
    assert result.shape == image.shape


def test_invalid_clip_limit():
    image = make_test_image()

    with pytest.raises(ValueError):
        apply_clahe(image, clip_limit=-1)


def test_invalid_tile_grid():
    image = make_test_image()

    with pytest.raises(ValueError):
        apply_clahe(image, tile_grid_size=(0, 8))


def test_empty_image():
    image = np.array([], dtype=np.uint8)

    with pytest.raises(ValueError):
        apply_clahe(image)


def test_parameter_effect():
    image = make_test_image()

    result1 = apply_clahe(
        image,
        clip_limit=1.0
    )

    result2 = apply_clahe(
        image,
        clip_limit=4.0
    )

    assert not np.array_equal(result1, result2)