import streamlit as st

from services.auth import login, register
from services.session import (
    set_session,
    get_current_user,
    logout
)

st.set_page_config(
    page_title="ChestView PACS",
    page_icon="🩻",
    layout="wide"
)

st.title("ChestView PACS")
st.subheader("흉부 X-ray 병변 주석 및 공동 검토 시스템")

user = get_current_user()

if not user:
    login_tab, register_tab = st.tabs(
        ["로그인", "회원가입"]
    )

    with login_tab:
        with st.form("login_form"):
            email = st.text_input("이메일")
            password = st.text_input(
                "비밀번호",
                type="password"
            )

            submitted = st.form_submit_button(
                "로그인"
            )

            if submitted:
                if not email or not password:
                    st.warning(
                        "이메일과 비밀번호를 입력하세요."
                    )
                else:
                    try:
                        result = login(email, password)
                        set_session(result)
                        

                    except Exception as e:
                        st.error("로그인에 실패했습니다.")
                        st.exception(e)
                    else:
                        st.rerun()

    with register_tab:
        with st.form("register_form"):
            email = st.text_input("이메일")
            password = st.text_input(
                "비밀번호",
                type="password"
            )
            confirm = st.text_input(
                "비밀번호 확인",
                type="password"
            )

            submitted = st.form_submit_button(
                "회원가입"
            )

            if submitted:
                if not email or not password:
                    st.warning("모든 항목을 입력하세요.")

                elif len(password) < 8:
                    st.warning(
                        "비밀번호는 8자리 이상이어야 합니다."
                    )

                elif password != confirm:
                    st.warning(
                        "비밀번호가 일치하지 않습니다."
                    )

                else:
                    try:
                        register(email, password)
                        st.success(
                            "회원가입 완료! 로그인해 주세요."
                        )

                    except Exception:
                        st.error("회원가입에 실패했습니다.")

    st.stop()


# 로그인 성공 이후 화면

with st.sidebar:
    st.write("로그인 사용자")
    st.write(user["email"])

    if user["role"] == "admin":
        st.write("권한: 관리자")
    else:
        st.write("권한: 일반 사용자")

    if st.button("로그아웃"):
        logout()
        st.rerun()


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