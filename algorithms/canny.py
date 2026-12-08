from math import isfinite

import cv2
import numpy as np

from algorithms.gaussian import gaussian_filter


def normalize_to_uint8(pixels: np.ndarray) -> np.ndarray:
    """Stretch the image's own min–max range to 0–255 so Canny thresholds share one scale."""
    values = pixels.astype(np.float64, copy=False)
    minimum, maximum = float(values.min()), float(values.max())
    if maximum == minimum:
        return np.zeros(values.shape, dtype=np.uint8)
    return np.rint((values - minimum) / (maximum - minimum) * 255).astype(np.uint8)


def canny_edges(
    pixels: np.ndarray,
    low_threshold: float,
    high_threshold: float,
    sigma: float = 1.0,
) -> np.ndarray:
    """Detect edges in a 2D image and return a uint8 mask (edge 255, background 0).

    The image is optionally smoothed with the team's Gaussian filter (sigma in px,
    0 skips it), normalized to 0–255, then passed to OpenCV Canny. Thresholds are
    gradient magnitudes on that 0–255 scale, so they behave the same for 8-bit
    and 12/16-bit DICOM pixels.
    """
    if pixels.ndim != 2 or pixels.size == 0 or not np.isfinite(pixels).all():
        raise ValueError("Expected a non-empty 2D image with finite values.")
    if not (isfinite(low_threshold) and isfinite(high_threshold)):
        raise ValueError("Thresholds must be finite.")
    if not 0 <= low_threshold <= high_threshold:
        raise ValueError("Thresholds must satisfy 0 <= low <= high.")
    if not isfinite(sigma) or sigma < 0:
        raise ValueError("Sigma must be finite and zero or positive.")

    smoothed = gaussian_filter(pixels, sigma) if sigma > 0 else pixels
    image = normalize_to_uint8(smoothed)
    return cv2.Canny(image, low_threshold, high_threshold, L2gradient=True)
