"""Review workflow rules: reviewer assignment and case status changes.

These functions only decide whether a change is allowed and return the
fields to update. They never touch Firestore, so the caller saves the
result (and a history event) in one place.

`case` is a case dict as stored in Firestore (`status`, `assigned_to`, ...).
`actor` is the logged-in user dict from `services.session` (`uid`, `role`).
"""

PENDING = "pending"
IN_REVIEW = "in_review"
COMPLETED = "completed"
STATUSES = (PENDING, IN_REVIEW, COMPLETED)
STATUS_LABELS = {
    PENDING: "검토 대기",
    IN_REVIEW: "검토 중",
    COMPLETED: "검토 완료",
}

ADMIN = "admin"
REVIEWER = "user"
ROLES = (ADMIN, REVIEWER)

# (현재 상태, 다음 상태) -> 바꿀 수 있는 사람
#   "assignee": 배정된 검토자 또는 관리자
#   "admin":    관리자만
TRANSITIONS = {
    (PENDING, IN_REVIEW): "assignee",
    (IN_REVIEW, PENDING): "assignee",
    (IN_REVIEW, COMPLETED): "assignee",
    (COMPLETED, IN_REVIEW): "admin",
}


class WorkflowError(ValueError):
    """The requested change does not follow the review workflow."""


def _role(user: dict) -> str:
    role = user.get("role")
    if role not in ROLES:
        raise PermissionError("알 수 없는 사용자 권한입니다.")
    return role


def _uid(user: dict) -> str:
    uid = user.get("uid")
    if not isinstance(uid, str) or not uid.strip():
        raise PermissionError("사용자 정보가 올바르지 않습니다.")
    return uid


def _status(case: dict) -> str:
    status = case.get("status")
    if status not in STATUSES:
        raise WorkflowError(f"알 수 없는 케이스 상태입니다: {status}")
    return status


def is_admin(actor: dict) -> bool:
    return _role(actor) == ADMIN


def is_assignee(case: dict, actor: dict) -> bool:
    assigned = case.get("assigned_to")
    return assigned is not None and assigned == _uid(actor)


def can_work_on(case: dict, actor: dict) -> bool:
    """True when the actor may edit boxes, opinions and memos of this case.

    Work happens only while the case is in review, by its assigned
    reviewer or an admin. A completed case is read-only until reopened.
    """
    if _status(case) != IN_REVIEW:
        return False
    return is_admin(actor) or is_assignee(case, actor)


def assign_reviewer(case: dict, actor: dict, reviewer: dict | None) -> dict:
    """Assign (or with `reviewer=None`, unassign) the case's reviewer.

    `reviewer` is the chosen user's profile with `uid` and `role`.
    Only an admin may assign. A completed case cannot be reassigned, and
    a case in review always keeps a reviewer.
    """
    if not is_admin(actor):
        raise PermissionError("검토자 배정은 관리자만 할 수 있습니다.")

    status = _status(case)
    if status == COMPLETED:
        raise WorkflowError("검토 완료된 케이스는 검토자를 바꿀 수 없습니다.")

    if reviewer is None:
        if status == IN_REVIEW:
            raise WorkflowError("검토 중인 케이스는 검토자를 비울 수 없습니다.")
        new_uid = None
    else:
        new_uid = _uid(reviewer)
        _role(reviewer)

    if new_uid == case.get("assigned_to"):
        raise WorkflowError("이미 같은 검토자가 배정되어 있습니다.")

    return {"assigned_to": new_uid}


def allowed_next_statuses(case: dict, actor: dict) -> tuple[str, ...]:
    """Statuses the actor may move this case to right now, in workflow order."""
    status = _status(case)
    admin = is_admin(actor)
    assignee = is_assignee(case, actor)
    allowed = []
    for (current, target), who in TRANSITIONS.items():
        if current != status:
            continue
        if target == IN_REVIEW and status == PENDING and not case.get("assigned_to"):
            continue
        if admin or (who == "assignee" and assignee):
            allowed.append(target)
    return tuple(sorted(allowed, key=STATUSES.index))


def change_status(case: dict, actor: dict, new_status: str) -> dict:
    """Check one status change and return the fields to update."""
    if new_status not in STATUSES:
        raise WorkflowError(f"알 수 없는 케이스 상태입니다: {new_status}")

    status = _status(case)
    who = TRANSITIONS.get((status, new_status))
    if who is None:
        raise WorkflowError(
            f"'{STATUS_LABELS[status]}'에서 '{STATUS_LABELS[new_status]}'(으)로 바꿀 수 없습니다."
        )

    if status == PENDING and not case.get("assigned_to"):
        raise WorkflowError("검토자를 먼저 배정해야 검토를 시작할 수 있습니다.")

    if not (is_admin(actor) or (who == "assignee" and is_assignee(case, actor))):
        if who == "admin":
            raise PermissionError("검토 완료된 케이스는 관리자만 다시 열 수 있습니다.")
        raise PermissionError("배정된 검토자 또는 관리자만 상태를 바꿀 수 있습니다.")

    return {"status": new_status}
