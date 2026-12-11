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

st.title("케이스 관리")

# 관리자 전용 케이스 등록
if user["role"] == "admin":

    with st.expander("새 케이스 등록"):

        with st.form("create_case_form", clear_on_submit=True):

            patient_id = st.text_input("비식별 환자 ID")
            title = st.text_input("케이스 제목")
            description = st.text_area("케이스 설명")

            modality = st.selectbox(
                "영상 종류",
                ["CR", "DX"]
            )

            submitted = st.form_submit_button("케이스 등록")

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
                            user["id_token"]
                        )

                        st.success(f"케이스 등록 완료: {case_id}")

                    except Exception as e:
                        st.error("케이스 등록에 실패했습니다.")

st.divider()

# 케이스 목록
st.subheader("케이스 목록")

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


def reset_filters():
    st.session_state["case_keyword"] = ""
    st.session_state["case_status"] = "all"
    st.session_state["case_modality"] = "all"
    st.session_state["case_sort"] = "newest"


keyword = st.text_input(
    "케이스 검색",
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

try:
    cases = get_cases(user["id_token"])

    filtered_cases = filter_cases(
        cases,
        keyword=keyword,
        status=status,
        modality=modality,
        sort_order=sort_order
    )

    st.caption(
        f"전체 {len(cases)}건 중 "
        f"{len(filtered_cases)}건 검색됨"
    )

    if not filtered_cases:
        st.info("검색 조건에 맞는 케이스가 없습니다.")

    else:
        df = pd.DataFrame(filtered_cases)

        columns = [
            "patient_id",
            "title",
            "modality",
            "status",
            "created_at"
        ]

        df = df[columns].copy()

        df["status"] = df["status"].map(
            lambda x: STATUS_LABELS.get(x, x)
        )

        df = df.rename(columns={
            "patient_id": "환자 ID",
            "title": "케이스 제목",
            "modality": "영상 종류",
            "status": "검토 상태",
            "created_at": "등록 시간"
        })

        st.dataframe(
            df,
            hide_index=True,
            use_container_width=True
        )

except Exception:
    st.error("케이스 목록을 불러오지 못했습니다.")

st.divider()
st.subheader("케이스별 의료영상 관리")

try:
    available_cases = get_cases(user["id_token"])

    if available_cases:

        case_map = {
            case["case_id"]: case
            for case in available_cases
        }

        selected_case_id = st.selectbox(
            "케이스 선택",
            options=list(case_map.keys()),
            format_func=lambda cid: (
                f'{case_map[cid]["patient_id"]} - '
                f'{case_map[cid]["title"]}'
            )
        )

        # 관리자 전용 업로드
        if user["role"] == "admin":

            with st.form("dicom_upload_form"):

                uploaded_file = st.file_uploader(
                    "DICOM 파일 선택",
                    type=["dcm", "dicom"]
                )

                submitted = st.form_submit_button(
                    "영상 업로드"
                )

                if submitted:

                    if uploaded_file is None:
                        st.warning("파일을 선택하세요.")

                    else:
                        try:
                            image_id = upload_dicom(
                                selected_case_id,
                                uploaded_file,
                                user["id_token"]
                            )

                            st.success(
                                f"영상 등록 완료: {image_id}"
                            )

                        except ValueError as e:
                            st.error(str(e))

                        except Exception:
                            st.error("영상 등록에 실패했습니다.")

        # 영상 목록 조회
        st.subheader("등록된 의료영상")

        images = get_images(
            selected_case_id,
            user["id_token"]
        )

        if images:
            image_df = pd.DataFrame(images)

            st.dataframe(
                image_df[[
                    "original_filename",
                    "modality",
                    "rows",
                    "columns",
                    "file_size",
                    "uploaded_at"
                ]],
                hide_index=True,
                use_container_width=True
            )

        else:
            st.info("등록된 의료영상이 없습니다.")

    else:
        st.info("먼저 케이스를 등록하세요.")

except Exception:
    st.error("의료영상 정보를 불러오지 못했습니다.")