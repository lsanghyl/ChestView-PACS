"""Firestore save/load of the review workflow, run against an in-memory fake."""

import pytest

from services import annotations, auth, database, history, review, workflow
from services.roi import ROI
from tests.fake_firestore import FakeFirestore

ADMIN, REVIEWER, OTHER = "tok-admin", "tok-rev", "tok-other"
USERS = {
    "admin-1": {"email": "admin@example.com", "role": "admin"},
    "rev-1": {"email": "rev@example.com", "role": "user"},
    "rev-2": {"email": "other@example.com", "role": "user"},
}
TOKENS = {ADMIN: "admin-1", REVIEWER: "rev-1", OTHER: "rev-2"}
DATASET_BOXES = (ROI(100, 200, 300, 450), ROI(600, 220, 780, 500))
SIZE = (1024, 1024)


@pytest.fixture
def db(monkeypatch):
    fake = FakeFirestore()
    for uid, profile in USERS.items():
        fake.collection("users").document(uid).set(profile)
    fake.collection("cases").document("c1").set({
        "case_id": "c1", "patient_id": "p1", "title": "RSNA - Lung Opacity",
        "status": "pending", "assigned_to": None,
    })
    monkeypatch.setattr(database, "get_db", lambda: fake)
    monkeypatch.setattr(auth, "verify_token", lambda token: {"uid": TOKENS[token]})
    return fake


def case(db):
    return db.data("cases", "c1")


def actions(db):
    events = history.sort_events(list(db.children("cases", "c1", "history").values()), newest_first=False)
    return [event["action"] for event in events]


def start_review(db):
    workflow.save_assignment("c1", "rev-1", ADMIN)
    workflow.save_status("c1", workflow.IN_REVIEW, REVIEWER, DATASET_BOXES)


def box_ids(token=REVIEWER):
    return [box.box_id for box in annotations.load_review_boxes("c1", DATASET_BOXES, token)]


# --- 로그인 사용자 ---


def test_current_actor_reads_role_from_firestore(db):
    assert workflow.current_actor(REVIEWER) == {"uid": "rev-1", "role": "user", "email": "rev@example.com"}


def test_current_actor_rejects_user_without_profile(db, monkeypatch):
    monkeypatch.setattr(auth, "verify_token", lambda token: {"uid": "ghost"})
    with pytest.raises(PermissionError):
        workflow.current_actor("tok-ghost")


def test_unknown_case_is_reported(db):
    with pytest.raises(ValueError, match="존재하지 않는 케이스"):
        workflow.get_review_case("nope", REVIEWER)


# --- 검토자 배정 ---


def test_list_reviewers_is_admin_only(db):
    assert [user["uid"] for user in workflow.list_reviewers(ADMIN)] == ["rev-2", "rev-1"]
    with pytest.raises(PermissionError):
        workflow.list_reviewers(REVIEWER)


def test_save_assignment_updates_case_and_history_together(db):
    workflow.save_assignment("c1", "rev-1", ADMIN)
    assert case(db)["assigned_to"] == "rev-1"
    assert actions(db) == [history.ASSIGN]
    event = next(iter(db.children("cases", "c1", "history").values()))
    assert event["detail"] == {"from": None, "to": "rev-1", "to_email": "rev@example.com"}
    assert event["actor_uid"] == "admin-1"
    assert db.commits == 1


def test_failed_assignment_writes_nothing(db):
    with pytest.raises(PermissionError):
        workflow.save_assignment("c1", "rev-1", REVIEWER)
    with pytest.raises(ValueError):
        workflow.save_assignment("c1", "ghost", ADMIN)
    assert case(db)["assigned_to"] is None
    assert db.commits == 0


# --- 상태 변경 ---


def test_starting_review_copies_dataset_boxes_once(db):
    assert [box.box_id for box in annotations.load_review_boxes("c1", DATASET_BOXES, REVIEWER)] == [None, None]

    start_review(db)
    assert case(db)["status"] == workflow.IN_REVIEW
    assert case(db)["boxes_imported"] is True
    boxes = annotations.load_review_boxes("c1", DATASET_BOXES, REVIEWER)
    assert [box.roi for box in boxes] == list(DATASET_BOXES)
    assert {box.source for box in boxes} == {"rsna"}

    workflow.save_status("c1", workflow.PENDING, REVIEWER)
    workflow.save_status("c1", workflow.IN_REVIEW, REVIEWER, DATASET_BOXES)
    assert len(db.children("cases", "c1", "annotations")) == 2
    assert actions(db) == [history.ASSIGN, history.STATUS, history.STATUS, history.STATUS]


