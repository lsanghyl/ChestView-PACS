"""Case history: who did what, and when.

An event is a plain dict saved at `cases/{case_id}/history/{event_id}`.
`make_event`, `describe_event`, `sort_events` and `filter_events` only work
on dicts; `add_event` and `load_history` read and write Firestore.
"""

from datetime import datetime, timezone

from firebase_admin import firestore

from services import workflow
from services.workflow import STATUS_LABELS

ASSIGN = "assign"
STATUS = "status"
BOX_ADD = "box_add"
BOX_EDIT = "box_edit"
BOX_DELETE = "box_delete"
OPINION = "opinion"
MEMO = "memo"
REPORT = "report"

ACTION_LABELS = {
    ASSIGN: "검토자 배정",
    STATUS: "상태 변경",
    BOX_ADD: "박스 추가",
    BOX_EDIT: "박스 수정",
    BOX_DELETE: "박스 삭제",
    OPINION: "박스 의견",
    MEMO: "메모",
    REPORT: "요약 보고서",
}

EVENT_FIELDS = ("case_id", "action", "actor_uid", "actor_email", "detail", "created_at")


class HistoryError(ValueError):
    """A history event is missing information or has the wrong shape."""


def _text(value, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise HistoryError(f"기록에 {name}이(가) 없습니다.")
    return value.strip()


def make_event(
    case_id: str,
    actor: dict,
    action: str,
    detail: dict | None = None,
    created_at: datetime | None = None,
) -> dict:
    """Build one history event for `actor` (the logged-in user dict)."""
    if action not in ACTION_LABELS:
        raise HistoryError(f"알 수 없는 기록 종류입니다: {action}")
    if detail is not None and not isinstance(detail, dict):
        raise HistoryError("기록 내용(detail)은 dict여야 합니다.")
    if created_at is None:
        created_at = datetime.now(timezone.utc)
    elif not isinstance(created_at, datetime) or created_at.tzinfo is None:
        raise HistoryError("기록 시간은 시간대가 있는 datetime이어야 합니다.")

    return {
        "case_id": _text(case_id, "케이스 ID"),
        "action": action,
        "actor_uid": _text(actor.get("uid"), "사용자 ID"),
        "actor_email": actor.get("email") or "",
        "detail": dict(detail or {}),
        "created_at": created_at,
    }


def _status_label(status) -> str:
    return STATUS_LABELS.get(status, str(status))


def describe_event(event: dict) -> str:
    """One Korean sentence for the history table."""
    action = event.get("action")
    detail = event.get("detail") or {}
    label = ACTION_LABELS.get(action, str(action))

    if action == ASSIGN:
        reviewer = detail.get("to_email") or detail.get("to")
        return f"{label}: {reviewer}" if reviewer else "검토자 배정 해제"
    if action == STATUS:
        return f"{label}: {_status_label(detail.get('from'))} → {_status_label(detail.get('to'))}"
    if action in (BOX_ADD, BOX_EDIT, BOX_DELETE, OPINION) and "box" in detail:
        return f"{label}: {detail['box']}번 박스"
    return label


def sort_events(events: list[dict], newest_first: bool = True) -> list[dict]:
    """Sort by `created_at`; events without a time go last."""
    timed = [event for event in events if isinstance(event.get("created_at"), datetime)]
    untimed = [event for event in events if not isinstance(event.get("created_at"), datetime)]
    timed.sort(key=lambda event: event["created_at"], reverse=newest_first)
    return timed + untimed


def filter_events(
    events: list[dict],
    action: str = "all",
    actor_uid: str | None = None,
) -> list[dict]:
    """Keep events of one action type and/or one user."""
    return [
        event
        for event in events
        if (action == "all" or event.get("action") == action)
        and (actor_uid is None or event.get("actor_uid") == actor_uid)
    ]


# --- Firestore ---------------------------------------------------------------


def add_event(batch, case_ref, event: dict) -> None:
    """Queue one event in `batch`; Firestore stamps the time when it commits."""
    batch.set(
        case_ref.collection("history").document(),
        {**event, "created_at": firestore.SERVER_TIMESTAMP},
    )


def load_history(case_id: str, id_token: str) -> list[dict]:
    """All events of one case, newest first. Any logged-in role may read."""
    workflow.current_actor(id_token)
    ref = workflow.case_ref(case_id)
    workflow.load_case(ref)
    return sort_events([doc.to_dict() for doc in ref.collection("history").stream()])
