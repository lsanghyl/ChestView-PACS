from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

import cv2
import numpy as np
import pandas as pd
from firebase_admin import firestore

from services import database, workflow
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
    image: np.ndarray,
    boxes: tuple[ROI, ...] | list[ROI],
    selected: int | None = None,
    colors: list[tuple[int, int, int]] | None = None,
) -> np.ndarray:
    """Return an RGB copy of a uint8 grayscale or RGB image with numbered boxes.

    Box numbers start at 1 in the given order. `selected` is a zero-based index.
    Without `colors` every box is red and the selected one yellow; with one RGB
    color per box, each box keeps its color and the selected one gets a
    thicker line. The input image is not modified.
    """
    if colors is not None and len(colors) != len(boxes):
        raise ValueError("박스마다 색이 하나씩 있어야 합니다.")
    if image.dtype != np.uint8 or image.ndim not in (2, 3) or image.size == 0:
        raise ValueError("Expected a non-empty uint8 grayscale or RGB image.")
    if image.ndim == 3 and image.shape[2] != 3:
        raise ValueError("Expected a non-empty uint8 grayscale or RGB image.")

    canvas = cv2.cvtColor(image, cv2.COLOR_GRAY2RGB) if image.ndim == 2 else image.copy()
    height, width = canvas.shape[:2]
    thickness = max(2, round(min(height, width) / 300))
    font_scale = max(0.5, min(height, width) / 800)

    for index, box in enumerate(boxes):
        if colors is None:
            color = SELECTED_BOX_COLOR if index == selected else BOX_COLOR
            line = thickness
        else:
            color = tuple(colors[index])
            line = thickness * 2 if index == selected else thickness
        cv2.rectangle(canvas, (box.left, box.top), (box.right - 1, box.bottom - 1), color, line)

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


