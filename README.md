# ChestView PACS

흉부 X-ray 병변 주석 및 공동 검토를 위한 교육용 웹 PACS 시스템

## 1. 프로젝트 소개

ChestView PACS는 흉부 X-ray 의료영상의 등록, 저장, 조회, 영상처리, 병변 주석 및 공동 검토 기능을 제공하는 웹 기반 PACS(Picture Archiving and Communication System)이다.

의료영상 조회와 분석뿐만 아니라 검토 담당자 배정, 병변별 검토 의견 작성, 진행 상태 관리, 보고서 생성 및 작업 이력 조회를 하나의 서비스에서 수행할 수 있도록 구현하였다.

## 2. 서비스 접속

- 배포 환경: JCloud
- 서비스 주소: https://soccer-speakers-revolution-jackets.trycloudflare.com
- GitHub: https://github.com/lsanghyl/ChestView-PACS

관리자 및 일반 사용자 평가용 계정은 LMS 제출란을 통해 별도로 제공한다.

Cloudflare Quick Tunnel을 사용하므로 터널 재시작 시 서비스 접속 주소가 변경될 수 있다.

## 3. 주요 기능

### 사용자 인증 및 권한 관리

- Firebase Authentication 기반 회원가입, 로그인 및 로그아웃
- 관리자(admin)와 일반 사용자(user) 역할 구분
- Firebase ID Token 검증 및 세션 관리
- 서버 측 사용자 권한 검사

### 케이스 및 의료영상 관리

- 모의 환자 케이스 등록 및 조회
- DICOM 영상 업로드 및 영구 저장
- 케이스 검색, 필터링 및 정렬
- Firestore 기반 영상 메타데이터 관리

### DICOM 영상 뷰어

- DICOM 영상 및 메타데이터 조회
- Window Width / Window Level 조절
- 영상 확대, 축소, 이동 및 초기화
- 영상처리 알고리즘 적용 및 원본·결과 비교
- ROI 선택, 통계 및 히스토그램 분석

### AI 영상 분석

- TorchXRayVision 사전학습 모델 기반 흉부 X-ray 분석
- 18개 영상 소견별 모델 출력 점수 표시
- 영상 검토 화면에서 주요 소견 및 Lung Opacity 점수 확인

### 병변 주석 및 공동 검토

- RSNA 데이터셋 기반 병변 Bounding Box 표시
- 병변 박스 추가, 수정 및 삭제
- 병변별 검토 의견 및 코멘트 작성
- 검토 의견에 따른 박스 색상 구분
- 검토 담당자 배정 및 상태 관리
- 검토 메모 및 요약 보고서 생성
- 영상과 병변 영역을 포함한 HTML 보고서 제공
- 검토 현황 통계 및 작업 이력 조회

## 4. 시스템 아키텍처

```mermaid
flowchart TD
    U["사용자 브라우저"]
    CF["Cloudflare HTTPS Tunnel"]

    subgraph JC["JCloud"]
        N["Nginx Reverse Proxy"]
        S["Streamlit / Python"]
        P["영상처리 및 AI 분석"]
        F["DICOM 파일 저장소"]
        N --> S
        S --> P
        S --> F
    end

    subgraph FB["Firebase"]
        A["Firebase Authentication"]
        D["Cloud Firestore"]
    end

    U -->|HTTPS| CF
    CF --> N
    S <-->|인증 및 토큰 검증| A
    S <-->|케이스·영상·검토 정보| D
```

사용자는 HTTPS를 통해 서비스에 접속한다. Cloudflare Tunnel과 Nginx를 거쳐 Streamlit 애플리케이션에 요청이 전달된다.

사용자 인증은 Firebase Authentication에서 처리하며, 사용자 역할, 케이스 정보, 영상 메타데이터 및 검토 기록은 Cloud Firestore에서 관리한다.

DICOM 원본 파일은 JCloud의 영구 저장 공간에 보관하여 영상 파일과 업무 데이터를 분리한다.

## 5. 기술 스택

