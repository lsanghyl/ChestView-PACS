import numpy as np
import streamlit as st
from pydicom.pixels import apply_modality_lut

from services.dicom_utils import DicomReadError, read_dicom
from services.viewer_display import get_viewport, render_grayscale


def reset_view():
    for key in (
        "viewer_zoom", "viewer_pan_x", "viewer_pan_y",
        "viewer_center", "viewer_width", "viewer_brightness",
    ):
        st.session_state.pop(key, None)


st.title("DICOM 뷰어")
uploaded_file = st.file_uploader(
    "로컬 DICOM 파일 선택", type=["dcm", "dicom"], on_change=reset_view
)
if uploaded_file is None:
    st.stop()

try:
    dataset, pixels = read_dicom(uploaded_file)
except DicomReadError as exc:
    st.error(str(exc))
    st.stop()

height, width = pixels.shape

try:
    intensities = apply_modality_lut(pixels, dataset)
    minimum, maximum = float(intensities.min()), float(intensities.max())
    if not np.isfinite([minimum, maximum]).all():
        raise ValueError("Non-finite intensities")
except (AttributeError, IndexError, KeyError, TypeError, ValueError):
    st.error("DICOM의 픽셀 값 변환 정보를 읽을 수 없습니다.")
    st.stop()

zoom = st.slider("확대·축소", 0.5, 4.0, 1.0, 0.25, key="viewer_zoom", format="%.2fx")
horizontal, vertical = st.columns(2)
pan_x = horizontal.slider("가로 이동", -100, 100, 0, key="viewer_pan_x", disabled=zoom <= 1)
pan_y = vertical.slider("세로 이동", -100, 100, 0, key="viewer_pan_y", disabled=zoom <= 1)
st.button("뷰어 초기화", on_click=reset_view)

with st.expander("Windowing 및 밝기", expanded=True):
    center_col, width_col = st.columns(2)
    center = center_col.number_input(
        "윈도우 중심", value=(minimum + maximum) / 2, key="viewer_center"
    )
    window_width = width_col.number_input(
        "윈도우 폭", min_value=0.01, value=max(0.01, maximum - minimum), key="viewer_width"
    )
    brightness = st.slider("밝기", -255, 255, 0, key="viewer_brightness")
    display = render_grayscale(
        intensities, center, window_width, brightness,
        inverted=dataset.PhotometricInterpretation == "MONOCHROME1",
    )

viewport = get_viewport(width, height, zoom, pan_x, pan_y)
st.image(viewport.render(display), caption="원본 DICOM")
st.caption(f"원본 크기 (가로 × 세로) · {width} × {height} px")
