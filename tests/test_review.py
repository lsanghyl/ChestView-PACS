from datetime import datetime, timezone

import pytest

from services.review import (
    AGREE,
    DISAGREE,
    MAX_COMMENT_LENGTH,
    MAX_MEMO_LENGTH,
    NO_OPINION_COLOR,
    OPINION_COLORS,
    UNSURE,
    ReviewError,
    box_colors,
    build_report,
    build_report_html,
    report_rows,
    check_ready_to_complete,
    clean_memo,
    make_opinion,
    missing_boxes,
    opinion_counts,
    summarize_reviews,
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
    assert "| 1 | (100, 200) | 200×250 | 음영 있음 | - |" in report
    assert "| 2 | (600, 220) | 180×280 | 음영 없음 | 혈관 \\| 음영 겹침 |" in report
    assert "| 3 | (10, 10) | 10×10 | 미작성 | - |" in report
    assert "음영 있음 1개, 음영 없음 1개, 판단 보류 0개, 미작성 1개" in report
    assert report.rstrip().endswith("추적 검사 권고")


def test_report_for_image_without_boxes():
    report = build_report({"patient_id": "n-1", "status": "completed"}, (), {})
    assert "## 병변 박스 (0개)" in report
    assert "병변 박스가 없는 영상입니다." in report
    assert "의견 요약" not in report
    assert "(메모 없음)" in report
    assert "- 작성 시각: -" in report


# --- 박스 색 ---


def test_box_colors_follow_opinions():
    opinions = {1: opinion(1, AGREE), 3: opinion(3, UNSURE)}
    assert box_colors(opinions, 3) == [OPINION_COLORS[AGREE], NO_OPINION_COLOR, OPINION_COLORS[UNSURE]]


def test_box_colors_ignore_deleted_box_numbers():
    assert box_colors({3: opinion(3, AGREE)}, 2) == [NO_OPINION_COLOR, NO_OPINION_COLOR]


def test_opinion_colors_are_distinct():
    colors = [*OPINION_COLORS.values(), NO_OPINION_COLOR]
    assert len(set(colors)) == len(colors)


# --- 전체 검토 통계 ---


def stats_item(patient_id, status, sources, opinions):
    return {
        "patient_id": patient_id, "status": status, "sources": sources,
        "opinions": {number: {"opinion": kind} for number, kind in opinions.items()},
    }


def test_summarize_reviews_counts_opinions_by_source():
    items = [
        stats_item("p1", "completed", ["rsna", "rsna", "reviewer"], {1: AGREE, 2: DISAGREE, 3: AGREE}),
        stats_item("p2", "in_review", ["rsna"], {1: AGREE}),
        stats_item("p3", "in_review", ["reviewer"], {}),
    ]
    stats = summarize_reviews(items, {"p1": 3, "p2": 1, "p3": 1})

    assert stats["started"] == 3
    assert stats["completed"] == 1
    assert stats["by_source"]["rsna"] == {AGREE: 2, DISAGREE: 1, UNSURE: 0, "missing": 0}
    assert stats["by_source"]["reviewer"] == {AGREE: 1, DISAGREE: 0, UNSURE: 0, "missing": 1}
    assert stats["added"] == 2
    assert stats["removed"] == 2  # p1 lost one CSV box, p3 lost its only one
    assert stats["agree_rate"] == pytest.approx(2 / 3)


def test_summarize_reviews_without_rsna_opinions_has_no_rate():
    stats = summarize_reviews([stats_item("p1", "in_review", ["rsna"], {})], {})
    assert stats["agree_rate"] is None
    assert stats["removed"] == 0
    assert summarize_reviews([], {})["started"] == 0


# --- 그림이 들어간 HTML 보고서 ---


def saved_report():
    opinions = {1: opinion(1, AGREE), 2: opinion(2, DISAGREE, "혈관 <겹침>")}
    return {
        "patient_id": "abc-123", "title": "RSNA - Lung Opacity", "reviewer_email": "rev@example.com",
        "memo": "추적 검사 권고", "boxes": report_rows(BOXES[:2], opinions),
        "opinion_counts": opinion_counts(opinions, 2),
        "created_at": datetime(2026, 12, 13, 1, 30, tzinfo=timezone.utc),
    }


def test_report_rows_keep_position_and_opinion():
    rows = report_rows(BOXES, {2: opinion(2, UNSURE, "흐림")})
    assert rows[1] == {
        "number": 2, "left": 600, "top": 220, "right": 780, "bottom": 500, "opinion": UNSURE, "comment": "흐림",
    }
    assert rows[0]["opinion"] is None and rows[0]["comment"] == ""


def test_html_report_embeds_pictures_and_escapes_text():
    page = build_report_html(saved_report(), b"overview", {1: b"crop-1", 2: b"crop-2"})

    assert page.startswith("<!DOCTYPE html>")
    assert page.count("data:image/jpeg;base64,") == 3
    assert "혈관 &lt;겹침&gt;" in page and "<겹침>" not in page
    assert "2026-12-13 10:30" in page  # KST
    assert "음영 있음 1개, 음영 없음 1개, 판단 보류 0개, 미작성 0개" in page
    assert "추적 검사 권고" in page


def test_html_report_without_pictures_or_boxes():
    page = build_report_html({**saved_report(), "boxes": [], "memo": ""})
    assert "data:image/jpeg" not in page
    assert "병변 박스가 없는 영상입니다." in page
    assert "(메모 없음)" in page