| 구분 | 사용 기술 |
|---|---|
| Language | Python |
| Web Framework | Streamlit |
| Authentication | Firebase Authentication |
| Database | Cloud Firestore |
| Image Processing | OpenCV, NumPy |
| Medical Image | pydicom |
| Data Processing | pandas |
| Visualization | Plotly, Pillow |
| AI Model | PyTorch, TorchXRayVision |
| Testing | pytest |
| Deployment | JCloud, Ubuntu |
| Reverse Proxy | Nginx |
| HTTPS | Cloudflare Tunnel |
| Process Management | systemd |
| Version Control | Git, GitHub |

## 6. 영상처리 알고리즘

| 알고리즘 | 목적 | 주요 파라미터 |
|---|---|---|
| CLAHE | 국소 대비 향상 | Clip Limit, Tile Grid Size |
| Gaussian Filter | 영상 노이즈 감소 | Gaussian 필터 설정값 |
| Canny Edge Detection | 영상 경계 검출 | Sigma, Low Threshold, High Threshold |

각 알고리즘은 원본 영상을 유지하면서 처리 결과를 생성한다. 사용자는 설정값을 조절하고 원본과 처리 결과를 비교할 수 있다.

ROI 분석을 통해 선택 영역의 통계 및 히스토그램을 확인할 수 있으며, Canny 경계 영상에서는 경계 픽셀 비율을 확인할 수 있다.

## 7. 사용자 역할 및 권한

| 기능 | 관리자 | 일반 사용자 |
|---|:---:|:---:|
| 로그인 및 로그아웃 | O | O |
| 케이스 및 영상 조회 | O | O |
| 케이스 등록 | O | X |
| DICOM 영상 업로드 | O | X |
| 영상처리 및 ROI 분석 | O | O |
| AI 영상 분석 | O | O |
| 검토 담당자 배정 | O | X |
| 담당 케이스 검토 | O | O |
| 완료된 검토 다시 열기 | O | X |
| 검토 결과 및 이력 조회 | O | O |

검토 데이터의 변경은 사용자 역할, 담당자 배정 여부 및 현재 검토 상태에 따라 제한된다.

화면에서 기능을 숨기는 것뿐만 아니라 서버의 서비스 계층에서도 사용자 인증 정보와 권한을 확인한다.

## 8. 검토 업무 흐름

```mermaid
flowchart LR
    A["접수 / 대기"]
    B["검토자 배정"]
    C["검토 중"]
    D["검토 완료"]

    A -->|관리자| B
    B -->|배정된 검토자| C
    C -->|검토 의견 및 메모 작성| D
    C -->|검토 대기로 전환| B
    D -->|관리자 다시 열기| C
```

관리자가 검토 담당자를 배정하면 해당 사용자가 검토를 시작할 수 있다. 검토자는 병변 박스를 확인하고 의견 및 메모를 작성한 후 검토를 완료한다.

검토 상태와 담당자에 따라 허용되는 작업이 달라지며, 주요 변경 사항은 작업 이력에 기록된다.

## 9. 프로젝트 구조

```text
ChestView-PACS/
├── app.py
├── requirements.txt
├── pytest.ini
├── .env.example
├── .streamlit/
│   └── config.toml
├── algorithms/
│   ├── clahe.py
│   ├── gaussian.py
│   └── canny.py
├── pages/
│   ├── 1_cases.py
│   ├── 2_viewer.py
│   └── 3_review.py
├── services/
│   ├── auth.py
│   ├── database.py
│   ├── session.py
│   ├── users.py
│   ├── cases.py
│   ├── storage.py
│   ├── dicom_utils.py
│   ├── processing.py
│   ├── roi.py
│   ├── roi_widget.py
│   ├── viewer_display.py
│   ├── xray_classifier.py
│   ├── annotations.py
│   ├── workflow.py
│   ├── review.py
│   └── history.py
├── scripts/
│   ├── select_rsna_samples.py
│   └── import_rsna_samples.py
├── experiments/
│   └── clahe_test.py
├── data/
│   ├── originals/
│   ├── processed/
│   └── rsna/
├── docs/
│   ├── canny-experiment.md
│   ├── gaussian-experiment.md
│   └── review-firestore-schema.md
└── tests/
```

