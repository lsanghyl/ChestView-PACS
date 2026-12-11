import logging
from pathlib import Path

import cv2
import numpy as np
import streamlit as st
from services.session import require_login
from services.cases import get_cases as get_registered_cases
from services.storage import get_images, get_image_path
from pydicom.pixels import apply_modality_lut

from algorithms.canny import canny_edges
from services.annotations import (
    IMAGE_CLASSES,
    AnnotationDataError,
    boxes_fit_image,
    draw_lesion_boxes,
    load_lesion_cases,
)
from services.dicom_utils import DicomReadError, read_dicom
from services.roi import roi_statistics
from services.viewer_display import render_grayscale
from services.xray_classifier import MODEL_WEIGHTS, load_classifier, predict_xray, prepare_xray

user = require_login()
logger = logging.getLogger(__name__)
get_classifier = st.cache_resource(show_spinner=False)(load_classifier)
AI_RESULT_KEY = "review_ai_scores"
DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "rsna"
LABELS_CSV = DATA_DIR / "review_labels.csv"
CLASSES_CSV = DATA_DIR / "review_classes.csv"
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


def available_patient_ids(cases):
    registered = {}

    for item in get_registered_cases(user["id_token"]):
        patient_id = item.get("patient_id")
        if patient_id in cases:
            registered[patient_id] = item["case_id"]

    return registered


def clear_selection():
    st.session_state.pop("review_box", None)
    st.session_state.pop(AI_RESULT_KEY, None)


def show_ai_comparison(dataset, pixels, image_key):
    st.subheader("AI 영상 분석")
    st.caption(f"TorchXRayVision {MODEL_WEIGHTS} · 선택한 흉부 X-ray 전체를 분석합니다.")
    result = st.session_state.get(AI_RESULT_KEY)
    if result is not None and result[0] != image_key:
        st.session_state.pop(AI_RESULT_KEY)
        result = None

    if st.button("선택 영상 AI 분석 실행", key="review_run_ai"):
        st.session_state.pop(AI_RESULT_KEY, None)
        result = None
        try:
            model_input = prepare_xray(dataset, pixels)
        except (TypeError, ValueError) as exc:
            st.error(str(exc))
        else:
            try:
                with st.spinner("AI 모델이 선택 영상을 분석하는 중입니다."):
                    scores = predict_xray(get_classifier(), model_input)
                    result = (image_key, scores)
                    st.session_state[AI_RESULT_KEY] = result
            except Exception:
                logger.exception("Review AI inference failed")
                st.error("AI 분석을 완료하지 못했습니다. 모델과 가중치 상태를 확인하세요.")

    if result is None:
        return None

    scores = result[1]
    st.markdown("**AI 모델 점수 상위 3개**")
    for column, (label, score) in zip(st.columns(3), scores[:3]):
        column.metric(label.replace("_", " "), f"{score:.3f}")
    st.caption("영상 전체의 모델 점수입니다. 실제 진단에는 사용하지 않습니다.")
    return dict(scores).get("Lung Opacity")


st.title("영상 검토")
st.caption("선택한 영상의 AI 점수를 확인한 뒤 RSNA 참고 주석과 대조합니다.")

if not (LABELS_CSV.exists() and CLASSES_CSV.exists()):
    st.info("data/rsna/에 검토용 CSV 파일을 넣어 주세요.")
    st.stop()

try:
    cases = get_cases(
        LABELS_CSV.stat().st_mtime,
        CLASSES_CSV.stat().st_mtime
    )
    registered = available_patient_ids(cases)
except Exception:
    st.error("케이스 또는 병변 정보를 조회하지 못했습니다.")
    st.stop()

patient_ids = sorted(
    registered,
    key=lambda pid: (-len(cases[pid].boxes), pid)
)

if not patient_ids:
    st.info("등록된 RSNA 영상이 없습니다.")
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
    case_id = registered[patient_id]
    images = get_images(case_id, user["id_token"])

    image = next(
        (
            img for img in images
            if img.get("original_filename") == f"{patient_id}.dcm"
        ),
        None
    )

    if image is None:
        st.warning("해당 환자의 RSNA 등록 영상이 없습니다.")
        st.stop()

    source = get_image_path(
        case_id, image["image_id"], user["id_token"]
    )
    dataset, pixels = read_dicom(source)
    intensities = apply_modality_lut(pixels, dataset)
except (DicomReadError, OSError, ValueError, PermissionError) as exc:
    st.error(str(exc))
    st.stop()

lung_opacity = show_ai_comparison(dataset, pixels, (user["uid"], case_id, image["image_id"]))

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
    if lung_opacity is not None:
        st.metric("AI · Lung Opacity 점수", f"{lung_opacity:.3f}")
        st.caption("RSNA 참고 박스와 대조하는 영상 전체 점수입니다.")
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
