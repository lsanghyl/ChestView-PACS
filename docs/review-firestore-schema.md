# 검토 기능 Firestore 저장 구조

박스 수정, 박스별 의견, 메모, 요약 보고서, 이력을 Firestore 어디에 저장할지 정리한 초안이다. 규칙 판단은 `services/workflow.py`, `services/review.py`, `services/history.py`가 하고, 저장과 조회는 같은 파일 아래쪽의 Firestore 함수(`save_*`, `load_*` 등)와 `annotations.py`의 박스 함수가 맡는다. 기존 `cases/{case_id}`와 `cases/{case_id}/images/{image_id}` 구조는 그대로 두고, 그 아래에 하위 컬렉션을 추가한다. 아래 구조로 구현했고, 끝의 질문은 팀원 A와 확인이 필요하다.

## 전체 구조

```text
users/{uid}                              (기존) email, role
cases/{case_id}                          (기존) status, assigned_to, ... + 추가 필드 4개
├── images/{image_id}                    (기존) DICOM 파일 정보
├── annotations/{box_id}                 (추가) 병변 박스
├── opinions/{box_id}                    (추가) 박스별 검토 의견
├── reports/{report_id}                  (추가) 요약 보고서
└── history/{event_id}                   (추가) 작업 이력
```

## `cases/{case_id}` 에 추가할 필드

| 필드 | 타입 | 설명 |
|---|---|---|
| `memo` | string | 케이스 전체에 대한 검토자 메모. 2,000자 이하 (`review.clean_memo`) |
| `memo_updated_by` | string | 메모를 마지막으로 고친 사용자 uid |
| `completed_at` | timestamp | 검토 완료 시각. 다시 열면 `null` |
| `boxes_imported` | bool | 데이터셋 박스를 `annotations`로 복사했는지. 처음 검토를 시작할 때 `true`가 된다 |

기존 필드 `status`, `assigned_to`, `updated_at`은 의미를 바꾸지 않는다. `status` 값은 `pending` / `in_review` / `completed`이고, 바꿀 수 있는지는 `workflow.change_status`가 판단한다. `assigned_to`는 `workflow.assign_reviewer`가 판단한다.

## `annotations/{box_id}` — 병변 박스

| 필드 | 타입 | 설명 |
|---|---|---|
| `left`, `top`, `right`, `bottom` | int | 원본 픽셀 좌표. `right`, `bottom`은 포함하지 않는 경계 (`services.roi.ROI`와 같음) |
| `order` | int | 화면 번호 순서. 새 박스는 가장 큰 값 + 1 |
| `source` | string | `rsna` (CSV에서 가져옴) 또는 `reviewer` (검토자가 추가) |
| `created_by`, `updated_by` | string | 사용자 uid. `rsna` 박스는 처음 가져온 사용자 |
| `created_at`, `updated_at` | timestamp | |

- 처음 검토를 시작할 때(`workflow.save_status`로 검토 대기 → 검토 중) `review_labels.csv`의 박스를 `source: rsna`로 복사하고 `boxes_imported`를 `true`로 바꾼다. 그 뒤로는 Firestore의 박스가 기준이다. 시작 전에는 CSV 박스를 읽기 전용으로 보여준다. CSV 원본은 바뀌지 않는다.
- 화면의 박스 번호(1, 2, 3…)는 `order` 순서로 매긴다. 번호 자체는 저장하지 않는다. 박스를 지우면 뒤 번호가 당겨지므로, 의견은 번호가 아니라 `box_id`로 저장한다.
- 박스 추가, 수정, 삭제는 `workflow.can_work_on`이 참일 때만 허용한다.

## `opinions/{box_id}` — 박스별 의견

문서 ID를 박스의 `box_id`와 같게 해서, 박스 하나에 의견이 하나만 있게 한다. 다시 저장하면 덮어쓴다.

| 필드 | 타입 | 설명 |
|---|---|---|
| `opinion` | string | `agree` (음영 있음) / `disagree` (음영 없음) / `unsure` (판단 보류) |
| `comment` | string | 500자 이하. `disagree`이면 필수 |
| `reviewer_uid`, `reviewer_email` | string | 의견을 쓴 사용자 |
| `updated_at` | timestamp | |

`review.make_opinion`이 돌려주는 dict에서 `box`(화면 번호)를 빼고 저장한다. 읽을 때는 `annotations` 순서로 번호를 다시 붙여 `{번호: 의견}` 형태로 바꾼 뒤 `review.opinion_counts`, `review.build_report`에 넘긴다. 박스를 지우면 같은 ID의 의견도 함께 지운다.

