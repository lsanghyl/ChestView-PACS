from datetime import datetime, timedelta, timezone

import pytest

from services.history import (
    ASSIGN,
    BOX_ADD,
    MEMO,
    STATUS,
    HistoryError,
    describe_event,
    filter_events,
    make_event,
    sort_events,
)

REVIEWER = {"uid": "rev-1", "role": "user", "email": "rev@example.com"}
ADMIN = {"uid": "admin-1", "role": "admin", "email": "admin@example.com"}
T0 = datetime(2026, 12, 11, 9, 0, tzinfo=timezone.utc)


def test_make_event_has_firestore_ready_fields():
    event = make_event("c1", REVIEWER, STATUS, {"from": "pending", "to": "in_review"}, T0)
    assert event == {
        "case_id": "c1",
        "action": STATUS,
        "actor_uid": "rev-1",
        "actor_email": "rev@example.com",
        "detail": {"from": "pending", "to": "in_review"},
        "created_at": T0,
    }


def test_make_event_defaults_to_now_in_utc():
    event = make_event("c1", REVIEWER, MEMO)
    assert event["created_at"].tzinfo is not None
    assert abs(datetime.now(timezone.utc) - event["created_at"]) < timedelta(seconds=5)
    assert event["detail"] == {}


def test_make_event_copies_detail():
    detail = {"box": 1}
    event = make_event("c1", REVIEWER, BOX_ADD, detail, T0)
    detail["box"] = 2
    assert event["detail"] == {"box": 1}


@pytest.mark.parametrize(
    "case_id, actor, action, detail, created_at",
    [
        ("", REVIEWER, MEMO, None, T0),
        ("c1", {"uid": ""}, MEMO, None, T0),
        ("c1", REVIEWER, "delete_everything", None, T0),
        ("c1", REVIEWER, MEMO, ["not", "dict"], T0),
        ("c1", REVIEWER, MEMO, None, datetime(2026, 12, 11)),
    ],
)
def test_make_event_rejects_bad_input(case_id, actor, action, detail, created_at):
    with pytest.raises(HistoryError):
        make_event(case_id, actor, action, detail, created_at)


def test_describe_event():
    status = make_event("c1", REVIEWER, STATUS, {"from": "pending", "to": "in_review"}, T0)
    assert describe_event(status) == "상태 변경: 검토 대기 → 검토 중"

    assign = make_event("c1", ADMIN, ASSIGN, {"to": "rev-1", "to_email": "rev@example.com"}, T0)
    assert describe_event(assign) == "검토자 배정: rev@example.com"
    assert describe_event(make_event("c1", ADMIN, ASSIGN, {"to": None}, T0)) == "검토자 배정 해제"

    assert describe_event(make_event("c1", REVIEWER, BOX_ADD, {"box": 3}, T0)) == "박스 추가: 3번 박스"
    assert describe_event(make_event("c1", REVIEWER, MEMO, None, T0)) == "메모"


def test_sort_events_newest_first_and_untimed_last():
    old = make_event("c1", REVIEWER, MEMO, None, T0)
    new = make_event("c1", REVIEWER, MEMO, None, T0 + timedelta(hours=1))
    untimed = {"case_id": "c1", "action": MEMO, "created_at": None}
    assert sort_events([old, untimed, new]) == [new, old, untimed]
    assert sort_events([new, untimed, old], newest_first=False) == [old, new, untimed]


def test_filter_events():
    events = [
        make_event("c1", REVIEWER, MEMO, None, T0),
        make_event("c1", ADMIN, ASSIGN, {"to": "rev-1"}, T0),
        make_event("c1", REVIEWER, STATUS, {"from": "pending", "to": "in_review"}, T0),
    ]
    assert filter_events(events) == events
    assert filter_events(events, action=ASSIGN) == [events[1]]
    assert filter_events(events, actor_uid="rev-1") == [events[0], events[2]]
    assert filter_events(events, action=MEMO, actor_uid="admin-1") == []
