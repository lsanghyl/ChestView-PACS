from math import ceil, isfinite

import cv2
import numpy as np


def gaussian_kernel_size(sigma: float) -> int:
    if not isfinite(sigma) or sigma <= 0:
        raise ValueError("Sigma must be finite and positive.")
    return 2 * ceil(3 * sigma) + 1


def gaussian_filter(pixels: np.ndarray, sigma: float) -> np.ndarray:
    """Smooth a 2D image in pixel units while retaining fractional intensities."""
    if pixels.ndim != 2 or pixels.size == 0 or not np.isfinite(pixels).all():
        raise ValueError("Expected a non-empty 2D image with finite values.")

    size = gaussian_kernel_size(sigma)
    return cv2.GaussianBlur(
        pixels.astype(np.float64, copy=False),
        (size, size),
        sigmaX=sigma,
        sigmaY=sigma,
        borderType=cv2.BORDER_REFLECT_101,
    )
