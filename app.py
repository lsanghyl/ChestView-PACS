import streamlit as st

st.set_page_config(
    page_title="ChestView PACS",
    page_icon="🩻",
    layout="wide"
)

st.title("ChestView PACS")
st.subheader("흉부 X-ray 병변 주석 및 공동 검토 시스템")

st.info("교육용 웹 PACS 프로토타입")

st.divider()

col1, col2, col3 = st.columns(3)

with col1:
    st.header("케이스 관리")
    st.write("의료영상 등록, 저장, 검색 및 조회")

with col2:
    st.header("영상 분석")
    st.write("DICOM 뷰어, 영상처리 및 ROI 분석")

with col3:
    st.header("영상 검토")
    st.write("병변 주석, 검토 기록 및 이력 관리")

st.divider()

st.caption("2026 PBL Term Project | ChestView PACS")