`data/rsna/`는 데이터셋 준비 과정에서 별도로 생성하며 Git 저장소에 포함하지 않는다.

## 10. 팀원별 역할 분담

| 팀원 | 주요 구현 및 검증 기능 | 담당 알고리즘 |
|---|---|---|
| 상현 (A) | Firebase 인증, 세션 및 권한 관리, Firestore 연동, 케이스 등록·검색, DICOM 저장, RSNA 데이터 등록, 영상처리 통합, JCloud 배포 | CLAHE |
| 지우 (B) | DICOM 영상 로딩, 영상 뷰어, Windowing, 확대·이동, ROI 분석, AI 영상 분석 | Gaussian Filter |
| 기윤 (C) | 병변 Bounding Box, 검토 담당자 배정, 상태 관리, 검토 의견, 메모, 보고서, 작업 이력 | Canny Edge Detection |

팀원별 세부 구현 내역은 GitHub의 Issue, Commit, Pull Request 및 리뷰 기록과 프로젝트 보고서에서 확인할 수 있다.

## 11. 로컬 실행 방법

### 11.1 저장소 복제

```bash
git clone https://github.com/lsanghyl/ChestView-PACS.git
cd ChestView-PACS
```

### 11.2 가상환경 생성

```bash
python -m venv .venv
```

Windows Git Bash:

```bash
source .venv/Scripts/activate
```

Linux:

```bash
source .venv/bin/activate
```

### 11.3 의존성 설치

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 11.4 Firebase 설정

Firebase Console에서 다음 설정을 진행한다.

1. Firebase 프로젝트 생성
2. Authentication의 이메일/비밀번호 로그인 활성화
3. Cloud Firestore 데이터베이스 생성
4. 프로젝트 설정에서 Firebase Web API Key 확인
5. 서비스 계정 비공개 키 발급

프로젝트 루트에 `.env` 파일을 생성한다.

```bash
cp .env.example .env
```

`.env` 파일에 Firebase Web API Key를 입력한다.

```env
FIREBASE_API_KEY=YOUR_FIREBASE_API_KEY
```

발급한 서비스 계정 비공개 키 파일은 프로젝트 루트에 다음 이름으로 저장한다.

```text
serviceAccountKey.json
```

Firebase 설정 파일과 서비스 계정 비공개 키는 GitHub에 업로드하지 않는다.

### 11.5 관리자 계정 설정

회원가입한 사용자는 기본적으로 일반 사용자 권한을 가진다.

관리자 계정을 설정하려면 Firebase Authentication에서 해당 계정의 UID를 확인하고, Firestore의 `users` 컬렉션에서 해당 UID를 문서 ID로 사용하는 사용자 문서의 `role` 값을 `admin`으로 설정한다.

사용자 문서의 주요 필드는 다음과 같다.

| 필드 | 설명 |
|---|---|
| uid | Firebase Authentication 사용자 UID |
| email | 사용자 이메일 |
| role | admin 또는 user |
| created_at | 사용자 생성 시간 |

비밀번호는 Firestore에 저장하지 않고 Firebase Authentication에서 관리한다.

### 11.6 애플리케이션 실행

```bash
python -m streamlit run app.py
```

브라우저에서 다음 주소로 접속한다.

```text
http://localhost:8501
```

## 12. 시연 데이터셋

### 12.1 RSNA Pneumonia Detection Challenge

- 데이터 출처: RSNA Pneumonia Detection Challenge
- 제공 플랫폼: Kaggle
- 주소: https://www.kaggle.com/competitions/rsna-pneumonia-detection-challenge/data
- 영상 형식: DICOM
- 사용 목적: 교육용 흉부 X-ray 조회, 영상처리 및 병변 검토

전체 데이터셋에서 다음 세 가지 분류별로 10개씩 선정하여 총 30개의 시연용 영상을 구성하였다.

