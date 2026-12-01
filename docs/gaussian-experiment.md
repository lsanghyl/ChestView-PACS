# 흉부 X-ray Gaussian Filter 실험

같은 흉부 X-ray에서 강한 Gaussian Filter는 약한 설정보다 추가한 노이즈를 더 많이 줄였다. 반면 밝기 경계의 변화가 완만해졌고, 측정 패치에서 노이즈 추가 전 영상과의 오차는 약한 설정보다 커졌다.

## 실험 조건

- 영상은 공개 비식별 CR 흉부 X-ray 샘플 한 장이다. 원본 크기는 440 × 440 px이며, DICOM 픽셀에 Modality LUT를 적용한 값으로 처리했다. [샘플 출처](https://github.com/uavila/dicom-test-files/blob/main/files/gdcm-CR-MONO1-10-chest.dcm)
- 약한 설정은 σ 0.75 px와 7 × 7 커널, 강한 설정은 σ 3.00 px와 19 × 19 커널이다. 영상 가장자리에는 OpenCV의 `BORDER_REFLECT_101`을 적용했다.
- 난수 시드 42로 평균 0, 표준편차 12인 정규 노이즈를 같은 영상에 더했다. 노이즈 지표는 원본 좌표 x 100–139, y 160–199의 40 × 40 px 패치에서 계산했다.
- 경계 지표는 노이즈를 추가하기 전 영상에서 계산했다. y 210–229의 각 열 평균으로 x 80–359의 가로 프로파일을 만들고, 원본 프로파일의 최대 차분 위치인 x 278과 그 주변 ±4 px에서 최대 절대 차분을 비교했다.

## 측정 결과

| 설정 | 추가 노이즈 잔차 표준편차 | 노이즈 추가 전 영상 대비 RMSE | 경계 최대 차분 (픽셀값/px) |
|---|---:|---:|---:|
| 필터 미적용 | 11.99 | 12.00 | 15.60 |
| 약한 설정 (σ 0.75 px) | 4.53 | 5.50 | 12.73 |
| 강한 설정 (σ 3.00 px) | 0.98 | 7.98 | 6.73 |

잔차 표준편차는 노이즈를 더한 영상과 더하기 전 영상에 같은 필터를 적용한 뒤, 두 출력의 차이에서 계산했다. 강한 설정은 추가 노이즈를 더 많이 억제했지만, 같은 패치에서 밝기 구조까지 더 평탄하게 만들어 약한 설정보다 RMSE가 컸다. 선택한 경계의 최대 차분은 약한 설정에서 약 18%, 강한 설정에서 약 57% 낮아졌다.

## 실행과 한계

Streamlit의 **viewer**에서 샘플을 열고 **Gaussian Filter 전후 비교**를 켠다. σ를 0.75와 3.00으로 각각 설정하면 동일한 윈도우, 밝기, 배율, 위치에서 원본과 결과를 나란히 볼 수 있다. 아래 코드는 저장소 루트에서 샘플을 `data/originals/`에 둔 상태로 실행한다.

```python
import numpy as np
from pydicom import dcmread
from pydicom.pixels import apply_modality_lut
from algorithms.gaussian import gaussian_filter

ds = dcmread("data/originals/gdcm-CR-MONO1-10-chest.dcm")
original = apply_modality_lut(ds.pixel_array, ds).astype(np.float64)
noise = np.random.default_rng(42).normal(0, 12, original.shape)
patch = np.s_[160:200, 100:140]
strip = np.s_[210:230, 80:360]
profile = original[strip].mean(axis=0)
edge = int(np.abs(np.diff(profile)).argmax())
edge_range = slice(max(0, edge - 4), edge + 5)

for sigma in (None, 0.75, 3.0):
    clean = original if sigma is None else gaussian_filter(original, sigma)
    noisy = original + noise
    processed = noisy if sigma is None else gaussian_filter(noisy, sigma)
    residual = (processed - clean)[patch].std()
    rmse = np.sqrt(np.mean((processed - original)[patch] ** 2))
    gradient = np.abs(np.diff(clean[strip].mean(axis=0)))[edge_range].max()
    print(sigma, f"{residual:.2f}", f"{rmse:.2f}", f"{gradient:.2f}")
print("Edge x", edge + 80)
```

이 결과는 영상 한 장, 선택한 패치와 경계, 인위적으로 추가한 정규 노이즈를 대상으로 한다. 노이즈를 추가하기 전 영상에도 실제 촬영 노이즈가 있을 수 있으며, 경계 수치는 특정 밝기 전이를 요약한다. 촬영 조건이나 병변 크기가 다른 영상에서의 성능과 진단 품질은 이 실험의 측정 범위 밖이다.
