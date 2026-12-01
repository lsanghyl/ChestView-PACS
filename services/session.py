import streamlit as st

from services.auth import verify_token
from services.users import ensure_user, get_user_role


def set_session(result):
    decoded = verify_token(result["idToken"])

    uid = decoded["uid"]
    email = decoded["email"]

    ensure_user(uid, email)

    st.session_state["user"] = {
        "uid": uid,
        "email": email,
        "id_token": result["idToken"]
    }


def get_current_user():
    user = st.session_state.get("user")

    if not user:
        return None

    try:
        decoded = verify_token(user["id_token"])

        role = get_user_role(decoded["uid"])

        if role not in ("admin", "user"):
            logout()
            return None

        return {
            "uid": decoded["uid"],
            "email": decoded["email"],
            "role": role
        }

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