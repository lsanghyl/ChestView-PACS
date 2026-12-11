from datetime import datetime, timezone

import pytest

from services.review import (
    AGREE,
    DISAGREE,
    MAX_COMMENT_LENGTH,
    MAX_MEMO_LENGTH,
    UNSURE,
    ReviewError,
    build_report,
    check_ready_to_complete,
    clean_memo,
    make_opinion,
    missing_boxes,
    opinion_counts,
)
from services.roi import ROI

REVIEWER = {"uid": "rev-1", "role": "user", "email": "rev@example.com"}
BOXES = (ROI(100, 200, 300, 450), ROI(600, 220, 780, 500), ROI(10, 10, 20, 20))
CASE = {"patient_id": "abc-123", "title": "RSNA - Lung Opacity", "status": "in_review"}


def opinion(box, kind=AGREE, comment=""):
    return make_opinion(box, kind, comment, REVIEWER, len(BOXES))


# --- 박스 의견 ---


def test_make_opinion_returns_saveable_dict():
    assert make_opinion(2, UNSURE, "  경계가 흐림 ", REVIEWER, 3) == {
        "box": 2,
        "opinion": UNSURE,
        "comment": "경계가 흐림",
        "reviewer_uid": "rev-1",
        "reviewer_email": "rev@example.com",
    }


def test_agree_and_unsure_need_no_comment():
    assert opinion(1)["comment"] == ""
    assert opinion(1, UNSURE)["comment"] == ""


def test_disagree_needs_comment():
    with pytest.raises(ReviewError):
        opinion(1, DISAGREE, "   ")
    assert opinion(1, DISAGREE, "정상 혈관 음영")["comment"] == "정상 혈관 음영"


@pytest.mark.parametrize("box", [0, 4, -1, 1.0, True, "1"])
def test_box_number_must_be_in_range(box):
    with pytest.raises(ReviewError):
        make_opinion(box, AGREE, "", REVIEWER, 3)


def test_unknown_opinion_is_rejected():
    with pytest.raises(ReviewError):
        make_opinion(1, "maybe", "", REVIEWER, 3)


def test_comment_length_limit():
    make_opinion(1, AGREE, "가" * MAX_COMMENT_LENGTH, REVIEWER, 3)
    with pytest.raises(ReviewError):
        make_opinion(1, AGREE, "가" * (MAX_COMMENT_LENGTH + 1), REVIEWER, 3)


def test_reviewer_needs_uid():
    with pytest.raises(ReviewError):
        make_opinion(1, AGREE, "", {"uid": ""}, 3)


# --- 메모 ---


def test_clean_memo():
    assert clean_memo("  우하엽 음영 확인  ") == "우하엽 음영 확인"
    assert clean_memo(None) == ""
    clean_memo("가" * MAX_MEMO_LENGTH)
    with pytest.raises(ReviewError):
        clean_memo("가" * (MAX_MEMO_LENGTH + 1))


# --- 진행 상황 ---


def test_counts_and_missing_boxes():
    opinions = {1: opinion(1), 3: opinion(3, DISAGREE, "작음")}
    assert missing_boxes(opinions, 3) == [2]
    assert opinion_counts(opinions, 3) == {AGREE: 1, DISAGREE: 1, UNSURE: 0, "missing": 1}


def test_counts_ignore_opinions_of_deleted_boxes():
    opinions = {1: opinion(1), 3: opinion(3)}
    assert opinion_counts(opinions, 2) == {AGREE: 1, DISAGREE: 0, UNSURE: 0, "missing": 1}


def test_ready_to_complete_only_when_every_box_has_opinion():
    with pytest.raises(ReviewError, match="2, 3번"):
        check_ready_to_complete({1: opinion(1)}, 3)
    check_ready_to_complete({box: opinion(box) for box in (1, 2, 3)}, 3)
    check_ready_to_complete({}, 0)


# --- 요약 보고서 ---


def test_report_lists_boxes_opinions_and_memo():
    opinions = {1: opinion(1), 2: opinion(2, DISAGREE, "혈관 | 음영\n겹침")}
    created = datetime(2026, 12, 11, 3, 30, tzinfo=timezone.utc)
    report = build_report(CASE, BOXES, opinions, " 추적 검사 권고 ", "rev@example.com", created)

    assert report.startswith("# 검토 요약 보고서")
    assert "- 환자 ID: abc-123" in report
    assert "- 상태: 검토 중" in report
    assert "- 작성 시각: 2026-12-11 12:30" in report  # 한국 시간
    assert "## 병변 박스 (3개)" in report
    assert "| 1 | (100, 200) | 200×250 | 동의 | - |" in report
    assert "| 2 | (600, 220) | 180×280 | 동의 안 함 | 혈관 \\| 음영 겹침 |" in report
    assert "| 3 | (10, 10) | 10×10 | 미작성 | - |" in report
    assert "동의 1개, 동의 안 함 1개, 애매함 0개, 미작성 1개" in report
    assert report.rstrip().endswith("추적 검사 권고")


def test_report_for_image_without_boxes():
    report = build_report({"patient_id": "n-1", "status": "completed"}, (), {})
    assert "## 병변 박스 (0개)" in report
    assert "병변 박스가 없는 영상입니다." in report
    assert "의견 요약" not in report
    assert "(메모 없음)" in report
    assert "- 작성 시각: -" in report
