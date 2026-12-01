from typing import TYPE_CHECKING

import numpy as np
from pydicom.dataset import Dataset

if TYPE_CHECKING:
    from torchxrayvision.models import DenseNet


MODEL_WEIGHTS = "densenet121-res224-all"


def prepare_xray(dataset: Dataset, pixels: np.ndarray) -> np.ndarray:
    """Normalize stored radiograph pixels independently of viewer settings."""
    if dataset.get("Modality") not in ("CR", "DX"):
        raise ValueError("AI 분석은 CR 또는 DX 흉부 X-ray를 지원합니다.")
    view = str(dataset.get("ViewPosition", "")).strip().upper()
    if view and view not in ("AP", "PA"):
        raise ValueError("AI 분석에는 정면(AP 또는 PA) 흉부 X-ray를 사용하세요.")
    if pixels.ndim != 2 or not pixels.size or not np.issubdtype(pixels.dtype, np.integer):
        raise ValueError("AI 분석에 사용할 흑백 픽셀을 읽을 수 없습니다.")

    bits = int(dataset.get("BitsStored", 0))
    representation = dataset.get("PixelRepresentation")
    if not 1 <= bits <= pixels.dtype.itemsize * 8 or representation not in (0, 1):
        raise ValueError("AI 분석에 필요한 DICOM 픽셀 범위 정보가 올바르지 않습니다.")
    photometric = dataset.get("PhotometricInterpretation")
    if photometric not in ("MONOCHROME1", "MONOCHROME2"):
        raise ValueError("AI 분석은 흑백 영상만 지원합니다.")

    low = -(2 ** (bits - 1)) if representation == 1 else 0
    high = low + 2**bits - 1
    image = np.clip((pixels.astype(np.float32) - low) / (high - low), 0, 1)
    if photometric == "MONOCHROME1":
        image = 1 - image
    return np.asarray((2 * image - 1) * 1024, dtype=np.float32)[None, :, :]


def load_classifier() -> "DenseNet":
    from torchxrayvision import models

    return models.DenseNet(weights=MODEL_WEIGHTS).cpu().eval()


def predict_xray(model: "DenseNet", image: np.ndarray) -> list[tuple[str, float]]:
    import torch
    from torchxrayvision.datasets import XRayCenterCrop, XRayResizer

    resized = XRayResizer(224)(XRayCenterCrop()(image))
    batch = torch.from_numpy(np.ascontiguousarray(resized, dtype=np.float32)).unsqueeze(0)
    with torch.inference_mode():
        output = model(batch).cpu().numpy()[0]
    if len(output) != len(model.pathologies) or not np.isfinite(output).all():
        raise RuntimeError("The classifier returned invalid scores.")
    return sorted(zip(model.pathologies, map(float, output)), key=lambda item: -item[1])