| 분류 | 영상 수 |
|---|---:|
| Normal | 10 |
| No Lung Opacity / Not Normal | 10 |
| Lung Opacity | 10 |
| 합계 | 30 |

선정된 영상에는 총 17개의 데이터셋 병변 Bounding Box가 포함되어 있다.

샘플 선정 시 고정된 난수 시드를 사용하여 동일한 데이터에서 선정 과정을 재현할 수 있도록 하였다.

### 12.2 데이터 준비

Kaggle에서 데이터 이용 조건을 확인하고 데이터셋을 내려받은 후 다음과 같이 배치한다.

```text
data/rsna/
├── stage_2_train_images/
├── stage_2_train_labels.csv
└── stage_2_detailed_class_info.csv
```

샘플 선정 스크립트를 실행한다.

```bash
python scripts/select_rsna_samples.py
```

선정 결과는 다음 CSV 파일로 관리한다.

- `selected_samples.csv`
- `selected_annotations.csv`

이후 관리자 계정을 이용하여 케이스와 DICOM 영상을 등록한다.

```bash
python scripts/import_rsna_samples.py
```

영상 검토 화면을 사용하기 위해 `data/rsna/`에 다음 파일도 준비한다.

- `review_labels.csv`: 선정된 영상의 병변 좌표 및 Target 정보
- `review_classes.csv`: 선정된 영상의 분류 정보

두 파일은 원본 RSNA 라벨 CSV에서 선정된 환자 ID에 해당하는 행을 추출하여 구성한다.

데이터셋 원본 및 DICOM 영상 파일은 GitHub 저장소에 포함하지 않는다. 데이터 이용 시 원본 제공처의 이용 조건을 따른다.

## 13. DICOM 뷰어 확인

1. 관리자 계정으로 로그인한다.
2. 케이스 관리 화면에서 케이스를 등록한다.
3. DICOM 영상을 업로드한다.
4. 영상 뷰어에서 등록된 케이스와 영상을 선택한다.
5. Windowing, 확대, 축소 및 이동 기능을 확인한다.
6. CLAHE, Gaussian Filter, Canny Edge Detection을 적용한다.
7. ROI를 선택하여 원본과 처리 결과의 통계를 비교한다.

공개 흉부 X-ray 테스트 샘플:

https://github.com/uavila/dicom-test-files/blob/main/files/gdcm-CR-MONO1-10-chest.dcm

## 14. 흉부 X-ray AI 분석

TorchXRayVision DenseNet-121 사전학습 모델을 사용하여 흉부 X-ray 영상의 소견별 점수를 확인할 수 있다.

모델 출처:

https://huggingface.co/torchxrayvision/densenet121-res224-all

1. 정면 흉부 X-ray 영상을 선택한다.
2. AI 분석 탭에서 AI 분석 실행 버튼을 누른다.
3. CPU에서 추론한 18개 영상 소견별 점수를 확인한다.
4. 영상 검토 화면에서 주요 소견 및 Lung Opacity 점수를 확인한다.

처음 실행할 때 모델 가중치를 내려받으므로 인터넷 연결이 필요하다. 이후에는 내려받은 가중치를 재사용한다.

모델은 CR·DX 정면(AP·PA) 흉부 X-ray를 대상으로 한다. 원본 영상의 픽셀값을 정규화하고 흑백 방향을 맞춘 뒤 중앙 영역을 정사각형으로 잘라 224 × 224 크기로 조정한다.

뷰어의 확대, Windowing, ROI 및 Gaussian 설정은 AI 추론에 적용되지 않는다.

AI 분석 결과는 검토를 지원하기 위한 참고 점수이며 실제 질환의 확진 결과가 아니다.

## 15. 영상 검토 및 특화 기능

RSNA 데이터셋의 병변 Bounding Box와 사용자의 검토 의견을 연결하여 공동 검토를 수행한다.

