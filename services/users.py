from firebase_admin import firestore
from services.database import get_db


def get_user(uid):
    db = get_db()
    doc = db.collection("users").document(uid).get()

    if doc.exists:
        return doc.to_dict()

    return None


def ensure_user(uid, email):
    db = get_db()
    ref = db.collection("users").document(uid)

    try:
        ref.create({
            "email": email,
            "role": "user",
            "created_at": firestore.SERVER_TIMESTAMP
        })
    except Exception:
        # 이미 생성된 사용자라면 기존 정보 유지
        if not ref.get().exists:
            raise

    return get_user(uid)


def get_user_role(uid):
    user = get_user(uid)

    if user:
        return user.get("role")

    return None