def test_save_status_refuses_completion_and_bad_users(db):
    workflow.save_assignment("c1", "rev-1", ADMIN)
    with pytest.raises(PermissionError):
        workflow.save_status("c1", workflow.IN_REVIEW, OTHER, DATASET_BOXES)
    with pytest.raises(workflow.WorkflowError):
        workflow.save_status("c1", workflow.COMPLETED, REVIEWER)
    assert case(db)["status"] == workflow.PENDING


# --- 박스 추가·수정·삭제 ---


def test_box_edits_need_review_in_progress(db):
    with pytest.raises(PermissionError):
        annotations.add_box("c1", ROI(0, 0, 10, 10), SIZE, ADMIN)


def test_add_update_delete_box(db):
    start_review(db)
    new_id = annotations.add_box("c1", ROI(10, 10, 60, 80), SIZE, REVIEWER)
    assert box_ids()[-1] == new_id
    assert annotations.load_review_boxes("c1", (), REVIEWER)[-1].source == "reviewer"

    annotations.update_box("c1", new_id, ROI(20, 20, 70, 90), SIZE, REVIEWER)
    assert annotations.load_review_boxes("c1", (), REVIEWER)[-1].roi == ROI(20, 20, 70, 90)

    first = box_ids()[0]
    review.save_opinion("c1", first, review.AGREE, "", REVIEWER)
    annotations.delete_box("c1", first, REVIEWER)
    assert first not in box_ids()
    assert first not in db.children("cases", "c1", "opinions")
    assert actions(db)[-4:] == [history.BOX_ADD, history.BOX_EDIT, history.OPINION, history.BOX_DELETE]


@pytest.mark.parametrize("roi", [ROI(0, 0, 0, 10), ROI(-1, 0, 10, 10), ROI(1000, 0, 1030, 10)])
def test_bad_boxes_are_rejected(db, roi):
    start_review(db)
    with pytest.raises(annotations.BoxError):
        annotations.add_box("c1", roi, SIZE, REVIEWER)


def test_other_reviewer_cannot_edit_boxes(db):
    start_review(db)
    with pytest.raises(PermissionError):
        annotations.delete_box("c1", box_ids()[0], OTHER)


# --- 의견·메모·검토 완료 ---


def test_opinions_follow_box_numbers(db):
    start_review(db)
    first, second = box_ids()
    review.save_opinion("c1", second, review.DISAGREE, "혈관 음영", REVIEWER)
    review.save_opinion("c1", second, review.UNSURE, "", REVIEWER)
    opinions = review.load_opinions("c1", annotations.load_review_boxes("c1", (), REVIEWER), REVIEWER)
    assert list(opinions) == [2]
    assert opinions[2]["opinion"] == review.UNSURE

    annotations.delete_box("c1", first, REVIEWER)
    opinions = review.load_opinions("c1", annotations.load_review_boxes("c1", (), REVIEWER), REVIEWER)
    assert list(opinions) == [1]


def test_opinion_rules_still_apply(db):
    start_review(db)
    with pytest.raises(review.ReviewError):
        review.save_opinion("c1", box_ids()[0], review.DISAGREE, "", REVIEWER)
    with pytest.raises(review.ReviewError):
        review.save_opinion("c1", "missing-box", review.AGREE, "", REVIEWER)
    with pytest.raises(PermissionError):
        review.save_opinion("c1", box_ids()[0], review.AGREE, "", OTHER)


def test_save_memo(db):
    start_review(db)
    review.save_memo("c1", "  우하엽 음영 확인 ", REVIEWER)
    assert case(db)["memo"] == "우하엽 음영 확인"
    assert case(db)["memo_updated_by"] == "rev-1"
    with pytest.raises(review.ReviewError):
        review.save_memo("c1", "우하엽 음영 확인", REVIEWER)