1. 로그인 후 영상 검토 화면에서 검토할 영상을 선택한다.
2. 관리자가 검토 담당자를 배정한다.
3. 배정된 검토자가 검토 시작 버튼을 누른다.
4. 데이터셋 병변 박스가 검토용 박스로 복사된다.
5. 각 병변에 음영 있음, 음영 없음, 판단 보류 중 하나의 의견과 코멘트를 작성한다.
6. 필요한 경우 병변 박스를 추가, 수정 또는 삭제한다.
7. 검토 메모를 작성하고 모든 병변의 검토를 완료한다.
8. 요약 보고서를 생성하고 작업 이력을 확인한다.

병변 박스는 검토 의견에 따라 다음과 같이 표시된다.

| 검토 의견 | 표시 색상 |
|---|---|
| 음영 있음 | 초록 |
| 음영 없음 | 빨강 |
| 판단 보류 | 노랑 |
| 미검토 | 보라 |

음영 없음 의견에는 판단 이유를 코멘트로 작성해야 한다.

Canny 경계 보조 보기를 통해 병변 영역의 경계를 확인하고, 선택한 박스 내부의 경계 픽셀 비율을 확인할 수 있다.

완료된 검토는 관리자만 다시 열 수 있으며, 담당자 배정, 상태 변경, 병변 수정, 검토 의견 및 메모 작성 등의 작업은 이력에 기록된다.

Firestore 저장 구조와 검토 업무 규칙은 다음 문서에 정리하였다.

`docs/review-firestore-schema.md`

## 16. 데이터 저장 구조

| 저장 대상 | 저장 위치 |
|---|---|
| 사용자 인증 정보 | Firebase Authentication |
| 사용자 프로필 및 역할 | Cloud Firestore |
| 케이스 정보 | Cloud Firestore |
| 영상 메타데이터 | Cloud Firestore |
| 검토 담당자 및 상태 | Cloud Firestore |
| 병변 박스 및 검토 의견 | Cloud Firestore |
| 검토 메모 및 보고서 정보 | Cloud Firestore |
| 작업 이력 | Cloud Firestore |
| DICOM 원본 영상 | JCloud 영구 저장 공간 |

DICOM 파일은 다음과 같은 경로에 저장한다.

```text
data/originals/{case_id}/{image_id}.dcm
```

Firestore에는 파일 경로와 관련 메타데이터를 저장한다.

영상 파일 저장 이후 메타데이터 등록에 실패한 경우 생성된 파일을 제거하여 파일과 데이터베이스 사이의 불일치를 방지한다.

## 17. 테스트 및 검증

전체 자동화 테스트 실행:

```bash
python -m pytest -v
```

주요 테스트 대상:

- CLAHE, Gaussian Filter, Canny Edge Detection
- 영상처리 입력값 및 파라미터 검증
- 병변 Bounding Box 생성 및 수정
- 사용자 역할과 검토 권한
- 검토 상태 전환
- 검토 의견 및 메모 저장
- 검토 완료 조건
- Firestore 저장 및 작업 이력
- 영상 검토 화면의 주요 동작

### 테스트 결과

| 실행 환경 | 결과 |
|---|---|
| Windows 로컬 개발 환경 | 158 passed |
| JCloud Ubuntu 배포 환경 | 158 passed |

Firestore 관련 일부 자동화 테스트는 테스트용 대체 객체를 사용하여 업무 규칙과 저장 동작을 검증한다.

실제 Firebase 연결 및 배포 환경에서는 역할별 계정 로그인, 케이스 조회, 영상 조회 등의 기능을 별도로 확인하였다.

## 18. JCloud 배포

### 18.1 배포 구성

| 항목 | 설정 |
|---|---|
| 운영체제 | Ubuntu 24.04 LTS |
| CPU | 4 vCPU |
| Memory | 4 GiB |
| Disk | 20 GiB |
| 애플리케이션 | Streamlit |
| 내부 애플리케이션 주소 | 127.0.0.1:8080 |
| Nginx 프록시 주소 | 127.0.0.1:8081 |
| 외부 접속 | Cloudflare HTTPS Tunnel |
| 프로세스 관리 | systemd |

