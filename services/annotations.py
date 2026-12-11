from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

import cv2
import numpy as np
import pandas as pd

from services.roi import ROI

LUNG_OPACITY = "Lung Opacity"
IMAGE_CLASSES = (LUNG_OPACITY, "No Lung Opacity / Not Normal", "Normal")
LABEL_COLUMNS = ("patientId", "x", "y", "width", "height", "Target")
CLASS_COLUMNS = ("patientId", "class")

BOX_COLOR = (255, 64, 64)
SELECTED_BOX_COLOR = (255, 214, 0)
LABEL_TEXT_COLOR = (0, 0, 0)

CsvSource = str | Path | BinaryIO


class AnnotationDataError(ValueError):
    """The RSNA label or class CSV does not match the expected format."""


@dataclass(frozen=True)
class LesionCase:
    """One RSNA image: its class and the dataset's lesion boxes in original pixels."""

    patient_id: str
    image_class: str
    boxes: tuple[ROI, ...]

    @property
    def has_lesion(self) -> bool:
        return bool(self.boxes)


def _read_csv(source: CsvSource, columns: tuple[str, ...]) -> pd.DataFrame:
    try:
        frame = pd.read_csv(source, dtype={"patientId": str})
    except (OSError, ValueError, pd.errors.ParserError) as exc:
        raise AnnotationDataError("CSV 파일을 읽을 수 없습니다.") from exc

    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise AnnotationDataError(f"CSV에 필요한 열이 없습니다: {', '.join(missing)}")
    if frame["patientId"].isna().any() or (frame["patientId"].str.strip() == "").any():
        raise AnnotationDataError("patientId가 비어 있는 행이 있습니다.")
    return frame


def read_lesion_boxes(source: CsvSource) -> dict[str, tuple[ROI, ...]]:
    """Group `stage_2_train_labels.csv` rows by patientId.

    `x, y` is the top-left corner, so each box becomes an ROI with exclusive
    right and bottom edges. Target 0 rows give an image with no boxes.
    """
    frame = _read_csv(source, LABEL_COLUMNS)
    if not frame["Target"].isin([0, 1]).all():
        raise AnnotationDataError("Target 값은 0 또는 1이어야 합니다.")

    coords = frame[["x", "y", "width", "height"]]
    positive = frame["Target"] == 1
    if coords[~positive].notna().any().any():
        raise AnnotationDataError("Target 0 행에는 박스 좌표가 없어야 합니다.")

    values = coords[positive].to_numpy(dtype=np.float64)
    if (
        not np.isfinite(values).all()
        or (values != np.round(values)).any()
        or (values[:, :2] < 0).any()
        or (values[:, 2:] <= 0).any()
    ):
        raise AnnotationDataError("Target 1 행의 박스 좌표는 0 이상 정수, 크기는 양의 정수여야 합니다.")

    targets = frame.groupby("patientId", sort=False)["Target"].nunique()
    if (targets > 1).any():
        raise AnnotationDataError("같은 patientId에 Target 0과 1이 함께 있습니다.")

    boxes: dict[str, list[ROI]] = {patient_id: [] for patient_id in frame["patientId"]}
    for patient_id, (x, y, width, height) in zip(frame.loc[positive, "patientId"], values.astype(int)):
        boxes[patient_id].append(ROI(int(x), int(y), int(x + width), int(y + height)))
    return {patient_id: tuple(items) for patient_id, items in boxes.items()}


def read_image_classes(source: CsvSource) -> dict[str, str]:
    """Read `stage_2_detailed_class_info.csv`, which repeats a row for every box."""
    frame = _read_csv(source, CLASS_COLUMNS).drop_duplicates(list(CLASS_COLUMNS))
    unknown = set(frame["class"]) - set(IMAGE_CLASSES)
    if unknown:
        raise AnnotationDataError(f"알 수 없는 영상 분류가 있습니다: {', '.join(sorted(map(str, unknown)))}")
    if frame["patientId"].duplicated().any():
        raise AnnotationDataError("같은 patientId에 서로 다른 영상 분류가 있습니다.")
    return dict(zip(frame["patientId"], frame["class"]))


def load_lesion_cases(labels: CsvSource, classes: CsvSource) -> dict[str, LesionCase]:
    """Join the label and class CSVs; only Lung Opacity images may have boxes."""
    boxes = read_lesion_boxes(labels)
    image_classes = read_image_classes(classes)
    if boxes.keys() != image_classes.keys():
        raise AnnotationDataError("두 CSV의 patientId 목록이 서로 다릅니다.")

    cases = {}
    for patient_id, items in boxes.items():
        image_class = image_classes[patient_id]
        if bool(items) != (image_class == LUNG_OPACITY):
            raise AnnotationDataError(f"{patient_id}: 박스 유무와 영상 분류가 맞지 않습니다.")
        cases[patient_id] = LesionCase(patient_id, image_class, items)
    return cases


def dicom_path(data_dir: str | Path, patient_id: str) -> Path:
    """RSNA DICOM files are named `<patientId>.dcm`."""
    if not patient_id or Path(patient_id).name != patient_id:
        raise ValueError("올바른 patientId가 아닙니다.")
    return Path(data_dir) / f"{patient_id}.dcm"


def boxes_fit_image(case: LesionCase, width: int, height: int) -> bool:
    """Check that every box lies inside an image of the given pixel size."""
    return all(box.right <= width and box.bottom <= height for box in case.boxes)


def draw_lesion_boxes(
    image: np.ndarray, boxes: tuple[ROI, ...] | list[ROI], selected: int | None = None
) -> np.ndarray:
    """Return an RGB copy of a uint8 grayscale or RGB image with numbered boxes.

    Box numbers start at 1 in the given order. `selected` is a zero-based index
    drawn in a highlight color. The input image is not modified.
    """
    if image.dtype != np.uint8 or image.ndim not in (2, 3) or image.size == 0:
        raise ValueError("Expected a non-empty uint8 grayscale or RGB image.")
    if image.ndim == 3 and image.shape[2] != 3:
        raise ValueError("Expected a non-empty uint8 grayscale or RGB image.")

    canvas = cv2.cvtColor(image, cv2.COLOR_GRAY2RGB) if image.ndim == 2 else image.copy()
    height, width = canvas.shape[:2]
    thickness = max(2, round(min(height, width) / 300))
    font_scale = max(0.5, min(height, width) / 800)

    for index, box in enumerate(boxes):
        color = SELECTED_BOX_COLOR if index == selected else BOX_COLOR
        cv2.rectangle(canvas, (box.left, box.top), (box.right - 1, box.bottom - 1), color, thickness)

        label = str(index + 1)
        (text_w, text_h), baseline = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, thickness)
        pad = thickness
        x0 = min(max(box.left, 0), max(0, width - text_w - 2 * pad))
        y0 = min(max(box.top, 0), max(0, height - text_h - baseline - 2 * pad))
        cv2.rectangle(canvas, (x0, y0), (x0 + text_w + 2 * pad, y0 + text_h + baseline + 2 * pad), color, -1)
        cv2.putText(
            canvas, label, (x0 + pad, y0 + pad + text_h), cv2.FONT_HERSHEY_SIMPLEX,
            font_scale, LABEL_TEXT_COLOR, thickness, cv2.LINE_AA,
        )
    return canvas
