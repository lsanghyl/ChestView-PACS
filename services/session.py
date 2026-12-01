import streamlit as st

from services.auth import verify_token


def set_session(result):
    decoded = verify_token(result["idToken"])

    st.session_state["user"] = {
        "uid": decoded["uid"],
        "email": decoded["email"],
        "id_token": result["idToken"]
    }


def get_current_user():
    user = st.session_state.get("user")

    if not user:
        return None

    try:
        verify_token(user["id_token"])
        return user
    except Exception:
        logout()
        return None


def logout():
    st.session_state.pop("user", None)


def require_login():
    user = get_current_user()

    if not user:
        st.warning("로그인이 필요한 페이지입니다.")
        st.stop()

    return user