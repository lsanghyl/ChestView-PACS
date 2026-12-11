import streamlit as st

from services.cases import get_cases
from services.auth import login, register
from services.session import (
    set_session,
    get_current_user,
    logout
)

st.set_page_config(
    page_title="ChestView PACS",
    page_icon="🩻",
    layout="wide",
    initial_sidebar_state="expanded"
)


def login_page():
    left, center, right = st.columns([1, 1.2, 1])

    with center:
        st.markdown("# ChestView PACS")
        st.caption("MEDICAL IMAGING & REVIEW SYSTEM")
        st.write("흉부 의료영상 관리 및 공동 검토 시스템")
        st.divider()

        login_tab, register_tab = st.tabs(
            ["로그인", "회원가입"]
        )

        with login_tab:
            with st.form("login_form", border=False):
                email = st.text_input(
                    "이메일",
                    placeholder="이메일을 입력하세요."
                )

                password = st.text_input(
                    "비밀번호",
                    type="password",
                    placeholder="비밀번호를 입력하세요."
                )

                submitted = st.form_submit_button(
                    "로그인",
                    type="primary",
                    use_container_width=True
                )

                if submitted:
                    if not email or not password:
                        st.warning("이메일과 비밀번호를 입력하세요.")
                    else:
                        try:
                            result = login(email.strip(), password)
                            set_session(result)
                        except Exception:
                            st.error(
                                "로그인에 실패했습니다. "
                                "이메일과 비밀번호를 확인하세요."
                            )
                        else:
                            st.rerun()

        with register_tab:
            with st.form("register_form", border=False):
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
                    "회원가입",
                    type="primary",
                    use_container_width=True
                )

                if submitted:
                    if not email or not password or not confirm:
                        st.warning("모든 항목을 입력하세요.")

                    elif len(password) < 8:
                        st.warning("비밀번호는 8자리 이상이어야 합니다.")

                    elif password != confirm:
                        st.warning("비밀번호가 일치하지 않습니다.")

                    else:
                        try:
                            register(email.strip(), password)
                            st.success(
                                "회원가입 완료! 로그인해 주세요."
                            )
                        except Exception:
                            st.error("회원가입에 실패했습니다.")

        st.divider()
        st.caption("2026 PBL Term Project · ChestView PACS")


def home_page():
    st.title("대시보드")
    st.caption("ChestView PACS / Overview")

    st.write("흉부 의료영상 관리 및 공동 검토 현황")

    user = get_current_user()

    if not user:
        st.rerun()

    try:
        cases = get_cases(user["id_token"])

        total = len(cases)

        pending = sum(
            case.get("status") == "pending"
            for case in cases
        )

        in_review = sum(
            case.get("status") == "in_review"
            for case in cases
        )

        completed = sum(
            case.get("status") == "completed"
            for case in cases
        )

        col1, col2, col3, col4 = st.columns(4)

        col1.metric("전체 케이스", total, border=True)
        col2.metric("검토 대기", pending, border=True)
        col3.metric("검토 중", in_review, border=True)
        col4.metric("검토 완료", completed, border=True)

    except Exception:
        st.warning("케이스 현황을 불러오지 못했습니다.")

    st.divider()

    st.subheader("주요 기능")

    col1, col2, col3 = st.columns(3)

    with col1:
        with st.container(border=True):
            st.markdown("### 케이스 관리")
            st.write("의료영상 등록, 저장, 검색 및 조회")
            st.page_link(
                "pages/1_cases.py",
                label="케이스 관리 바로가기",
                icon=":material/folder_open:"
            )

    with col2:
        with st.container(border=True):
            st.markdown("### 의료영상 분석")
            st.write("DICOM 뷰어, 영상처리 및 ROI 분석")
            st.page_link(
                "pages/2_viewer.py",
                label="의료영상 뷰어 바로가기",
                icon=":material/monitor:"
            )

    with col3:
        with st.container(border=True):
            st.markdown("### 영상 검토")
            st.write("병변 주석, 검토 기록 및 이력 관리")
            st.page_link(
                "pages/3_review.py",
                label="영상 검토 바로가기",
                icon=":material/assignment:"
            )

    st.divider()

    st.info(
        "본 시스템은 교육 및 연구 목적으로 개발된 "
        "프로토타입이며 실제 의료 진단에 사용하지 않습니다."
    )

    st.caption("2026 PBL Term Project · ChestView PACS")


user = get_current_user()

if not user:
    navigation = st.navigation(
        [
            st.Page(
                login_page,
                title="로그인",
                default=True
            )
        ],
        position="hidden"
    )

else:
    with st.sidebar:
        with st.container():
            st.markdown("## ChestView")
            st.caption("MEDICAL IMAGING PACS")

        st.divider()

        st.caption("로그인 계정")
        st.write(user["email"])

        role = (
            "관리자"
            if user["role"] == "admin"
            else "일반 사용자"
        )

        st.caption(f"접근 권한 · {role}")

        if st.button(
            "로그아웃",
            use_container_width=True
        ):
            logout()
            st.rerun()

        st.divider()

    navigation = st.navigation([
        st.Page(
            home_page,
            title="홈",
            icon=":material/home:",
            default=True
        ),
        st.Page(
            "pages/1_cases.py",
            title="케이스 관리",
            icon=":material/folder_open:",
            url_path="cases"
        ),
        st.Page(
            "pages/2_viewer.py",
            title="의료영상 뷰어",
            icon=":material/monitor:",
            url_path="viewer"
        ),
        st.Page(
            "pages/3_review.py",
            title="영상 검토",
            icon=":material/assignment:",
            url_path="review"
        )
    ])

navigation.run()