def test_complete_review_needs_every_opinion_then_saves_report(db):
    start_review(db)
    first, second = box_ids()
    review.save_opinion("c1", first, review.AGREE, "", REVIEWER)
    with pytest.raises(review.ReviewError, match="2번"):
        review.complete_review("c1", REVIEWER)
    assert case(db)["status"] == workflow.IN_REVIEW

    review.save_opinion("c1", second, review.DISAGREE, "정상 혈관", REVIEWER)
    review.save_memo("c1", "추적 검사 권고", REVIEWER)
    report_id = review.complete_review("c1", REVIEWER)

    assert case(db)["status"] == workflow.COMPLETED
    assert case(db)["completed_at"] is not None
    reports = review.load_reports("c1", OTHER)
    assert [report["report_id"] for report in reports] == [report_id]
    assert reports[0]["opinion_counts"] == {"agree": 1, "disagree": 1, "unsure": 0, "missing": 0}
    markdown = reports[0]["markdown"]
    assert "- 상태: 검토 완료" in markdown
    assert "- 검토자: rev@example.com" in markdown
    assert "| 2 | (600, 220) | 180×280 | 음영 없음 | 정상 혈관 |" in markdown
    assert "추적 검사 권고" in markdown
    assert actions(db)[-2:] == [history.REPORT, history.STATUS]
    assert reports[0]["patient_id"] == "p1"
    assert reports[0]["reviewer_email"] == "rev@example.com"
    assert reports[0]["memo"] == "추적 검사 권고"
    assert [(row["number"], row["left"], row["opinion"], row["comment"]) for row in reports[0]["boxes"]] == [
        (1, 100, "agree", ""), (2, 600, "disagree", "정상 혈관"),
    ]

    with pytest.raises(PermissionError):
        review.save_memo("c1", "완료 후 수정", REVIEWER)


def test_admin_reopens_completed_review(db):
    start_review(db)
    for box_id in box_ids():
        review.save_opinion("c1", box_id, review.AGREE, "", REVIEWER)
    review.complete_review("c1", REVIEWER)

    with pytest.raises(PermissionError):
        workflow.save_status("c1", workflow.IN_REVIEW, REVIEWER)
    workflow.save_status("c1", workflow.IN_REVIEW, ADMIN)
    assert case(db)["status"] == workflow.IN_REVIEW
    assert case(db)["completed_at"] is None
    assert len(db.children("cases", "c1", "annotations")) == 2


def test_case_without_boxes_completes_with_memo_only(db):
    workflow.save_assignment("c1", "rev-1", ADMIN)
    workflow.save_status("c1", workflow.IN_REVIEW, REVIEWER, ())
    review.complete_review("c1", REVIEWER)
    report = review.load_reports("c1", REVIEWER)[0]
    assert report["box_count"] == 0
    assert "병변 박스가 없는 영상입니다." in report["markdown"]


# --- 이력 조회 ---


def test_load_history_newest_first(db):
    start_review(db)
    events = history.load_history("c1", OTHER)
    assert [event["action"] for event in events] == [history.STATUS, history.ASSIGN]
    assert history.describe_event(events[0]) == "상태 변경: 검토 대기 → 검토 중"


def test_get_review_case_adds_reviewer_email(db):
    assert workflow.get_review_case("c1", OTHER)[0]["assigned_email"] == ""
    workflow.save_assignment("c1", "rev-1", ADMIN)
    review_case, actor = workflow.get_review_case("c1", OTHER)
    assert review_case["assigned_email"] == "rev@example.com"
    assert "assigned_email" not in case(db)
    assert actor["uid"] == "rev-2"


# --- 전체 검토 통계 ---


def test_load_review_stats_reads_started_cases_only(db):
    db.collection("cases").document("c2").set({"case_id": "c2", "patient_id": "p2", "status": "pending"})
    start_review(db)
    first, second = box_ids()
    review.save_opinion("c1", first, review.AGREE, "", REVIEWER)
    annotations.add_box("c1", ROI(10, 10, 50, 50), SIZE, REVIEWER)
    annotations.delete_box("c1", second, REVIEWER)

    items = review.load_review_stats(OTHER)

    assert [item["case_id"] for item in items] == ["c1"]
    assert items[0]["sources"] == ["rsna", "reviewer"]
    assert {number: entry["opinion"] for number, entry in items[0]["opinions"].items()} == {1: review.AGREE}
    stats = review.summarize_reviews(items, {"p1": 2})
    assert (stats["added"], stats["removed"], stats["agree_rate"]) == (1, 1, 1.0)


def test_load_review_stats_needs_login(db, monkeypatch):
    monkeypatch.setattr(auth, "verify_token", lambda token: {"uid": "ghost"})
    with pytest.raises(PermissionError):
        review.load_review_stats("tok-ghost")