## `reports/{report_id}` — 요약 보고서

검토를 완료할 때마다 하나씩 쌓는다. 다시 열었다가 또 완료하면 새 보고서가 생기므로 이전 보고서도 남는다.

| 필드 | 타입 | 설명 |
|---|---|---|
| `markdown` | string | `review.build_report` 결과 |
| `opinion_counts` | map | `review.opinion_counts` 결과 (`agree`, `disagree`, `unsure`, `missing`) |
| `box_count` | int | 보고서를 만들 때의 박스 수 |
| `created_by`, `created_at` | string, timestamp | |

완료 전에 `review.check_ready_to_complete`로 모든 박스에 의견이 있는지 확인한다.

## `history/{event_id}` — 작업 이력

`history.make_event` 결과를 그대로 저장한다. `created_at`만 `firestore.SERVER_TIMESTAMP`로 바꾼다.

| 필드 | 타입 | 설명 |
|---|---|---|
| `case_id` | string | |
| `action` | string | `assign`, `status`, `box_add`, `box_edit`, `box_delete`, `opinion`, `memo`, `report` |
| `actor_uid`, `actor_email` | string | 작업한 사용자 |
| `detail` | map | 종류별 내용. 예: 상태 변경 `{"from": "pending", "to": "in_review"}`, 배정 `{"to": uid, "to_email": ...}`, 박스 `{"box_id": ..., "box": 번호}` |
| `created_at` | timestamp | |

이력은 추가만 하고 고치거나 지우지 않는다.

## 저장 순서

변경과 이력이 어긋나지 않도록, 한 번의 작업은 Firestore `batch`로 함께 쓴다.

| 작업 | 함수 | 같은 batch에 쓰는 것 |
|---|---|---|
| 검토자 배정 | `workflow.save_assignment` | `cases` 업데이트 (`assigned_to`, `updated_at`) + `history` (`assign`) |
| 검토 시작·중단·다시 열기 | `workflow.save_status` | `cases` 업데이트 (`status`, `updated_at`, 다시 열면 `completed_at: null`) + `history` (`status`). 처음 시작할 때는 데이터셋 박스 복사와 `boxes_imported: true`도 함께 |
| 박스 추가·수정 | `annotations.add_box` / `update_box` | `annotations` 쓰기 + `history` (`box_add` / `box_edit`) |
| 박스 삭제 | `annotations.delete_box` | `annotations`, 같은 ID의 `opinions` 삭제 + `history` (`box_delete`) |
| 의견 저장 | `review.save_opinion` | `opinions` 쓰기 + `history` (`opinion`) |
| 메모 저장 | `review.save_memo` | `cases` 업데이트 (`memo`, `memo_updated_by`, `updated_at`) + `history` (`memo`) |
| 검토 완료 | `review.complete_review` | `reports` 추가 + `cases` 업데이트 (`status: completed`, `completed_at`) + `history` (`report`, `status`) |

조회 함수는 `workflow.get_review_case`, `workflow.list_reviewers`(관리자만), `annotations.load_review_boxes`, `review.load_opinions`, `review.load_reports`, `history.load_history`다. 모든 함수는 `id_token`으로 로그인 사용자를 확인하고, 역할은 `users/{uid}`에서 다시 읽는다.

## 권한

서버는 Firebase Admin SDK로 접속하므로 Firestore 보안 규칙을 거치지 않는다. 그래서 모든 권한 검사는 저장 전에 Python 함수에서 한다.

| 작업 | 관리자 | 배정된 검토자 | 다른 검토자 |
|---|---|---|---|
| 케이스·박스·의견·이력 보기 | ✅ | ✅ | ✅ |
| 검토자 배정 | ✅ | ❌ | ❌ |
| 검토 시작 / 중단 / 완료 | ✅ | ✅ | ❌ |
| 완료된 케이스 다시 열기 | ✅ | ❌ | ❌ |
| 박스 수정, 의견, 메모 (검토 중일 때만) | ✅ | ✅ | ❌ |

## A와 확인할 것

1. `cases/{case_id}`에 `memo`, `memo_updated_by`, `completed_at`, `boxes_imported` 필드를 추가해도 되는지
2. 검토자 목록은 우선 `workflow.list_reviewers`(C)로 만들었다. `services/users.py`로 옮기는 게 나은지
3. 케이스를 처음 검토할 때 CSV 박스를 `annotations`로 복사하는 방식이 괜찮은지
