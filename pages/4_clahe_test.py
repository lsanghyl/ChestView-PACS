import streamlit as st
import numpy as np
import pydicom
import cv2
import pandas as pd

from pathlib import Path
from pydicom.pixels import (
    apply_modality_lut,
    apply_voi_lut
)

from services.session import require_login
from services.cases import get_cases
from services.storage import get_images
from algorithms.clahe import apply_clahe


user = require_login()

st.title("CLAHE 영상처리 실험")
st.caption("대비 제한 적응형 히스토그램 평활화")

BASE_DIR = Path(__file__).resolve().parent.parent


# 1. 케이스 선택

cases = get_cases(user["id_token"])

if not cases:
    st.info("등록된 케이스가 없습니다.")
    st.stop()

case_map = {
    case["case_id"]: case
    for case in cases
}

case_id = st.selectbox(
    "케이스 선택",
    options=list(case_map.keys()),
    format_func=lambda cid: (
        f'{case_map[cid]["patient_id"]} - '
        f'{case_map[cid]["title"]}'
    )
)


# 2. 의료영상 선택

images = get_images(
    case_id,
    user["id_token"]
)

if not images:
    st.info("등록된 의료영상이 없습니다.")
    st.stop()

image_map = {
    image["image_id"]: image
    for image in images
}

image_id = st.selectbox(
    "의료영상 선택",
    options=list(image_map.keys()),
    format_func=lambda iid: (
        image_map[iid]["original_filename"]
        + " - " + iid[:8]
    )
)

metadata = image_map[image_id]

file_path = (
    BASE_DIR / metadata["file_path"]
).resolve()

if not file_path.is_relative_to(
    (BASE_DIR / "data" / "originals").resolve()
):
    st.error("잘못된 영상 경로입니다.")
    st.stop()

if not file_path.is_file():
    st.error("영상 파일을 찾을 수 없습니다.")
    st.stop()


# 3. DICOM 영상 전처리

try:
    dataset = pydicom.dcmread(str(file_path))

    pixels = dataset.pixel_array

    pixels = apply_modality_lut(
        pixels,
        dataset
    )

    pixels = apply_voi_lut(
        pixels,
        dataset
    )

    if pixels.ndim != 2:
        st.error("2차원 흑백 영상만 지원합니다.")
        st.stop()

    original = cv2.normalize(
        pixels.astype(np.float32),
        None,
        0,
        255,
        cv2.NORM_MINMAX,
        dtype=cv2.CV_8U
    )

    if dataset.get(
        "PhotometricInterpretation"
    ) == "MONOCHROME1":
        original = 255 - original

except Exception:
    st.error("DICOM 영상을 불러오지 못했습니다.")
    st.stop()


# 4. CLAHE 파라미터 설정

st.divider()
st.subheader("CLAHE 파라미터")

col1, col2 = st.columns(2)

with col1:
    clip_limit = st.slider(
        "Clip Limit",
        min_value=0.5,
        max_value=10.0,
        value=2.0,
        step=0.5
    )

with col2:
    tile_size = st.select_slider(
        "Tile Grid Size",
        options=[2, 4, 8, 16, 32],
        value=8
    )


# 5. CLAHE 적용

processed = apply_clahe(
    original,
    clip_limit=clip_limit,
    tile_grid_size=(tile_size, tile_size)
)


# 6. 원본 및 처리 영상 비교

st.divider()
st.subheader("영상처리 전후 비교")

col1, col2 = st.columns(2)

with col1:
    st.image(
        original,
        caption="처리 전",
        use_container_width=True
    )

with col2:
    st.image(
        processed,
        caption="CLAHE 적용 후",
        use_container_width=True
    )


# 7. 영상 통계 비교

st.divider()
st.subheader("영상 통계 비교")

statistics = pd.DataFrame({
    "측정 항목": [
        "평균 밝기",
        "표준편차",
        "최소 밝기",
        "최대 밝기"
    ],
    "처리 전": [
        original.mean(),
        original.std(),
        original.min(),
        original.max()
    ],
    "처리 후": [
        processed.mean(),
        processed.std(),
        processed.min(),
        processed.max()
    ]
})

st.dataframe(
    statistics.round(2),
    hide_index=True,
    use_container_width=True
)


# 8. 히스토그램 비교

st.subheader("히스토그램 비교")

hist_original = np.bincount(
    original.ravel(),
    minlength=256
)

hist_processed = np.bincount(
    processed.ravel(),
    minlength=256
)

histogram = pd.DataFrame({
    "Pixel Intensity": np.arange(256),
    "Original": hist_original,
    "CLAHE": hist_processed
})

st.line_chart(
    histogram.set_index("Pixel Intensity")
)