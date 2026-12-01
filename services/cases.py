from firebase_admin import firestore

from services.database import get_db
from services.auth import verify_token
from services.users import get_user


def create_case(
    patient_id,
    title,
    description,
    modality,
    id_token
):
    decoded = verify_token(id_token)
    uid = decoded["uid"]

    profile = get_user(uid)

    if not profile or profile.get("role") != "admin":
        raise PermissionError("케이스 등록 권한이 없습니다.")

    patient_id = patient_id.strip()
    title = title.strip()

    if not patient_id or not title:
        raise ValueError("환자 ID와 제목은 필수입니다.")

    db = get_db()
    ref = db.collection("cases").document()

    data = {
        "case_id": ref.id,
        "patient_id": patient_id,
        "title": title,
        "description": description,
        "modality": modality,
        "status": "pending",
        "assigned_to": None,
        "created_by": uid,
        "created_at": firestore.SERVER_TIMESTAMP,
        "updated_at": firestore.SERVER_TIMESTAMP
    }

    ref.set(data)

    return ref.id


def get_cases(id_token):
    decoded = verify_token(id_token)
    profile = get_user(decoded["uid"])

    if not profile or profile.get("role") not in ("admin", "user"):
        raise PermissionError("케이스 조회 권한이 없습니다.")

    db = get_db()

    docs = (
        db.collection("cases")
        .order_by(
            "created_at",
            direction=firestore.Query.DESCENDING
        )
        .stream()
    )

    return [doc.to_dict() for doc in docs]


def get_case(case_id, id_token):
    decoded = verify_token(id_token)
    profile = get_user(decoded["uid"])

    if not profile or profile.get("role") not in ("admin", "user"):
        raise PermissionError("케이스 조회 권한이 없습니다.")

    db = get_db()
    doc = db.collection("cases").document(case_id).get()

    if not doc.exists:
        return None

    return doc.to_dict()