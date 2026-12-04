# 흉부 X-ray Canny Edge Detection 실험

RSNA 흉부 X-ray 30장에서 Canny 경계 검출의 σ와 임계값을 바꿔 보았다. 이 데이터에서는 높은 임계값 20 이상이면 폐 안쪽 경계가 거의 사라졌고, σ 1.0–1.5와 임계값 10–30 범위에서 폐 구조와 갈비뼈 경계가 함께 보였다. 경계 밀도는 폐렴 의심 영상과 정상 영상 사이에 뚜렷한 차이가 없었으므로, Canny는 폐렴을 찾는 도구가 아니라 검토자가 박스 안 구조를 확인하는 보조 화면으로 쓴다.

## 실험 조건

- 데이터는 Kaggle [RSNA Pneumonia Detection Challenge](https://www.kaggle.com/competitions/rsna-pneumonia-detection-challenge/data)의 `stage_2_train_images`다. 영상과 CSV는 대회 규칙에 따라 저장소에 올리지 않는다.
- 샘플은 `stage_2_train_labels.csv`와 `stage_2_detailed_class_info.csv`에서 난수 시드 7로 뽑은 30장이다. 폐렴 의심(Lung Opacity) 20장은 박스 1개 8장, 2개 8장, 3개 3장, 4개 1장이고, Normal 5장, No Lung Opacity / Not Normal 5장이다.
- 30장 모두 1024 × 1024 px, 8비트 MONOCHROME2, JPEG Baseline 압축이며 촬영 방향은 AP 19장, PA 11장이다. `services.dicom_utils.read_dicom`으로 읽은 픽셀을 그대로 사용했다.
- `algorithms.canny.canny_edges`는 σ > 0이면 팀 공용 `gaussian_filter`로 먼저 평활화하고, 영상의 최솟값–최댓값을 0–255로 늘린 뒤 OpenCV Canny(L2 gradient)를 적용한다. 임계값은 이 0–255 척도의 기울기 크기다.
- **경계 밀도**는 경계로 판정된 픽셀의 비율(%)이다. 영상 전체와, 폐렴 의심 영상의 CSV 박스 안쪽에서 각각 계산했다. 박스가 여러 개면 박스별 밀도를 평균했다.

## 측정 결과

| σ (px) | 낮은 임계값 | 높은 임계값 | 전체 경계 밀도 (%) | 박스 안 경계 밀도 (%) | 박스 안 경계가 거의 없는 영상 |
|---:|---:|---:|---:|---:|---:|
| 0 (평활화 없음) | 10 | 30 | 12.78 | 17.73 | 0 / 20 |
| 1.0 | 5 | 15 | 12.48 | 17.06 | 0 / 20 |
| 1.0 | 10 | 30 | 5.42 | 8.47 | 0 / 20 |
| **1.5** | **10** | **30** | **3.40** | **4.92** | **0 / 20** |
| 2.0 | 5 | 15 | 5.70 | 7.98 | 0 / 20 |
| 2.0 | 10 | 30 | 2.27 | 2.92 | 2 / 20 |
| 1.0 | 20 | 60 | 1.93 | 2.21 | 3 / 20 |
| 1.0 | 40 | 120 | 0.51 | 0.11 | 17 / 20 |

"거의 없음"은 박스 안 경계 밀도가 0.1% 미만인 경우다.

| σ (px) | 낮은 / 높은 임계값 | Lung Opacity | No Lung Opacity / Not Normal | Normal |
|---:|---:|---:|---:|---:|
| 1.0 | 10 / 30 | 5.72 | 5.11 | 4.54 |
| 1.5 | 10 / 30 | 3.64 | 2.92 | 2.91 |
| 2.0 | 10 / 30 | 2.47 | 1.85 | 1.91 |

두 번째 표는 분류별 전체 경계 밀도(%) 평균이다.

## 해석

- **임계값**: 이 데이터는 폐 영역 대비가 약해서 높은 임계값을 20 이상으로 올리면 박스 안 경계가 빠르게 사라졌다. 40 / 120에서는 폐렴 의심 20장 중 17장의 박스 안이 거의 비었다.
- **σ**: 평활화 없음이나 낮은 임계값 5 / 15에서는 폐 혈관과 잡음까지 잡혀 영상 전체의 12% 이상이 경계가 되었다. σ를 키우면 잔 경계가 줄고 갈비뼈, 어깨, 심장 윤곽 같은 큰 경계가 남았다.
- **추천 기본값**: σ 1.5 px, 낮은 임계값 10, 높은 임계값 30. 잔 경계가 줄면서도 20장 모두 박스 안 구조가 남았다. 뷰어 슬라이더 범위는 σ 0–3, 임계값 0–100 정도면 충분하다.
- **한계**: 박스 안 밀도가 전체보다 높은 이유는 박스가 폐 안쪽에 있고, 전체에는 경계가 없는 배경이 포함되기 때문이다. 분류 사이 차이도 작아서, 경계 밀도로 폐렴 여부를 판단할 수 없다. 폐렴 음영은 경계가 흐릿하게 퍼져 있어 Canny가 음영 윤곽보다 뼈와 의료 기구 선을 먼저 잡는다.

## 실행 방법

저장소 루트에서 CSV 두 개와 샘플 DICOM을 `data/originals/`에 둔 상태로 실행한다. 샘플 목록 `sample_patient_ids.csv`는 `patientId`, `class` 열을 가진다.

```python
import numpy as np
import pandas as pd
from pathlib import Path

from algorithms.canny import canny_edges
from services.dicom_utils import read_dicom

data = Path("data/originals")
labels = pd.read_csv(data / "stage_2_train_labels.csv")
samples = pd.read_csv(data / "sample_patient_ids.csv")

for sigma, low, high in [(1.0, 10, 30), (1.5, 10, 30), (2.0, 10, 30)]:
    whole, inside = [], []
    for patient_id in samples.patientId:
        _, pixels = read_dicom(data / f"{patient_id}.dcm")
        edges = canny_edges(pixels, low, high, sigma) > 0
        whole.append(edges.mean())
        boxes = labels[(labels.patientId == patient_id) & (labels.Target == 1)]
        if len(boxes):
            inside.append(np.mean([
                edges[int(b.y):int(b.y + b.height), int(b.x):int(b.x + b.width)].mean()
                for b in boxes.itertuples()
            ]))
    print(sigma, low, high, f"{np.mean(whole) * 100:.2f}", f"{np.mean(inside) * 100:.2f}")
```

이 결과는 30장 샘플과 CSV 박스를 기준으로 한다. 다른 장비, 촬영 조건, 영상 크기에서는 적절한 임계값이 달라질 수 있으며, 진단 성능은 이 실험의 측정 범위 밖이다.
