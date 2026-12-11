from pathlib import Path
from io import BytesIO
from uuid import uuid4

import pydicom
from firebase_admin import firestore

from services.database import get_db
from services.auth import verify_token
from services.users import get_user
from services.cases import get_case


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data" / "originals"

MAX_FILE_SIZE = 50 * 1024 * 1024


def upload_dicom(case_id, uploaded_file, id_token):

    # 1. 사용자 인증 및 권한 검사
    decoded = verify_token(id_token)
    uid = decoded["uid"]

    profile = get_user(uid)

    if not profile or profile.get("role") != "admin":
        raise PermissionError("영상 등록 권한이 없습니다.")

    # 2. 케이스 존재 여부 확인
    case = get_case(case_id, id_token)

    if not case:
        raise ValueError("존재하지 않는 케이스입니다.")

    # 3. 파일 검증
    file_bytes = uploaded_file.getvalue()

    if not file_bytes:
        raise ValueError("빈 파일입니다.")

    if len(file_bytes) > MAX_FILE_SIZE:
        raise ValueError("파일 크기는 50MB 이하여야 합니다.")

    try:
        dataset = pydicom.dcmread(BytesIO(file_bytes))

        if (
            "PixelData" not in dataset
            or "Rows" not in dataset
            or "Columns" not in dataset
        ):
            raise ValueError("영상 데이터가 없습니다.")

    except Exception as e:
        raise ValueError("유효한 DICOM 영상이 아닙니다.") from e

    # 4. 고유 파일 경로 생성
    image_id = uuid4().hex

    case_dir = DATA_DIR / case_id
    case_dir.mkdir(parents=True, exist_ok=True)

    file_path = case_dir / f"{image_id}.dcm"

    # 5. Firestore 저장 정보 구성
    data = {
        "image_id": image_id,
        "case_id": case_id,
        "original_filename": Path(uploaded_file.name).name,
        "file_path": file_path.relative_to(BASE_DIR).as_posix(),
        "file_size": len(file_bytes),
        "modality": str(dataset.get("Modality", "UNKNOWN")),
        "rows": int(dataset.Rows),
        "columns": int(dataset.Columns),
        "uploaded_by": uid,
        "uploaded_at": firestore.SERVER_TIMESTAMP
    }

    db = get_db()

    ref = (
        db.collection("cases")
        .document(case_id)
        .collection("images")
        .document(image_id)
    )

    # 6. 실제 파일 및 메타데이터 저장
    file_path.write_bytes(file_bytes)

    try:
        ref.set(data)

    except Exception:
        file_path.unlink(missing_ok=True)
        raise

    return image_id


def get_images(case_id, id_token):

    # 케이스 조회 권한 검사
    case = get_case(case_id, id_token)

    if not case:
        raise ValueError("존재하지 않는 케이스입니다.")

    db = get_db()

    docs = (
        db.collection("cases")
        .document(case_id)
        .collection("images")
        .order_by(
            "uploaded_at",
            direction=firestore.Query.DESCENDING
        )
        .stream()
    )

    return [doc.to_dict() for doc in docs]

def get_image_path(case_id, image_id, id_token):

    # 1. 영상 조회 및 접근 권한 검사
    images = get_images(case_id, id_token)

    image = next(
        (img for img in images if img["image_id"] == image_id),
        None
    )

    if image is None:
        raise ValueError("존재하지 않는 영상입니다.")

    # 2. 저장된 파일 경로 확인
    file_path = (BASE_DIR / image["file_path"]).resolve()

    # 3. 허용된 저장 경로인지 검사
    if not file_path.is_relative_to(DATA_DIR.resolve()):
        raise PermissionError("허용되지 않은 파일 경로입니다.")

    # 4. 실제 파일 존재 여부 확인
    if not file_path.is_file():
        raise FileNotFoundError("저장된 DICOM 파일을 찾을 수 없습니다.")

    return file_path