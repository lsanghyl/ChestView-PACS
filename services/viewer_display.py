import numpy as np
from PIL import Image


def apply_viewport(
    pixels: np.ndarray, zoom: float, pan_x: int, pan_y: int
) -> Image.Image:
    """Render a viewport with the same dimensions as the input image."""
    image = Image.fromarray(pixels)
    width, height = image.size
    if zoom < 1:
        scaled = image.resize(
            (max(1, round(width * zoom)), max(1, round(height * zoom))),
            Image.Resampling.BILINEAR,
        )
        canvas = Image.new("L", image.size)
        canvas.paste(scaled, ((width - scaled.width) // 2, (height - scaled.height) // 2))
        return canvas

    crop_width = max(1, round(width / zoom))
    crop_height = max(1, round(height / zoom))
    left = round((width - crop_width) * (pan_x + 100) / 200)
    top = round((height - crop_height) * (pan_y + 100) / 200)
    cropped = image.crop((left, top, left + crop_width, top + crop_height))
    return cropped.resize(image.size, Image.Resampling.BILINEAR)
