import streamlit as st
import pandas as pd

from services.session import require_login
from services.cases import create_case, get_cases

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