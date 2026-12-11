import streamlit as st

from services.auth import verify_token
from services.users import ensure_user, get_user


def set_session(result):
    decoded = verify_token(result["idToken"])

    profile = ensure_user(
        decoded["uid"],
        decoded["email"]
    )

    st.session_state["user"] = {
        "uid": decoded["uid"],
        "email": decoded["email"],
        "id_token": result["idToken"],
        "role": profile["role"]
    }


def get_current_user():
    user = st.session_state.get("user")

    if not user:
        return None

    if not user.get("id_token"):
        logout()
        return None

    try:
        decoded = verify_token(user["id_token"])
        profile = get_user(decoded["uid"])

        if not profile:
            logout()
            return None

        user["role"] = profile["role"]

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


def require_role(*allowed_roles):
    user = require_login()

    if user["role"] not in allowed_roles:
        st.error("접근 권한이 없습니다.")
        st.stop()

    return user


def require_admin():
    return require_role("admin")