import streamlit as st
from services.session import require_login

user = require_login()

st.title("케이스 관리")
st.info("구현 예정")