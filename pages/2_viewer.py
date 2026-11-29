import numpy as np
import streamlit as st

from services.dicom_utils import DicomReadError, read_dicom
from services.viewer_display import apply_viewport


def reset_view():
    for key in ("viewer_zoom", "viewer_pan_x", "viewer_pan_y"):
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

zoom = st.slider("확대·축소", 0.5, 4.0, 1.0, 0.25, key="viewer_zoom", format="%.2fx")
horizontal, vertical = st.columns(2)
pan_x = horizontal.slider("가로 이동", -100, 100, 0, key="viewer_pan_x", disabled=zoom <= 1)
pan_y = vertical.slider("세로 이동", -100, 100, 0, key="viewer_pan_y", disabled=zoom <= 1)
st.button("뷰어 초기화", on_click=reset_view)

# Scale a display copy to 8 bits while keeping the stored pixels available for ROI.
display = pixels.astype(np.float64)
minimum = display.min()
maximum = display.max()
if maximum > minimum:
    display = (display - minimum) * (255 / (maximum - minimum))
else:
    display.fill(0)

display = display.astype(np.uint8)
if dataset.PhotometricInterpretation == "MONOCHROME1":
    display = 255 - display

st.image(apply_viewport(display, zoom, pan_x, pan_y), caption="원본 DICOM")
st.caption(f"원본 크기 (가로 × 세로) · {width} × {height} px")
