import streamlit as st
import pandas as pd

from services.session import require_login
from services.cases import (
    create_case,
    get_cases,
    filter_cases
)
from services.storage import upload_dicom, get_images


user = require_login()
is_admin = user["role"] == "admin"
id_token = user["id_token"]


STATUS_LABELS = {
    "all": "전체",
    "pending": "검토 대기",
    "in_review": "검토 중",
    "completed": "검토 완료"
}

SORT_LABELS = {
    "newest": "최신순",
    "oldest": "오래된 순"
}

STATUS_COLORS = {
    "검토 대기": "#B45309",
    "검토 중": "#2563EB",
    "검토 완료": "#15803D"
}


def reset_filters():
    st.session_state["case_keyword"] = ""
    st.session_state["case_status"] = "all"
    st.session_state["case_modality"] = "all"
    st.session_state["case_sort"] = "newest"


def format_datetime(values):
    return (
        pd.to_datetime(values, utc=True, errors="coerce")
        .dt.tz_convert("Asia/Seoul")
        .dt.strftime("%Y-%m-%d %H:%M")
        .fillna("-")
    )


def style_status(value):
    color = STATUS_COLORS.get(value, "#64748B")
    return f"color: {color}; font-weight: 600;"


# 페이지 헤더

st.title("케이스 관리")
st.caption("ChestView PACS / Case Management")
st.write("의료영상 케이스를 등록하고 검색 및 관리합니다.")


# 탭 구성

if is_admin:
    list_tab, create_tab, image_tab = st.tabs([
        "케이스 목록",
        "신규 케이스 등록",
        "의료영상 관리"
    ])
else:
    list_tab, image_tab = st.tabs([
        "케이스 목록",
        "의료영상 관리"
    ])


# 관리자 전용 케이스 등록

if is_admin:
    with create_tab:
        st.subheader("신규 케이스 등록")
        st.caption("비식별 환자 정보를 사용하여 케이스를 등록합니다.")

        with st.form("create_case_form", clear_on_submit=True):

            col1, col2 = st.columns(2)

            with col1:
                patient_id = st.text_input(
                    "비식별 환자 ID",
                    placeholder="환자 ID 입력"
                )

            with col2:
                modality = st.selectbox(
                    "영상 종류",
                    ["CR", "DX"]
                )

            title = st.text_input(
                "케이스 제목",
                placeholder="케이스 제목 입력"
            )

            description = st.text_area(
                "케이스 설명",
                placeholder="영상 및 검토 관련 설명 입력",
                height=150
            )

            submitted = st.form_submit_button(
                "케이스 등록",
                type="primary"
            )

            if submitted:
                if not patient_id.strip() or not title.strip():
                    st.warning("환자 ID와 제목을 입력하세요.")

                else:
                    try:
                        case_id = create_case(
                            patient_id,
                            title,
                            description,
                            modality,
                            id_token
                        )

                        st.success(
                            f"케이스 등록 완료: {case_id}"
                        )

                    except Exception:
                        st.error("케이스 등록에 실패했습니다.")


# 케이스 데이터 조회

try:
    cases = get_cases(id_token)

except Exception:
    st.error("케이스 목록을 불러오지 못했습니다.")
    st.stop()


# 케이스 목록

with list_tab:

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "전체 케이스",
        len(cases),
        border=True
    )

    col2.metric(
        "검토 대기",
        sum(c.get("status") == "pending" for c in cases),
        border=True
    )

    col3.metric(
        "검토 중",
        sum(c.get("status") == "in_review" for c in cases),
        border=True
    )

    col4.metric(
        "검토 완료",
        sum(c.get("status") == "completed" for c in cases),
        border=True
    )

    st.subheader("케이스 검색")

    with st.container(border=True):

        keyword = st.text_input(
            "검색어",
            placeholder="환자 ID 또는 케이스 제목",
            key="case_keyword"
        )

        col1, col2, col3 = st.columns(3)

        with col1:
            status = st.selectbox(
                "검토 상태",
                options=list(STATUS_LABELS.keys()),
                format_func=lambda x: STATUS_LABELS[x],
                key="case_status"
            )

        with col2:
            modality = st.selectbox(
                "영상 종류",
                options=["all", "CR", "DX"],
                format_func=lambda x: "전체" if x == "all" else x,
                key="case_modality"
            )

        with col3:
            sort_order = st.selectbox(
                "정렬",
                options=list(SORT_LABELS.keys()),
                format_func=lambda x: SORT_LABELS[x],
                key="case_sort"
            )

        st.button(
            "검색 조건 초기화",
            on_click=reset_filters
        )

    filtered_cases = filter_cases(
        cases,
        keyword=keyword,
        status=status,
        modality=modality,
        sort_order=sort_order
    )

    st.subheader("등록 케이스 목록")

    st.caption(
        f"전체 {len(cases)}건 중 "
        f"{len(filtered_cases)}건 검색됨"
    )

    if not filtered_cases:
        st.info("검색 조건에 맞는 케이스가 없습니다.")

    else:
        df = pd.DataFrame(filtered_cases)

        df = df[[
            "patient_id",
            "title",
            "modality",
            "status",
            "created_at"
        ]].copy()

        df["status"] = df["status"].map(
            lambda x: STATUS_LABELS.get(x, x)
        )

        df["created_at"] = format_datetime(df["created_at"])

        df = df.rename(columns={
            "patient_id": "환자 ID",
            "title": "케이스 제목",
            "modality": "영상 종류",
            "status": "검토 상태",
            "created_at": "등록 시간 (KST)"
        })

        styled_df = df.style.map(
            style_status,
            subset=["검토 상태"]
        )

        st.dataframe(
            styled_df,
            hide_index=True,
            width="stretch",
            height=420
        )


