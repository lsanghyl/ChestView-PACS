import streamlit as st
from services.session import require_login

user = require_login()

st.title("영상 검토")
st.info("구현 예정")