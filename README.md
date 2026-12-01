# ChestView PACS

흉부 X-ray 병변 주석 및 공동 검토를 위한 교육용 웹 PACS 시스템

## 프로젝트 소개

흉부 X-ray 의료영상의 등록, 조회, 영상처리, 병변 주석 및 공동 검토 기능을 제공하는 웹 기반 PACS 시스템을 개발한다.

## 주요 기능 (구현 예정)

- Firebase 기반 사용자 인증 및 권한 관리
- 의료영상 등록, 저장, 검색 및 조회
- DICOM 영상 뷰어
- 영상처리 및 전후 비교
- ROI 통계 및 히스토그램 분석
- 병변 Bounding Box 주석 관리
- 공동 검토 및 검토 이력 관리

## 기술 스택

- Language: Python
- Framework: Streamlit
- Authentication: Firebase Authentication
- Database: Cloud Firestore
- Image Processing: OpenCV, NumPy, pydicom
- Visualization: Plotly
- Deployment: JCloud
- Version Control: Git & GitHub

## 영상처리 알고리즘

| 알고리즘 | 목적 |
|---|---|
| CLAHE | 국소 대비 향상 |
| Gaussian Filter | 영상 노이즈 감소 |
| Canny Edge Detection | 영상 경계 검출 |

## 역할 분담

| 담당 | 주요 구현 기능 | 알고리즘 |
|---|---|---|
| A | 인증, 권한, DB, 케이스 관리, 영상 저장, 배포 | CLAHE |
| B | DICOM 뷰어, 영상처리 통합, ROI 분석 | Gaussian Filter |
| C | 병변 주석, 공동 검토, 상태 및 이력 관리 | Canny Edge Detection |

## 실행 방법

1. 저장소 복제

   `git clone https://github.com/lsanghyl/ChestView-PACS.git`

2. 프로젝트 폴더 이동

   `cd ChestView-PACS`

3. 가상환경 생성

   `python -m venv .venv`

4. 가상환경 활성화 (Windows Git Bash)

   `source .venv/Scripts/activate`

5. 라이브러리 설치

   `python -m pip install -r requirements.txt`

6. Streamlit 실행

   `python -m streamlit run app.py`

### DICOM 뷰어 확인

1. [공개 흉부 X-ray 테스트 샘플](https://github.com/uavila/dicom-test-files/blob/main/files/gdcm-CR-MONO1-10-chest.dcm)을 내려받는다.
2. 앱의 사이드바에서 **viewer**를 열고 **로컬 DICOM 파일 선택**에서 샘플을 고른다.
3. 흑백 영상과 원본 크기 `440 × 440 px`가 표시되는지 확인한다.

### 흉부 X-ray AI 분석

1. 위의 정면 흉부 X-ray 샘플을 연 뒤 **AI 분석** 탭에서 **AI 분석 실행**을 누른다.
2. [TorchXRayVision DenseNet-121 사전학습 모델](https://huggingface.co/torchxrayvision/densenet121-res224-all)이 CPU에서 추론한 영상 소견별 점수 18개가 표시된다. 처음 실행할 때 공식 가중치를 내려받으므로 서버에서 GitHub에 접속할 수 있어야 한다. 이후 실행에서는 내려받은 가중치를 재사용한다.
3. 다른 파일을 선택하면 기존 점수는 지워진다. 새 파일에서 다시 **AI 분석 실행**을 누른다.

모델은 CR·DX 정면(AP·PA) 흉부 X-ray를 대상으로 한다. 촬영 방향 태그가 없으면 정면 영상을 선택했는지 확인한다. AI 분석은 원본 전체 영상에서 저장 픽셀 범위로 정규화하고 흑백 방향을 맞춘 뒤, 중앙을 정사각형으로 잘라 224 × 224로 조정한다. 뷰어의 확대·Windowing·ROI·Gaussian 설정은 추론에 적용되지 않는다.

공개 샘플 한 장에서 점수 반환과 표시를 확인했다. 분류 성능을 평가할 때는 팀 데이터셋에서 모델 출력과 대응하는 정답 라벨을 골라 잘 맞은 사례와 놓친 사례를 비교한다.

## 협업 규칙

- main 브랜치는 안정적인 통합 버전을 유지한다.
- 각 팀원은 개인 브랜치에서 담당 기능을 개발한다.
- 기능 단위로 Issue, Commit, Pull Request를 작성한다.
- 코드 리뷰 후 main 브랜치에 병합한다.
- Firebase 비밀키 및 의료영상 데이터는 저장소에 업로드하지 않는다.

## Disclaimer

본 프로젝트는 교육 목적으로 개발되며 실제 의료 진단을 목적으로 하지 않는다.
