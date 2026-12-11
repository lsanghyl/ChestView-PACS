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

def filter_cases(
    cases,
    keyword="",
    status="all",
    modality="all",
    sort_order="newest"
):
    keyword = keyword.strip().casefold()

    filtered = []

    for case in cases:

        patient_id = str(
            case.get("patient_id", "")
        ).casefold()

        title = str(
            case.get("title", "")
        ).casefold()

        # 키워드 검색
        if keyword:
            if keyword not in patient_id and keyword not in title:
                continue

        # 검토 상태 필터
        if status != "all":
            if case.get("status") != status:
                continue

        # 영상 종류 필터
        if modality != "all":
            if case.get("modality") != modality:
                continue

        filtered.append(case)

    # get_cases()는 기본적으로 최신순 반환
    if sort_order == "oldest":
        filtered.reverse()

    return filtered