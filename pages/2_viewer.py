import numpy as np
import streamlit as st

from services.dicom_utils import DicomReadError, read_dicom


st.title("DICOM 뷰어")
uploaded_file = st.file_uploader("로컬 DICOM 파일 선택", type=["dcm", "dicom"])
if uploaded_file is None:
    st.stop()

try:
    dataset, pixels = read_dicom(uploaded_file)
except DicomReadError as exc:
    st.error(str(exc))
    st.stop()

height, width = pixels.shape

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

st.image(display, caption="원본 DICOM")
st.caption(f"원본 크기 (가로 × 세로) · {width} × {height} px")
