import streamlit as st

st.set_page_config(
    page_title="ChestView PACS",
    page_icon="🩻",
    layout="wide"
)

page = st.navigation([
    st.Page("pages/1_cases.py", title="검사 목록", url_path="cases"),
    st.Page("pages/2_viewer.py", title="영상 뷰어", default=True),
    st.Page("pages/3_review.py", title="검토 작업", url_path="review"),
])
page.run()
