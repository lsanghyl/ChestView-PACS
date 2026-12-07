from pathlib import Path
from typing import BinaryIO

import numpy as np
from pydicom import dcmread
from pydicom.dataset import FileDataset
from pydicom.errors import InvalidDicomError


class DicomReadError(ValueError):
    """A DICOM file could not be read or is outside the viewer's scope."""


def read_dicom(source: Path | BinaryIO) -> tuple[FileDataset, np.ndarray]:
    """Read metadata and stored pixels from a single grayscale DICOM frame."""
    try:
        dataset = dcmread(source)
        frames = int(dataset.get("NumberOfFrames", 1))
    except (InvalidDicomError, OSError, ValueError, TypeError) as exc:
        raise DicomReadError("유효한 DICOM 파일을 읽을 수 없습니다.") from exc

    if (
        frames != 1
        or dataset.get("SamplesPerPixel") != 1
        or dataset.get("PhotometricInterpretation") not in ("MONOCHROME1", "MONOCHROME2")
    ):
        raise DicomReadError("단일 프레임 흑백 DICOM 영상만 지원합니다.")

    try:
        pixels = dataset.pixel_array
    except (AttributeError, KeyError, RuntimeError, TypeError, ValueError, NotImplementedError) as exc:
        raise DicomReadError("픽셀 데이터를 읽을 수 없습니다. 파일과 압축 형식을 확인하세요.") from exc

    if pixels.ndim != 2 or not pixels.size:
        raise DicomReadError("2차원 픽셀 데이터가 필요합니다.")

    return dataset, pixels
