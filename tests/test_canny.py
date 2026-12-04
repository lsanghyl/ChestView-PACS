import numpy as np
import pytest

from algorithms.canny import canny_edges, normalize_to_uint8


def step_image(dtype=np.uint16, high=4095):
    """Left half dark, right half bright: one vertical edge at column 32."""
    image = np.zeros((64, 64), dtype=dtype)
    image[:, 32:] = high
    return image


def test_returns_binary_uint8_mask_with_same_shape():
    edges = canny_edges(step_image(), 50, 150)
    assert edges.shape == (64, 64)
    assert edges.dtype == np.uint8
    assert set(np.unique(edges)) <= {0, 255}


def test_detects_vertical_step_edge_near_boundary():
    edges = canny_edges(step_image(), 50, 150)
    columns = np.nonzero(edges.any(axis=0))[0]
    assert columns.size > 0
    assert columns.min() >= 30 and columns.max() <= 33
    # The edge runs along (almost) the whole height of the image.
    assert edges[:, 30:34].any(axis=1).sum() >= 60


def test_flat_image_has_no_edges():
    assert not canny_edges(np.full((32, 32), 1000.0), 10, 30).any()


def test_same_edges_for_8bit_and_12bit_ranges():
    edges_8bit = canny_edges(step_image(np.uint8, 255), 50, 150)
    edges_12bit = canny_edges(step_image(np.uint16, 4095), 50, 150)
    np.testing.assert_array_equal(edges_8bit, edges_12bit)


def test_higher_threshold_keeps_fewer_edges():
    rng = np.random.default_rng(0)
    noisy = step_image().astype(np.float64) + rng.normal(0, 400, (64, 64))
    loose = canny_edges(noisy, 10, 30, sigma=0)
    strict = canny_edges(noisy, 100, 200, sigma=0)
    assert np.count_nonzero(strict) < np.count_nonzero(loose)


def test_gaussian_smoothing_suppresses_noise_edges():
    rng = np.random.default_rng(1)
    noisy = step_image().astype(np.float64) + rng.normal(0, 400, (64, 64))
    raw = canny_edges(noisy, 30, 90, sigma=0)
    smoothed = canny_edges(noisy, 30, 90, sigma=2.0)
    assert np.count_nonzero(smoothed) < np.count_nonzero(raw)


def test_normalize_to_uint8_spans_full_range():
    normalized = normalize_to_uint8(np.array([[100.0, 600.0], [1100.0, 100.0]]))
    assert normalized.dtype == np.uint8
    assert normalized.min() == 0 and normalized.max() == 255


@pytest.mark.parametrize(
    "pixels",
    [np.zeros(5), np.zeros((0, 0)), np.array([[0.0, np.nan]]), np.zeros((4, 4, 3))],
)
def test_rejects_invalid_images(pixels):
    with pytest.raises(ValueError):
        canny_edges(pixels, 10, 30)


@pytest.mark.parametrize(
    ("low", "high", "sigma"),
    [(100, 50, 1.0), (-1, 50, 1.0), (10, float("inf"), 1.0), (10, 30, -0.5), (10, 30, float("nan"))],
)
def test_rejects_invalid_parameters(low, high, sigma):
    with pytest.raises(ValueError):
        canny_edges(step_image(), low, high, sigma)
