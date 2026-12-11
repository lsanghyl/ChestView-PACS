from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
RSNA_DIR = BASE_DIR / "data" / "rsna"
IMAGE_DIR = RSNA_DIR / "stage_2_train_images"

CLASS_FILE = RSNA_DIR / "stage_2_detailed_class_info.csv"
LABEL_FILE = RSNA_DIR / "stage_2_train_labels.csv"

OUTPUT_FILE = RSNA_DIR / "selected_samples.csv"
BOX_FILE = RSNA_DIR / "selected_annotations.csv"

SAMPLES_PER_CLASS = 10
RANDOM_SEED = 42

CLASSES = [
    "Normal",
    "No Lung Opacity / Not Normal",
    "Lung Opacity"
]

# 1. CSV 불러오기
class_df = pd.read_csv(CLASS_FILE)
label_df = pd.read_csv(LABEL_FILE)

# 2. 환자 ID 중복 제거
class_df = class_df.drop_duplicates(
    subset=["patientId"]
)

# 3. 실제 DICOM 파일이 존재하는 데이터만 사용
class_df = class_df[
    class_df["patientId"].apply(
        lambda pid: (IMAGE_DIR / f"{pid}.dcm").is_file()
    )
]

# 4. 분류별 영상 선정
samples = []

for class_name in CLASSES:

    candidates = class_df[
        class_df["class"] == class_name
    ].sort_values("patientId")

    selected = candidates.sample(
        n=SAMPLES_PER_CLASS,
        random_state=RANDOM_SEED
    )

    samples.append(selected)

selected_df = pd.concat(
    samples,
    ignore_index=True
)

# 5. 병변 여부 연결
targets = (
    label_df.groupby("patientId")["Target"]
    .max()
    .reset_index()
)

selected_df = selected_df.merge(
    targets,
    on="patientId",
    how="left"
)

# 6. DICOM 경로 추가
selected_df["file_path"] = selected_df["patientId"].apply(
    lambda pid: f"data/rsna/stage_2_train_images/{pid}.dcm"
)

# 7. 선정 영상 목록 저장
selected_df.to_csv(
    OUTPUT_FILE,
    index=False
)

# 8. 선정된 영상의 병변 좌표 저장
annotations = label_df[
    label_df["patientId"].isin(selected_df["patientId"])
    & (label_df["Target"] == 1)
]

annotations.to_csv(
    BOX_FILE,
    index=False
)

# 9. 결과 출력
print("=" * 50)
print("RSNA 테스트 데이터 선정 완료")
print("=" * 50)

print(selected_df["class"].value_counts())

print(f"\n선정 영상 수: {len(selected_df)}")
print(f"병변 Bounding Box 수: {len(annotations)}")

print(f"\n영상 목록: {OUTPUT_FILE}")
print(f"병변 좌표: {BOX_FILE}")