# 의료영상 관리

with image_tab:

    st.subheader("케이스별 의료영상 관리")
    st.caption("케이스에 등록된 의료영상을 조회하고 관리합니다.")

    if not cases:
        st.info("먼저 케이스를 등록하세요.")

    else:
        case_map = {
            case["case_id"]: case
            for case in cases
        }

        selected_case_id = st.selectbox(
            "케이스 선택",
            options=list(case_map.keys()),
            format_func=lambda cid: (
                f'{case_map[cid]["title"]} | '
                f'{case_map[cid]["patient_id"]}'
            ),
            key="image_management_case"
        )

        selected_case = case_map[selected_case_id]

        with st.container(border=True):

            st.markdown("### 선택된 케이스 정보")

            col1, col2, col3 = st.columns(3)

            col1.caption("케이스 제목")
            col1.write(selected_case.get("title", "-"))

            col2.caption("영상 종류")
            col2.write(selected_case.get("modality", "-"))

            col3.caption("검토 상태")
            col3.write(
                STATUS_LABELS.get(
                    selected_case.get("status"),
                    selected_case.get("status", "-")
                )
            )

            st.caption("비식별 환자 ID")
            st.code(
                selected_case.get("patient_id", "-"),
                language=None
            )

            if selected_case.get("description"):
                st.caption("케이스 설명")
                st.write(selected_case["description"])


        # 관리자 전용 영상 업로드

        if is_admin:
            with st.expander("DICOM 영상 업로드"):

                with st.form("dicom_upload_form"):

                    uploaded_file = st.file_uploader(
                        "DICOM 파일 선택",
                        type=["dcm", "dicom"]
                    )

                    st.caption(
                        "지원 형식: DCM, DICOM / 최대 50MB"
                    )

                    submitted = st.form_submit_button(
                        "영상 업로드",
                        type="primary"
                    )

                    if submitted:

                        if uploaded_file is None:
                            st.warning("파일을 선택하세요.")

                        else:
                            try:
                                image_id = upload_dicom(
                                    selected_case_id,
                                    uploaded_file,
                                    id_token
                                )

                                st.success(
                                    f"영상 등록 완료: {image_id}"
                                )

                            except ValueError as e:
                                st.error(str(e))

                            except Exception:
                                st.error("영상 등록에 실패했습니다.")


        # 등록 영상 조회

        st.subheader("등록된 의료영상")

        try:
            images = get_images(
                selected_case_id,
                id_token
            )

            st.caption(f"총 {len(images)}개 영상")

            if images:
                image_df = pd.DataFrame(images)

                image_df = image_df[[
                    "original_filename",
                    "modality",
                    "rows",
                    "columns",
                    "file_size",
                    "uploaded_at"
                ]].copy()

                image_df["file_size"] = (
                    image_df["file_size"] / (1024 * 1024)
                ).round(2)

                image_df["uploaded_at"] = format_datetime(
                    image_df["uploaded_at"]
                )

                image_df = image_df.rename(columns={
                    "original_filename": "파일명",
                    "modality": "영상 종류",
                    "rows": "높이 (px)",
                    "columns": "너비 (px)",
                    "file_size": "용량 (MB)",
                    "uploaded_at": "등록 시간 (KST)"
                })

                st.dataframe(
                    image_df,
                    hide_index=True,
                    width="stretch"
                )

                st.page_link(
                    "pages/2_viewer.py",
                    label="의료영상 뷰어로 이동",
                    icon=":material/monitor:"
                )

            else:
                st.info("등록된 의료영상이 없습니다.")

        except Exception:
            st.error("의료영상 정보를 불러오지 못했습니다.")