### 18.2 서비스 구성

Streamlit 서비스:

```text
chestview-pacs.service
```

Cloudflare Tunnel 서비스:

```text
chestview-tunnel.service
```

두 서비스는 systemd를 통해 실행되며 서버 재부팅 시 자동으로 시작하도록 설정하였다.

Streamlit 서비스 실행 명령:

```bash
/home/ubuntu/ChestView-PACS/.venv/bin/python \
  -m streamlit run app.py \
  --server.address 127.0.0.1 \
  --server.port 8080 \
  --server.headless true
```

Cloudflare Tunnel 실행 명령:

```bash
cloudflared tunnel \
  --protocol http2 \
  --url http://127.0.0.1:8081
```

JCloud 환경에서 QUIC 연결에 제한이 있어 HTTP/2 프로토콜을 사용하였다.

### 18.3 서비스 상태 확인

```bash
sudo systemctl status chestview-pacs --no-pager
sudo systemctl status nginx --no-pager
sudo systemctl status chestview-tunnel --no-pager
```

애플리케이션 상태 확인:

```bash
curl http://127.0.0.1:8080/_stcore/health
```

### 18.4 코드 업데이트 및 재배포

```bash
cd ~/ChestView-PACS
git pull --ff-only origin main

source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -v

sudo systemctl restart chestview-pacs
```

애플리케이션 코드만 업데이트하는 경우 Cloudflare Tunnel을 재시작할 필요는 없다.

### 18.5 서비스 복구

Streamlit 서비스 로그 확인:

```bash
sudo journalctl -u chestview-pacs -n 100 --no-pager
```

Streamlit 서비스 재시작:

```bash
sudo systemctl restart chestview-pacs
```

Cloudflare Tunnel 상태 및 접속 주소 확인:

```bash
sudo journalctl -u chestview-tunnel -n 100 --no-pager
```

터널 연결이 중단된 경우:

```bash
sudo systemctl restart chestview-tunnel
```

Quick Tunnel을 재시작하면 외부 접속 주소가 변경될 수 있으므로 새로운 주소를 확인해야 한다.

## 19. 협업 규칙

- main 브랜치는 안정적인 통합 버전을 유지한다.
- 각 팀원은 개인 브랜치에서 담당 기능을 개발한다.
- 기능 단위로 Issue, Commit, Pull Request를 작성한다.
- 코드 리뷰 및 기능 검증 후 main 브랜치에 병합한다.
- Firebase 비공개 키, 계정 비밀번호 및 의료영상 데이터는 저장소에 업로드하지 않는다.

## 20. 참고 자료

- Streamlit: https://docs.streamlit.io/
- Firebase: https://firebase.google.com/docs
- OpenCV: https://docs.opencv.org/
- pydicom: https://pydicom.github.io/
- TorchXRayVision: https://github.com/mlmed/torchxrayvision
- RSNA Pneumonia Detection Challenge: https://www.kaggle.com/competitions/rsna-pneumonia-detection-challenge
- Cloudflare Tunnel: https://developers.cloudflare.com/cloudflare-one/

## 21. 제한사항 및 Disclaimer

본 프로젝트는 교육용 의료영상 관리 및 공동 검토 시스템으로 개발되었다.

공개 데이터셋을 기반으로 모의 케이스를 구성하였으며, 실제 환자의 진료 및 의료기관의 임상 업무를 목적으로 하지 않는다.

영상처리 결과, ROI 통계, 병변 주석 및 AI 분석 점수는 영상 검토를 지원하기 위한 교육용 정보이며 실제 의료 진단이나 임상적 성능을 보장하지 않는다.

또한 제한된 시연 데이터셋을 사용하였으므로 다양한 의료영상에 대한 일반화 성능을 검증한 것은 아니다.

배포 환경은 Cloudflare Quick Tunnel을 사용하므로 터널 재시작 시 접속 주소가 변경될 수 있으며 지속적인 가동 시간이 보장되지 않는다.