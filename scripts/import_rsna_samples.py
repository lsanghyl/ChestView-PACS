from pathlib import Path
from getpass import getpass
import sys

import pandas as pd
import pydicom

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from services.auth import login
from services.cases import create_case, get_cases
from services.storage import upload_dicom, get_images


SAMPLE_FILE = (
    BASE_DIR / "data" / "rsna" / "selected_samples.csv"
)


# Streamlit UploadedFile과 동일한 인터페이스 제공
class LocalUploadedFile:

    def __init__(self, path):
        self.path = Path(path)
        self.name = self.path.name

    def getvalue(self):
        return self.path.read_bytes()


def main():

    # 1. 관리자 로그인
    email = input("관리자 이메일: ")
    password = getpass("비밀번호: ")

    result = login(email, password)
    id_token = result["idToken"]

    # 2. 선정된 데이터 불러오기
    samples = pd.read_csv(SAMPLE_FILE)

    # 3. 기존 케이스 조회
    existing_cases = {
        case["patient_id"]: case
        for case in get_cases(id_token)
    }

    success = 0
    skipped = 0
    failed = 0

    # 4. 케이스 및 영상 등록
    for _, row in samples.iterrows():

        patient_id = str(row["patientId"])
        class_name = row["class"]
        target = int(row["Target"])

        file_path = BASE_DIR / row["file_path"]

        try:
            if not file_path.is_file():
                raise FileNotFoundError(file_path)

            dataset = pydicom.dcmread(
                str(file_path),
                stop_before_pixels=True
            )

            modality = str(
                dataset.get("Modality", "DX")
            )

            if modality not in ("CR", "DX"):
                raise ValueError(
                    f"지원하지 않는 영상 종류: {modality}"
                )

            # 기존 케이스가 있으면 재사용
            if patient_id in existing_cases:

                case_id = existing_cases[
                    patient_id
                ]["case_id"]

            else:

                case_id = create_case(
                    patient_id=patient_id,
                    title=f"RSNA - {class_name}",
                    description=(
                        f"Dataset: RSNA Pneumonia Detection\n"
                        f"Class: {class_name}\n"
                        f"Target: {target}"
                    ),
                    modality=modality,
                    id_token=id_token
                )

                existing_cases[patient_id] = {
                    "case_id": case_id
                }

            # 이미 등록된 영상 확인
            images = get_images(case_id, id_token)

            already_uploaded = any(
                image["original_filename"] == file_path.name
                and (BASE_DIR / image["file_path"]).is_file()
                for image in images
            )

            if already_uploaded:

                print(f"[SKIP] {patient_id}")
                skipped += 1
                continue

            # DICOM 영상 업로드
            uploaded_file = LocalUploadedFile(file_path)

            image_id = upload_dicom(
                case_id,
                uploaded_file,
                id_token
            )

            print(
                f"[OK] {patient_id} "
                f"| {class_name} "
                f"| {image_id}"
            )

            success += 1

        except Exception as e:

            print(f"[FAIL] {patient_id}: {e}")
            failed += 1

    # 5. 최종 결과 출력
    print("\n" + "=" * 50)
    print("RSNA 데이터 등록 결과")
    print("=" * 50)

    print(f"전체: {len(samples)}")
    print(f"성공: {success}")
    print(f"건너뜀: {skipped}")
    print(f"실패: {failed}")


if __name__ == "__main__":
    main()