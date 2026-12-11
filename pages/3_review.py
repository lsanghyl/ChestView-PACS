from pathlib import Path

import cv2
import numpy as np
import streamlit as st
from services.session import require_login
from pydicom.pixels import apply_modality_lut

from algorithms.canny import canny_edges
from services.annotations import (
    IMAGE_CLASSES,
    AnnotationDataError,
    boxes_fit_image,
    dicom_path,
    draw_lesion_boxes,
    load_lesion_cases,
)
from services.dicom_utils import DicomReadError, read_dicom
from services.roi import roi_statistics
from services.viewer_display import render_grayscale

user = require_login()
DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "originals"
LABELS_CSV = DATA_DIR / "stage_2_train_labels.csv"
CLASSES_CSV = DATA_DIR / "stage_2_detailed_class_info.csv"
EDGE_COLOR = (0, 230, 255)
CLASS_NAMES = {
    "Lung Opacity": "폐렴 의심 음영 (Lung Opacity)",
    "No Lung Opacity / Not Normal": "음영 없음 · 비정상 (No Lung Opacity / Not Normal)",
    "Normal": "정상 (Normal)",
}
SHORT_CLASS_NAMES = {
    "Lung Opacity": "폐렴 의심",
    "No Lung Opacity / Not Normal": "기타 비정상",
    "Normal": "정상",
}


@st.cache_data(show_spinner="병변 주석 CSV를 읽는 중입니다.")
def get_cases(labels_mtime: float, classes_mtime: float):
    return load_lesion_cases(LABELS_CSV, CLASSES_CSV)


def available_patient_ids(cases) -> list[str]:
    """Local DICOMs that have CSV rows, images with more boxes first."""
    ids = [path.stem for path in DATA_DIR.glob("*.dcm") if path.stem in cases]
    return sorted(ids, key=lambda pid: (-len(cases[pid].boxes), pid))


def clear_selection():
    st.session_state.pop("review_box", None)


st.title("영상 검토")
st.caption("RSNA Pneumonia Detection 데이터셋의 폐렴 의심 영역(Bounding Box)을 확인합니다.")

if not (LABELS_CSV.exists() and CLASSES_CSV.exists()):
    st.info(
        "`data/originals/`에 `stage_2_train_labels.csv`와 "
        "`stage_2_detailed_class_info.csv`를 넣어 주세요."
    )
    st.stop()

try:
    cases = get_cases(LABELS_CSV.stat().st_mtime, CLASSES_CSV.stat().st_mtime)
except AnnotationDataError as exc:
    st.error(str(exc))
    st.stop()

patient_ids = available_patient_ids(cases)
if not patient_ids:
    st.info("`data/originals/`에 `stage_2_train_images`의 DICOM 파일(`<patientId>.dcm`)을 넣어 주세요.")
    st.stop()

class_filter = st.multiselect(
    "영상 분류", IMAGE_CLASSES, default=list(IMAGE_CLASSES),
    format_func=CLASS_NAMES.get, on_change=clear_selection,
)
patient_ids = [patient_id for patient_id in patient_ids if cases[patient_id].image_class in class_filter]
if not patient_ids:
    st.warning("선택한 분류에 해당하는 영상이 없습니다.")
    st.stop()

patient_id = st.selectbox(
    f"검토할 영상 ({len(patient_ids)}장)", patient_ids,
    format_func=lambda pid: f"{pid} · 박스 {len(cases[pid].boxes)}개",
    on_change=clear_selection,
)
case = cases[patient_id]

try:
    dataset, pixels = read_dicom(dicom_path(DATA_DIR, patient_id))
    intensities = apply_modality_lut(pixels, dataset)
except DicomReadError as exc:
    st.error(str(exc))
    st.stop()

height, width = pixels.shape
if not boxes_fit_image(case, width, height):
    st.error("CSV 박스가 영상 크기를 벗어납니다. 영상과 CSV가 같은 데이터셋인지 확인하세요.")
    st.stop()

info = st.columns(3)
info[0].metric("영상 분류", SHORT_CLASS_NAMES[case.image_class], help=case.image_class)
info[1].metric("병변 박스", f"{len(case.boxes)}개")
info[2].metric("촬영 방향", str(dataset.get("ViewPosition", "-")) or "-")

minimum, maximum = float(intensities.min()), float(intensities.max())
display = render_grayscale(
    intensities, (minimum + maximum) / 2, max(1e-6, maximum - minimum), 0,
    dataset.PhotometricInterpretation == "MONOCHROME1",
)

with st.expander("Canny 경계 보조 보기"):
    show_edges = st.toggle("경계 겹쳐 보기", key="review_canny")
    sigma_col, low_col, high_col = st.columns(3)
    sigma = sigma_col.slider("σ (px)", 0.0, 3.0, 1.5, 0.25, disabled=not show_edges)
    low = low_col.slider("낮은 임계값", 0, 100, 10, disabled=not show_edges)
    high = high_col.slider("높은 임계값", 0, 100, 30, disabled=not show_edges)
    if show_edges and low > high:
        st.warning("낮은 임계값은 높은 임계값보다 클 수 없습니다.")
        show_edges = False
    st.caption("Canny는 폐렴 판별이 아니라 박스 안 구조를 확인하는 보조 화면입니다.")

overlay = cv2.cvtColor(display, cv2.COLOR_GRAY2RGB)
if show_edges:
    overlay[canny_edges(intensities, low, high, sigma) > 0] = EDGE_COLOR

selected = st.session_state.get("review_box")
image_col, detail_col = st.columns([3, 2])
with image_col:
    st.image(draw_lesion_boxes(overlay, case.boxes, selected), width="stretch")
    st.caption(f"원본 크기 (가로 × 세로) · {width} × {height} px")

with detail_col:
    st.subheader("병변 박스")
    if not case.has_lesion:
        st.info("이 영상에는 데이터셋 병변 박스가 없습니다.")
    else:
        st.dataframe(
            {
                "번호": [index + 1 for index in range(len(case.boxes))],
                "좌상단 (x, y)": [f"({box.left}, {box.top})" for box in case.boxes],
                "크기 (가로 × 세로)": [f"{box.width} × {box.height}" for box in case.boxes],
            },
            hide_index=True,
        )
        choice = st.radio(
            "자세히 볼 박스",
            [None, *range(len(case.boxes))],
            format_func=lambda index: "선택 안 함" if index is None else f"박스 {index + 1}",
            horizontal=True,
            key="review_box",
        )
        if choice is not None:
            box = case.boxes[choice]
            stats = roi_statistics(pixels, box)
            mean_col, variance_col = st.columns(2)
            mean_col.metric("평균", f"{stats.mean:,.2f}")
            variance_col.metric("분산 (모분산)", f"{stats.variance:,.2f}")
            crop = overlay[box.top:box.bottom, box.left:box.right]
            st.image(crop, caption=f"박스 {choice + 1} 확대", width="stretch")
            if show_edges:
                edge_ratio = float(np.mean(np.all(crop == EDGE_COLOR, axis=-1)))
                st.caption(f"박스 안 경계 픽셀 비율 · {edge_ratio * 100:.2f}%")