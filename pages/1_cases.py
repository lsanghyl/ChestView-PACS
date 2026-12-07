import streamlit as st
import pandas as pd

from services.session import require_login
from services.cases import create_case, get_cases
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

try:
    cases = get_cases(user["id_token"])

    if not cases:
        st.info("등록된 케이스가 없습니다.")

    else:
        df = pd.DataFrame(cases)

        columns = [
            "patient_id",
            "title",
            "modality",
            "status",
            "created_at"
        ]

        st.dataframe(
            df[columns],
            hide_index=True,
            use_container_width=True
        )

except Exception as e:
    st.error("케이스 목록을 불러오지 못했습니다.")
    st.exception(e)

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