def _jpeg(rgb: np.ndarray) -> bytes:
    """JPEG keeps a report with X-ray pictures small (PNG is several times larger)."""
    ok, encoded = cv2.imencode(".jpg", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        raise ValueError("JPEG로 바꾸지 못했습니다.")
    return encoded.tobytes()


def _fit(image: np.ndarray, size: int) -> np.ndarray:
    """Scale so the longer side is `size` px (up or down), keeping the aspect ratio."""
    height, width = image.shape[:2]
    scale = size / max(height, width)
    target = (max(1, round(width * scale)), max(1, round(height * scale)))
    return cv2.resize(image, target, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)


def report_images(
    image: np.ndarray,
    boxes: list[ROI],
    colors: list[tuple[int, int, int]],
    overview_size: int = 900,
    crop_size: int = 240,
) -> tuple[bytes, list[bytes]]:
    """JPEG pictures for a report: the whole image with colored boxes, and one crop per box."""
    rgb = cv2.cvtColor(image, cv2.COLOR_GRAY2RGB) if image.ndim == 2 else image
    overview = draw_lesion_boxes(rgb, boxes, colors=colors)
    if max(overview.shape[:2]) > overview_size:
        overview = _fit(overview, overview_size)
    crops = [_jpeg(_fit(rgb[box.top:box.bottom, box.left:box.right], crop_size)) for box in boxes]
    return _jpeg(overview), crops


# --- Firestore: reviewer-edited boxes -----------------------------------------
#
# Boxes live at `cases/{case_id}/annotations/{box_id}` once a review starts.
# Before that, the page shows the dataset (CSV) boxes read-only.
# Box numbers on screen follow the `order` field, starting at 1.


class BoxError(ValueError):
    """A lesion box is outside the image or has no area."""


@dataclass(frozen=True)
class ReviewBox:
    """One box on the review page. `box_id` is None for unsaved dataset boxes."""

    box_id: str | None
    roi: ROI
    source: str


def check_box(roi: ROI, width: int, height: int) -> ROI:
    """Make sure a box has integer edges, positive size, and lies inside the image."""
    edges = (roi.left, roi.top, roi.right, roi.bottom)
    if not all(isinstance(value, int) and not isinstance(value, bool) for value in edges):
        raise BoxError("박스 좌표는 정수여야 합니다.")
    if roi.width <= 0 or roi.height <= 0:
        raise BoxError("박스의 가로와 세로는 1픽셀 이상이어야 합니다.")
    if roi.left < 0 or roi.top < 0 or roi.right > width or roi.bottom > height:
        raise BoxError("박스가 영상 밖으로 나갔습니다.")
    return roi


def _box_fields(roi: ROI) -> dict:
    return {"left": roi.left, "top": roi.top, "right": roi.right, "bottom": roi.bottom}


def _roi(data: dict) -> ROI:
    return ROI(int(data["left"]), int(data["top"]), int(data["right"]), int(data["bottom"]))


def _saved_boxes(case_ref) -> list:
    docs = list(case_ref.collection("annotations").stream())
    return sorted(docs, key=lambda doc: (doc.to_dict().get("order", 0), doc.id))


def import_dataset_boxes(batch, case_ref, boxes, actor: dict) -> int:
    """Queue copies of the dataset boxes when a review starts; return how many."""
    for order, roi in enumerate(boxes, start=1):
        batch.set(case_ref.collection("annotations").document(), {
            **_box_fields(roi),
            "order": order,
            "source": "rsna",
            "created_by": actor["uid"],
            "updated_by": actor["uid"],
            "created_at": firestore.SERVER_TIMESTAMP,
            "updated_at": firestore.SERVER_TIMESTAMP,
        })
    return len(boxes)


def load_review_boxes(case_id: str, dataset_boxes, id_token: str) -> list[ReviewBox]:
    """Boxes to show: Firestore boxes once the review started, else the dataset boxes."""
    workflow.current_actor(id_token)
    ref = workflow.case_ref(case_id)
    case = workflow.load_case(ref)
    if not case.get("boxes_imported"):
        return [ReviewBox(None, roi, "rsna") for roi in dataset_boxes]
    return read_saved_boxes(ref)


def read_saved_boxes(case_ref) -> list[ReviewBox]:
    """Saved boxes of one case in on-screen order (no login check; callers do that)."""
    return [
        ReviewBox(doc.id, _roi(doc.to_dict()), doc.to_dict().get("source", "reviewer"))
        for doc in _saved_boxes(case_ref)
    ]


def _editable_case(case_id: str, id_token: str):
    actor = workflow.current_actor(id_token)
    ref = workflow.case_ref(case_id)
    case = workflow.load_case(ref)
    if not workflow.can_work_on(case, actor):
        raise PermissionError("검토 중인 케이스에서 배정된 검토자나 관리자만 박스를 고칠 수 있습니다.")
    return actor, ref


def _find_box(docs, box_id: str) -> tuple[int, object]:
    for number, doc in enumerate(docs, start=1):
        if doc.id == box_id:
            return number, doc
    raise BoxError("존재하지 않는 박스입니다.")


def add_box(case_id: str, roi: ROI, image_size: tuple[int, int], id_token: str) -> str:
    """Save a new reviewer box at the end of the list and return its id."""
    from services import history

    check_box(roi, *image_size)
    actor, ref = _editable_case(case_id, id_token)
    docs = _saved_boxes(ref)
    order = max((doc.to_dict().get("order", 0) for doc in docs), default=0) + 1

    box_ref = ref.collection("annotations").document()
    batch = database.get_db().batch()
    batch.set(box_ref, {
        **_box_fields(roi),
        "order": order,
        "source": "reviewer",
        "created_by": actor["uid"],
        "updated_by": actor["uid"],
        "created_at": firestore.SERVER_TIMESTAMP,
        "updated_at": firestore.SERVER_TIMESTAMP,
    })
    history.add_event(batch, ref, history.make_event(case_id, actor, history.BOX_ADD, {
        "box_id": box_ref.id, "box": len(docs) + 1, "roi": list(_box_fields(roi).values()),
    }))
    batch.commit()
    return box_ref.id


def update_box(case_id: str, box_id: str, roi: ROI, image_size: tuple[int, int], id_token: str) -> None:
    """Move or resize one saved box."""
    from services import history

    check_box(roi, *image_size)
    actor, ref = _editable_case(case_id, id_token)
    number, doc = _find_box(_saved_boxes(ref), box_id)
    before = _roi(doc.to_dict())
    if before == roi:
        raise BoxError("박스 위치가 바뀌지 않았습니다.")

    batch = database.get_db().batch()
    batch.update(doc.reference, {
        **_box_fields(roi), "updated_by": actor["uid"], "updated_at": firestore.SERVER_TIMESTAMP,
    })
    history.add_event(batch, ref, history.make_event(case_id, actor, history.BOX_EDIT, {
        "box_id": box_id,
        "box": number,
        "from": list(_box_fields(before).values()),
        "to": list(_box_fields(roi).values()),
    }))
    batch.commit()


def delete_box(case_id: str, box_id: str, id_token: str) -> None:
    """Delete one saved box together with its review opinion."""
    from services import history

    actor, ref = _editable_case(case_id, id_token)
    number, doc = _find_box(_saved_boxes(ref), box_id)

    batch = database.get_db().batch()
    batch.delete(doc.reference)
    batch.delete(ref.collection("opinions").document(box_id))
    history.add_event(batch, ref, history.make_event(case_id, actor, history.BOX_DELETE, {
        "box_id": box_id, "box": number, "roi": list(_box_fields(_roi(doc.to_dict())).values()),
    }))
    batch.commit()
