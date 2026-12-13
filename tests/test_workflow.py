import pytest

from services.workflow import (
    COMPLETED,
    IN_REVIEW,
    PENDING,
    WorkflowError,
    matches_view,
    allowed_next_statuses,
    assign_reviewer,
    can_work_on,
    change_status,
)

ADMIN = {"uid": "admin-1", "role": "admin"}
REVIEWER = {"uid": "rev-1", "role": "user"}
OTHER = {"uid": "rev-2", "role": "user"}


def case(status=PENDING, assigned_to=None):
    return {"case_id": "c1", "status": status, "assigned_to": assigned_to}


# --- 검토자 배정 ---


def test_admin_assigns_reviewer():
    assert assign_reviewer(case(), ADMIN, REVIEWER) == {"assigned_to": "rev-1"}


def test_admin_reassigns_during_review():
    updates = assign_reviewer(case(IN_REVIEW, "rev-1"), ADMIN, OTHER)
    assert updates == {"assigned_to": "rev-2"}


def test_reviewer_cannot_assign():
    with pytest.raises(PermissionError):
        assign_reviewer(case(), REVIEWER, REVIEWER)


def test_cannot_reassign_completed_case():
    with pytest.raises(WorkflowError):
        assign_reviewer(case(COMPLETED, "rev-1"), ADMIN, OTHER)


def test_unassign_only_while_pending():
    assert assign_reviewer(case(PENDING, "rev-1"), ADMIN, None) == {"assigned_to": None}
    with pytest.raises(WorkflowError):
        assign_reviewer(case(IN_REVIEW, "rev-1"), ADMIN, None)


def test_same_reviewer_is_rejected():
    with pytest.raises(WorkflowError):
        assign_reviewer(case(PENDING, "rev-1"), ADMIN, REVIEWER)


def test_reviewer_profile_needs_uid_and_known_role():
    with pytest.raises(PermissionError):
        assign_reviewer(case(), ADMIN, {"uid": "", "role": "user"})
    with pytest.raises(PermissionError):
        assign_reviewer(case(), ADMIN, {"uid": "x", "role": "guest"})


# --- 상태 변경 ---


def test_assigned_reviewer_runs_full_review():
    current = case(PENDING, "rev-1")
    current |= change_status(current, REVIEWER, IN_REVIEW)
    assert current["status"] == IN_REVIEW
    current |= change_status(current, REVIEWER, COMPLETED)
    assert current["status"] == COMPLETED


def test_reviewer_can_send_case_back_to_pending():
    assert change_status(case(IN_REVIEW, "rev-1"), REVIEWER, PENDING) == {"status": PENDING}


def test_cannot_start_without_reviewer():
    with pytest.raises(WorkflowError):
        change_status(case(PENDING, None), ADMIN, IN_REVIEW)


def test_other_reviewer_cannot_change_status():
    with pytest.raises(PermissionError):
        change_status(case(PENDING, "rev-1"), OTHER, IN_REVIEW)


@pytest.mark.parametrize(
    "start, target",
    [(PENDING, COMPLETED), (COMPLETED, PENDING), (PENDING, PENDING), (IN_REVIEW, IN_REVIEW)],
)
def test_skipped_or_same_status_is_rejected(start, target):
    with pytest.raises(WorkflowError):
        change_status(case(start, "rev-1"), ADMIN, target)


def test_only_admin_reopens_completed_case():
    done = case(COMPLETED, "rev-1")
    with pytest.raises(PermissionError):
        change_status(done, REVIEWER, IN_REVIEW)
    assert change_status(done, ADMIN, IN_REVIEW) == {"status": IN_REVIEW}


def test_unknown_status_is_rejected():
    with pytest.raises(WorkflowError):
        change_status(case(PENDING, "rev-1"), ADMIN, "done")
    with pytest.raises(WorkflowError):
        change_status(case("draft", "rev-1"), ADMIN, IN_REVIEW)


def test_unknown_actor_role_is_rejected():
    with pytest.raises(PermissionError):
        change_status(case(PENDING, "rev-1"), {"uid": "rev-1", "role": "guest"}, IN_REVIEW)


# --- 버튼에 보여줄 다음 상태 ---


def test_allowed_next_statuses():
    assert allowed_next_statuses(case(PENDING, None), ADMIN) == ()
    assert allowed_next_statuses(case(PENDING, "rev-1"), REVIEWER) == (IN_REVIEW,)
    assert allowed_next_statuses(case(PENDING, "rev-1"), OTHER) == ()
    assert allowed_next_statuses(case(IN_REVIEW, "rev-1"), REVIEWER) == (PENDING, COMPLETED)
    assert allowed_next_statuses(case(COMPLETED, "rev-1"), REVIEWER) == ()
    assert allowed_next_statuses(case(COMPLETED, "rev-1"), ADMIN) == (IN_REVIEW,)


def test_allowed_next_statuses_match_change_status():
    actors = (ADMIN, REVIEWER, OTHER)
    for status in (PENDING, IN_REVIEW, COMPLETED):
        for assigned in (None, "rev-1"):
            current = case(status, assigned)
            for actor in actors:
                for target in (PENDING, IN_REVIEW, COMPLETED):
                    allowed = target in allowed_next_statuses(current, actor)
                    try:
                        change_status(current, actor, target)
                        works = True
                    except (WorkflowError, PermissionError):
                        works = False
                    assert allowed == works, (status, assigned, actor["uid"], target)


# --- 박스·의견 편집 권한 ---


def test_can_work_on_only_in_review_by_assignee_or_admin():
    assert can_work_on(case(IN_REVIEW, "rev-1"), REVIEWER)
    assert can_work_on(case(IN_REVIEW, "rev-1"), ADMIN)
    assert not can_work_on(case(IN_REVIEW, "rev-1"), OTHER)
    assert not can_work_on(case(PENDING, "rev-1"), REVIEWER)
    assert not can_work_on(case(COMPLETED, "rev-1"), ADMIN)


# --- 영상 목록 보기 ---


@pytest.mark.parametrize(
    ("view", "expected"),
    [("all", True), ("mine", True), (IN_REVIEW, True), (PENDING, False), (COMPLETED, False)],
)
def test_matches_view_for_my_case_in_review(view, expected):
    assert matches_view(case(IN_REVIEW, "rev-1"), view, "rev-1") is expected


def test_mine_view_excludes_other_or_unassigned_cases():
    assert not matches_view(case(IN_REVIEW, "rev-2"), "mine", "rev-1")
    assert not matches_view(case(), "mine", "rev-1")
    assert not matches_view(case(), "mine", None)


def test_unknown_view_is_rejected():
    with pytest.raises(WorkflowError):
        matches_view(case(), "later", "rev-1")
