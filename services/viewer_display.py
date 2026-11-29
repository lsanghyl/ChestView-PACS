from dataclasses import dataclass

import numpy as np
from PIL import Image


@dataclass(frozen=True)
class Viewport:
    source: tuple[int, int, int, int]
    destination: tuple[int, int, int, int]
    size: tuple[int, int]

    def render(self, pixels: np.ndarray) -> Image.Image:
        left, top, right, bottom = self.destination
        cropped = Image.fromarray(pixels).crop(self.source)
        scaled = cropped.resize((right - left, bottom - top), Image.Resampling.BILINEAR)
        canvas = Image.new("L", self.size)
        canvas.paste(scaled, (left, top))
        return canvas


def render_grayscale(
    pixels: np.ndarray, center: float, width: float, brightness: int, inverted: bool
) -> np.ndarray:
    """Map the selected intensity interval to grayscale, then adjust display brightness."""
    lower = center - width / 2
    normalized = np.clip((pixels.astype(np.float64) - lower) / width, 0, 1)
    if inverted:
        normalized = 1 - normalized
    return np.rint(np.clip(normalized * 255 + brightness, 0, 255)).astype(np.uint8)


def get_viewport(width: int, height: int, zoom: float, pan_x: int, pan_y: int) -> Viewport:
    size = (width, height)
    full = (0, 0, width, height)
    if zoom < 1:
        scaled_width = max(1, round(width * zoom))
        scaled_height = max(1, round(height * zoom))
        left = (width - scaled_width) // 2
        top = (height - scaled_height) // 2
        return Viewport(full, (left, top, left + scaled_width, top + scaled_height), size)

    crop_width = max(1, round(width / zoom))
    crop_height = max(1, round(height / zoom))
    left = round((width - crop_width) * (pan_x + 100) / 200)
    top = round((height - crop_height) * (pan_y + 100) / 200)
    return Viewport((left, top, left + crop_width, top + crop_height), full, size)
