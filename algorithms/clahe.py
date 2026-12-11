import cv2
import numpy as np


def apply_clahe(
    image,
    clip_limit=2.0,
    tile_grid_size=(8, 8)
):
    # 입력 영상 검증
    if not isinstance(image, np.ndarray):
        raise TypeError("NumPy 배열이 필요합니다.")

    if image.size == 0:
        raise ValueError("빈 영상입니다.")

    if image.ndim != 2:
        raise ValueError("2차원 흑백 영상이 필요합니다.")

    if not np.all(np.isfinite(image)):
        raise ValueError("유효하지 않은 픽셀 값입니다.")

    # 파라미터 검증
    if not np.isfinite(clip_limit) or clip_limit <= 0:
        raise ValueError("Clip Limit은 양수여야 합니다.")

    if (
        len(tile_grid_size) != 2
        or any(
            not isinstance(v, (int, np.integer)) or v <= 0
            for v in tile_grid_size
        )
    ):
        raise ValueError("Tile Grid Size가 올바르지 않습니다.")

    # 8-bit 또는 16-bit 영상으로 변환
    if image.dtype not in (np.uint8, np.uint16):
        image = cv2.normalize(
            image,
            None,
            0,
            255,
            cv2.NORM_MINMAX,
            dtype=cv2.CV_8U
        )

    # CLAHE 객체 생성
    clahe = cv2.createCLAHE(
        clipLimit=float(clip_limit),
        tileGridSize=tuple(tile_grid_size)
    )

    # CLAHE 적용
    result = clahe.apply(image)

    return result