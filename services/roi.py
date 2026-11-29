from dataclasses import dataclass
from math import ceil, floor

import numpy as np

from services.viewer_display import Viewport


@dataclass(frozen=True)
class ROI:
    """Zero-based original pixel bounds, with exclusive right and bottom edges."""

    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top


def select_roi(viewport: Viewport, normalized_drag: list[float]) -> ROI | None:
    """Convert a viewport drag in the 0–1 coordinate range to original pixels."""
    x0, y0, x1, y1 = normalized_drag
    width, height = viewport.size
    left, right = sorted((x0 * width, x1 * width))
    top, bottom = sorted((y0 * height, y1 * height))
    dx0, dy0, dx1, dy1 = viewport.destination
    left, top = max(left, dx0), max(top, dy0)
    right, bottom = min(right, dx1), min(bottom, dy1)
    if left >= right or top >= bottom:
        return None

    sx0, sy0, sx1, sy1 = viewport.source
    scale_x = (sx1 - sx0) / (dx1 - dx0)
    scale_y = (sy1 - sy0) / (dy1 - dy0)
    return ROI(
        sx0 + floor((left - dx0) * scale_x),
        sy0 + floor((top - dy0) * scale_y),
        min(sx1, sx0 + ceil((right - dx0) * scale_x)),
        min(sy1, sy0 + ceil((bottom - dy0) * scale_y)),
    )


def project_roi(viewport: Viewport, roi: ROI) -> tuple[float, float, float, float] | None:
    """Return the visible part of the ROI in normalized display coordinates."""
    sx0, sy0, sx1, sy1 = viewport.source
    left, top = max(roi.left, sx0), max(roi.top, sy0)
    right, bottom = min(roi.right, sx1), min(roi.bottom, sy1)
    if left >= right or top >= bottom:
        return None

    dx0, dy0, dx1, dy1 = viewport.destination
    width, height = viewport.size
    scale_x = (dx1 - dx0) / (sx1 - sx0)
    scale_y = (dy1 - dy0) / (sy1 - sy0)
    return (
        (dx0 + (left - sx0) * scale_x) / width,
        (dy0 + (top - sy0) * scale_y) / height,
        (dx0 + (right - sx0) * scale_x) / width,
        (dy0 + (bottom - sy0) * scale_y) / height,
    )


@dataclass(frozen=True)
class ROIStatistics:
    mean: float
    variance: float
    counts: np.ndarray
    edges: np.ndarray


def roi_statistics(pixels: np.ndarray, roi: ROI) -> ROIStatistics:
    region = pixels[roi.top:roi.bottom, roi.left:roi.right]
    counts, edges = np.histogram(region, bins=32 if region.min() != region.max() else 1)
    return ROIStatistics(float(region.mean()), float(region.var()), counts, edges)
