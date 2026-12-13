"""Review workflow: reviewer assignment and case status changes.

The rule functions (`assign_reviewer`, `change_status`, ...) only decide
whether a change is allowed and return the fields to update. The `save_*`
functions at the bottom check the logged-in user, apply those rules to the
case stored in Firestore, and write the change together with a history
event in one batch.

`case` is a case dict as stored in Firestore (`status`, `assigned_to`, ...).
`actor` is a user dict with `uid`, `role` and `email`.
"""

from firebase_admin import firestore

from services import auth, database

PENDING = "pending"
IN_REVIEW = "in_review"
COMPLETED = "completed"
STATUSES = (PENDING, IN_REVIEW, COMPLETED)
STATUS_LABELS = {
    PENDING: "검토 대기",
    IN_REVIEW: "검토 중",
    COMPLETED: "검토 완료",
}

ALL_CASES = "all"
MY_CASES = "mine"
CASE_VIEWS = (ALL_CASES, MY_CASES, *STATUSES)
CASE_VIEW_LABELS = {ALL_CASES: "전체", MY_CASES: "내 담당", **STATUS_LABELS}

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


def matches_view(case: dict, view: str, uid: str | None) -> bool:
    """Whether a case belongs in the image list view: all, mine, or one status."""
    if view == ALL_CASES:
        return True
    if view == MY_CASES:
        return bool(uid) and case.get("assigned_to") == uid
    if view in STATUSES:
        return case.get("status") == view
    raise WorkflowError("알 수 없는 목록 보기입니다.")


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


# --- Firestore ---------------------------------------------------------------


def current_actor(id_token: str) -> dict:
    """Verify the login token and read the user's role from Firestore."""
    decoded = auth.verify_token(id_token)
    uid = decoded["uid"]
    doc = database.get_db().collection("users").document(uid).get()
    profile = doc.to_dict() if doc.exists else None
    if not profile or profile.get("role") not in ROLES:
        raise PermissionError("접근 권한이 없습니다.")
    return {
        "uid": uid,
        "role": profile["role"],
        "email": profile.get("email") or decoded.get("email") or "",
    }


def case_ref(case_id: str):
    if not isinstance(case_id, str) or not case_id.strip():
        raise ValueError("케이스 ID가 없습니다.")
    return database.get_db().collection("cases").document(case_id)


def load_case(ref) -> dict:
    doc = ref.get()
    if not doc.exists:
        raise ValueError("존재하지 않는 케이스입니다.")
    return doc.to_dict()


def get_review_case(case_id: str, id_token: str) -> tuple[dict, dict]:
    """Return `(case, actor)` for the review page; any logged-in role may read.

    The case dict also gets `assigned_email` (not stored) for display.
    """
    actor = current_actor(id_token)
    case = load_case(case_ref(case_id))
    email = ""
    if case.get("assigned_to"):
        doc = database.get_db().collection("users").document(case["assigned_to"]).get()
        email = (doc.to_dict() or {}).get("email", "") if doc.exists else ""
    return {**case, "assigned_email": email}, actor


def list_reviewers(id_token: str) -> list[dict]:
    """Users with the reviewer role, for the admin's assignment menu."""
    if not is_admin(current_actor(id_token)):
        raise PermissionError("검토자 목록은 관리자만 볼 수 있습니다.")
    reviewers = []
    for doc in database.get_db().collection("users").stream():
        profile = doc.to_dict()
        if profile.get("role") == REVIEWER:
            reviewers.append({"uid": doc.id, "role": REVIEWER, "email": profile.get("email", "")})
    return sorted(reviewers, key=lambda user: (user["email"], user["uid"]))


def save_assignment(case_id: str, reviewer_uid: str | None, id_token: str) -> dict:
    """Assign or unassign the reviewer and record it in the history."""
    from services import history

    actor = current_actor(id_token)
    ref = case_ref(case_id)
    case = load_case(ref)
    db = database.get_db()

    reviewer = None
    if reviewer_uid is not None:
        doc = db.collection("users").document(reviewer_uid).get()
        if not doc.exists:
            raise ValueError("존재하지 않는 사용자입니다.")
        reviewer = {"uid": reviewer_uid, **doc.to_dict()}

    updates = assign_reviewer(case, actor, reviewer)
    batch = db.batch()
    batch.update(ref, {**updates, "updated_at": firestore.SERVER_TIMESTAMP})
    history.add_event(batch, ref, history.make_event(case_id, actor, history.ASSIGN, {
        "from": case.get("assigned_to"),
        "to": updates["assigned_to"],
        "to_email": reviewer.get("email", "") if reviewer else "",
    }))
    batch.commit()
    return updates


def save_status(case_id: str, new_status: str, id_token: str, dataset_boxes=()) -> dict:
    """Start, pause or reopen a review.

    Completing a review also needs the opinions and a report, so it goes
    through `services.review.complete_review` instead. When a review starts
    for the first time, the dataset boxes are copied into Firestore so the
    reviewer can edit them from then on.
    """
    from services import annotations, history

    if new_status == COMPLETED:
        raise WorkflowError("검토 완료는 모든 박스에 의견을 쓴 뒤 '검토 완료' 버튼으로 해 주세요.")

    actor = current_actor(id_token)
    ref = case_ref(case_id)
    case = load_case(ref)
    updates = change_status(case, actor, new_status)

    batch = database.get_db().batch()
    case_updates = {**updates, "updated_at": firestore.SERVER_TIMESTAMP}
    detail = {"from": case["status"], "to": new_status}
    if case["status"] == COMPLETED:
        case_updates["completed_at"] = None
    if new_status == IN_REVIEW and not case.get("boxes_imported"):
        detail["imported_boxes"] = annotations.import_dataset_boxes(batch, ref, dataset_boxes, actor)
        case_updates["boxes_imported"] = True

    batch.update(ref, case_updates)
    history.add_event(batch, ref, history.make_event(case_id, actor, history.STATUS, detail))
    batch.commit()
    return updates
