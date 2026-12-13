"""Per-box review opinions, the reviewer memo, and the summary report.

The functions above the Firestore section check input and build text only.
Opinions are kept as `{box_number: opinion_dict}` with 1-based box
numbers, matching the numbers drawn on the image by
`services.annotations.draw_lesion_boxes`.
"""

import html
from base64 import b64encode
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone

from firebase_admin import firestore

from services import database, workflow
from services.roi import ROI
from services.workflow import STATUS_LABELS

AGREE = "agree"
DISAGREE = "disagree"
UNSURE = "unsure"
OPINIONS = (AGREE, DISAGREE, UNSURE)
OPINION_LABELS = {
    AGREE: "음영 있음",
    DISAGREE: "음영 없음",
    UNSURE: "판단 보류",
}

# Box colors on the review image (RGB), so opinions show at a glance.
OPINION_COLORS = {
    AGREE: (0, 200, 83),
    DISAGREE: (255, 64, 64),
    UNSURE: (255, 214, 0),
}
NO_OPINION_COLOR = (170, 120, 255)
OPINION_LEGEND = "🟩 음영 있음 · 🟥 음영 없음 · 🟨 판단 보류 · 🟪 의견 없음"

MAX_COMMENT_LENGTH = 500
MAX_MEMO_LENGTH = 2000
KST = timezone(timedelta(hours=9), "KST")


class ReviewError(ValueError):
    """A review opinion, memo or report request is not valid."""


def _check_box_number(box: int, box_count: int) -> int:
    if isinstance(box, bool) or not isinstance(box, int):
        raise ReviewError("박스 번호는 정수여야 합니다.")
    if not 1 <= box <= box_count:
        raise ReviewError(f"박스 번호는 1부터 {box_count}까지입니다.")
    return box


def make_opinion(
    box: int,
    opinion: str,
    comment: str,
    reviewer: dict,
    box_count: int,
) -> dict:
    """Check one box opinion and return it as a dict ready to save.

    "음영 없음" (disagreeing with the box) needs a comment so the next reader knows why.
    """
    _check_box_number(box, box_count)
    if opinion not in OPINIONS:
        raise ReviewError(f"알 수 없는 의견입니다: {opinion}")

    comment = (comment or "").strip()
    if len(comment) > MAX_COMMENT_LENGTH:
        raise ReviewError(f"코멘트는 {MAX_COMMENT_LENGTH}자 이하로 써 주세요.")
    if opinion == DISAGREE and not comment:
        raise ReviewError(f"'{OPINION_LABELS[DISAGREE]}'을 고르면 이유를 코멘트로 적어 주세요.")

    uid = reviewer.get("uid")
    if not isinstance(uid, str) or not uid.strip():
        raise ReviewError("검토자 정보가 올바르지 않습니다.")

    return {
        "box": box,
        "opinion": opinion,
        "comment": comment,
        "reviewer_uid": uid,
        "reviewer_email": reviewer.get("email") or "",
    }


def clean_memo(text: str | None) -> str:
    """Trim the case memo and check its length. An empty memo is allowed."""
    memo = (text or "").strip()
    if len(memo) > MAX_MEMO_LENGTH:
        raise ReviewError(f"메모는 {MAX_MEMO_LENGTH}자 이하로 써 주세요.")
    return memo


def missing_boxes(opinions: Mapping[int, dict], box_count: int) -> list[int]:
    """Box numbers that have no opinion yet."""
    return [box for box in range(1, box_count + 1) if box not in opinions]


def opinion_counts(opinions: Mapping[int, dict], box_count: int) -> dict[str, int]:
    """How many boxes got each opinion, plus how many are still missing.

    Opinions for box numbers outside 1..box_count (for example after a
    box was deleted) are ignored.
    """
    counts = {key: 0 for key in OPINIONS}
    for box in range(1, box_count + 1):
        if box in opinions:
            counts[opinions[box]["opinion"]] += 1
    counts["missing"] = len(missing_boxes(opinions, box_count))
    return counts


def box_colors(opinions: Mapping[int, dict], box_count: int) -> list[tuple[int, int, int]]:
    """One RGB color per box number 1..box_count, from its saved opinion."""
    return [
        OPINION_COLORS[opinions[box]["opinion"]] if box in opinions else NO_OPINION_COLOR
        for box in range(1, box_count + 1)
    ]


def check_ready_to_complete(opinions: Mapping[int, dict], box_count: int) -> None:
    """Raise unless every box has an opinion, so a case cannot be completed early."""
    missing = missing_boxes(opinions, box_count)
    if missing:
        numbers = ", ".join(str(box) for box in missing)
        raise ReviewError(f"의견을 아직 쓰지 않은 박스가 있습니다: {numbers}번")


def _cell(text: str) -> str:
    """Make text safe inside one Markdown table cell."""
    return " ".join(str(text).split()).replace("|", "\\|") or "-"


def format_time(value: datetime | None) -> str:
    if not isinstance(value, datetime):
        return "-"
    if value.tzinfo is not None:
        value = value.astimezone(KST)
    return value.strftime("%Y-%m-%d %H:%M")


def build_report(
    case: dict,
    boxes: Sequence[ROI],
    opinions: Mapping[int, dict],
    memo: str = "",
    reviewer_email: str = "",
    created_at: datetime | None = None,
) -> str:
    """Build the Markdown summary report for one case."""
    counts = opinion_counts(opinions, len(boxes))
    status = case.get("status")

    lines = [
        "# 검토 요약 보고서",
        "",
        f"- 환자 ID: {case.get('patient_id') or '-'}",
        f"- 케이스: {case.get('title') or '-'}",
        f"- 상태: {STATUS_LABELS.get(status, status or '-')}",
        f"- 검토자: {reviewer_email or '-'}",
        f"- 작성 시각: {format_time(created_at)}",
        "",
        f"## 병변 박스 ({len(boxes)}개)",
        "",
    ]

    if boxes:
        lines += [
            "| 번호 | 위치 (x, y) | 크기 (가로×세로) | 의견 | 코멘트 |",
            "|---|---|---|---|---|",
        ]
        for number, box in enumerate(boxes, start=1):
            entry = opinions.get(number)
            label = OPINION_LABELS[entry["opinion"]] if entry else "미작성"
            comment = entry.get("comment", "") if entry else ""
            lines.append(
                f"| {number} | ({box.left}, {box.top}) | {box.width}×{box.height} "
                f"| {label} | {_cell(comment)} |"
            )
        lines += [
            "",
            "## 의견 요약",
            "",
            ", ".join(f"{OPINION_LABELS[key]} {counts[key]}개" for key in OPINIONS)
            + f", 미작성 {counts['missing']}개",
        ]
    else:
        lines.append("병변 박스가 없는 영상입니다.")

    lines += ["", "## 메모", "", clean_memo(memo) or "(메모 없음)", ""]
    return "\n".join(lines)


def report_rows(boxes: Sequence[ROI], opinions: Mapping[int, dict]) -> list[dict]:
    """Box positions with their opinions, saved with a report so it can be redrawn later."""
    rows = []
    for number, box in enumerate(boxes, start=1):
        entry = opinions.get(number) or {}
        rows.append({
            "number": number,
            "left": box.left, "top": box.top, "right": box.right, "bottom": box.bottom,
            "opinion": entry.get("opinion"),
            "comment": entry.get("comment", ""),
        })
    return rows


def row_roi(row: Mapping) -> ROI:
    return ROI(int(row["left"]), int(row["top"]), int(row["right"]), int(row["bottom"]))


def row_color(row: Mapping) -> tuple[int, int, int]:
    return OPINION_COLORS.get(row.get("opinion"), NO_OPINION_COLOR)


def _data_uri(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + b64encode(jpeg).decode("ascii")


def build_report_html(
    report: Mapping, overview_jpeg: bytes | None = None, crop_jpegs: Mapping[int, bytes] | None = None,
) -> str:
    """One self-contained HTML file (pictures included) for a saved report.

    `report` is a saved report dict with the snapshot fields written by
    `complete_review` (`patient_id`, `title`, `reviewer_email`, `memo`, `boxes`).
    """
    crop_jpegs = crop_jpegs or {}
    text = html.escape
    rows = list(report.get("boxes") or [])
    counts = report.get("opinion_counts") or {}

    parts = [
        "<!DOCTYPE html>",
        '<html lang="ko"><head><meta charset="utf-8">',
        f"<title>검토 요약 보고서 - {text(str(report.get('patient_id') or '-'))}</title>",
        "<style>",
        "body{font-family:sans-serif;max-width:900px;margin:24px auto;padding:0 16px;color:#222}",
        "table{border-collapse:collapse;width:100%}th,td{border:1px solid #ccc;padding:6px;"
        "text-align:left;vertical-align:top}th{background:#f3f3f3}",
        ".overview{max-width:100%;border:1px solid #ccc}.crop{max-width:160px;max-height:160px}",
        ".swatch{display:inline-block;width:12px;height:12px;margin-right:4px;border-radius:2px}",
        ".memo{white-space:pre-wrap;border:1px solid #ddd;padding:8px}.note{color:#777;font-size:12px}",
        "</style></head><body>",
        "<h1>검토 요약 보고서</h1>",
        "<ul>",
        f"<li>환자 ID: {text(str(report.get('patient_id') or '-'))}</li>",
        f"<li>케이스: {text(str(report.get('title') or '-'))}</li>",
        f"<li>상태: {STATUS_LABELS[workflow.COMPLETED]}</li>",
        f"<li>검토자: {text(str(report.get('reviewer_email') or '-'))}</li>",
        f"<li>작성 시각: {format_time(report.get('created_at'))}</li>",
        "</ul>",
    ]
    if overview_jpeg:
        parts += [
            "<h2>전체 영상</h2>",
            f'<img class="overview" alt="박스가 표시된 전체 영상" src="{_data_uri(overview_jpeg)}">',
            f'<p class="note">{text(OPINION_LEGEND)}</p>',
        ]

    parts.append(f"<h2>병변 박스 ({len(rows)}개)</h2>")
    if rows:
        parts.append(
            "<table><tr><th>번호</th><th>확대</th><th>위치 (x, y)</th>"
            "<th>크기 (가로×세로)</th><th>의견</th><th>코멘트</th></tr>"
        )
        for row in rows:
            box = row_roi(row)
            red, green, blue = row_color(row)
            label = OPINION_LABELS.get(row.get("opinion"), "미작성")
            crop = crop_jpegs.get(row["number"])
            image = f'<img class="crop" alt="박스 {row["number"]} 확대" src="{_data_uri(crop)}">' if crop else "-"
            parts.append(
                f"<tr><td>{row['number']}</td><td>{image}</td><td>({box.left}, {box.top})</td>"
                f"<td>{box.width}×{box.height}</td>"
                f'<td><span class="swatch" style="background:rgb({red},{green},{blue})"></span>{text(label)}</td>'
                f"<td>{text(row.get('comment') or '-')}</td></tr>"
            )
        parts.append("</table>")
        summary = ", ".join(f"{OPINION_LABELS[key]} {counts.get(key, 0)}개" for key in OPINIONS)
        parts.append(f"<h2>의견 요약</h2><p>{text(summary)}, 미작성 {counts.get('missing', 0)}개</p>")
    else:
        parts.append("<p>병변 박스가 없는 영상입니다.</p>")

    parts += [
        "<h2>메모</h2>",
        f'<div class="memo">{text(clean_memo(report.get("memo")) or "(메모 없음)")}</div>',
        '<p class="note">교육용 프로토타입에서 만든 보고서이며 실제 진단에 사용하지 않습니다.</p>',
        "</body></html>",
    ]
    return "\n".join(parts)


SOURCES = ("rsna", "reviewer")


def summarize_reviews(items: Sequence[Mapping], dataset_box_counts: Mapping[str, int]) -> dict:
    """Totals over every case whose review has started.

    Each item has `patient_id`, `status`, `sources` (box source in on-screen
    order) and `opinions` ({box_number: opinion}). `dataset_box_counts` maps a
    patient ID to its number of CSV boxes, to count dataset boxes the reviewer
    deleted.
    """
    by_source = {source: {**{key: 0 for key in OPINIONS}, "missing": 0} for source in SOURCES}
    added = removed = completed = 0
    for item in items:
        sources = list(item["sources"])
        opinions = item["opinions"]
        for number, source in enumerate(sources, start=1):
            counts = by_source["rsna" if source == "rsna" else "reviewer"]
            counts[opinions[number]["opinion"] if number in opinions else "missing"] += 1
        added += sum(source != "rsna" for source in sources)
        if item.get("patient_id") in dataset_box_counts:
            removed += max(0, dataset_box_counts[item["patient_id"]] - sources.count("rsna"))
        completed += item.get("status") == workflow.COMPLETED

    rsna = by_source["rsna"]
    judged = sum(rsna[key] for key in OPINIONS)
    return {
        "started": len(items),
        "completed": completed,
        "by_source": by_source,
        "added": added,
        "removed": removed,
        "agree_rate": rsna[AGREE] / judged if judged else None,
    }


# --- Firestore ---------------------------------------------------------------
#
# Opinions:  cases/{case_id}/opinions/{box_id}   (one per saved box)
# Memo:      fields `memo`, `memo_updated_by` on cases/{case_id}
# Reports:   cases/{case_id}/reports/{report_id} (one per completed review)


def _numbered(boxes) -> dict[str, int]:
    """box_id -> 1-based number, from `annotations.load_review_boxes` output."""
    return {box.box_id: number for number, box in enumerate(boxes, start=1) if box.box_id}


def _read_opinions(ref, boxes) -> dict[int, dict]:
    numbers = _numbered(boxes)
    opinions = {}
    for doc in ref.collection("opinions").stream():
        if doc.id in numbers:
            opinions[numbers[doc.id]] = {**doc.to_dict(), "box": numbers[doc.id]}
    return opinions


def load_opinions(case_id: str, boxes, id_token: str) -> dict[int, dict]:
    """Saved opinions keyed by the on-screen box number."""
    workflow.current_actor(id_token)
    ref = workflow.case_ref(case_id)
    workflow.load_case(ref)
    return _read_opinions(ref, boxes)


def _editable(case_id: str, id_token: str):
    actor = workflow.current_actor(id_token)
    ref = workflow.case_ref(case_id)
    case = workflow.load_case(ref)
    if not workflow.can_work_on(case, actor):
        raise PermissionError("검토 중인 케이스에서 배정된 검토자나 관리자만 고칠 수 있습니다.")
    return actor, ref, case


def save_opinion(case_id: str, box_id: str, opinion: str, comment: str, id_token: str) -> dict:
    """Save (or overwrite) the opinion for one saved box."""
    from services import annotations, history

    actor, ref, _ = _editable(case_id, id_token)
    boxes = annotations.load_review_boxes(case_id, (), id_token)
    numbers = _numbered(boxes)
    if box_id not in numbers:
        raise ReviewError("존재하지 않는 박스입니다.")

    entry = make_opinion(numbers[box_id], opinion, comment, actor, len(boxes))
    data = {key: value for key, value in entry.items() if key != "box"}
    batch = database.get_db().batch()
    batch.set(ref.collection("opinions").document(box_id), {**data, "updated_at": firestore.SERVER_TIMESTAMP})
    history.add_event(batch, ref, history.make_event(case_id, actor, history.OPINION, {
        "box_id": box_id, "box": entry["box"], "opinion": opinion,
    }))
    batch.commit()
    return entry


def save_memo(case_id: str, text: str, id_token: str) -> str:
    """Save the case memo and record it in the history."""
    from services import history

    actor, ref, case = _editable(case_id, id_token)
    memo = clean_memo(text)
    if memo == (case.get("memo") or ""):
        raise ReviewError("메모가 바뀌지 않았습니다.")

    batch = database.get_db().batch()
    batch.update(ref, {"memo": memo, "memo_updated_by": actor["uid"], "updated_at": firestore.SERVER_TIMESTAMP})
    history.add_event(batch, ref, history.make_event(case_id, actor, history.MEMO, {"length": len(memo)}))
    batch.commit()
    return memo


def complete_review(case_id: str, id_token: str) -> str:
    """Finish a review: check every box has an opinion, save the report, set completed."""
    from services import annotations, history

    actor = workflow.current_actor(id_token)
    ref = workflow.case_ref(case_id)
    case = workflow.load_case(ref)
    updates = workflow.change_status(case, actor, workflow.COMPLETED)

    boxes = annotations.load_review_boxes(case_id, (), id_token)
    opinions = _read_opinions(ref, boxes)
    check_ready_to_complete(opinions, len(boxes))

    reviewer_email = actor["email"]
    if case.get("assigned_to") and case["assigned_to"] != actor["uid"]:
        doc = database.get_db().collection("users").document(case["assigned_to"]).get()
        reviewer_email = (doc.to_dict() or {}).get("email", "") if doc.exists else ""

    markdown = build_report(
        {**case, **updates},
        [box.roi for box in boxes],
        opinions,
        case.get("memo", ""),
        reviewer_email,
        datetime.now(timezone.utc),
    )
    report_ref = ref.collection("reports").document()
    batch = database.get_db().batch()
    batch.set(report_ref, {
        "markdown": markdown,
        # Snapshot for the HTML report: the boxes may change if the case is reopened later.
        "patient_id": case.get("patient_id"),
        "title": case.get("title"),
        "reviewer_email": reviewer_email,
        "memo": clean_memo(case.get("memo", "")),
        "boxes": report_rows([box.roi for box in boxes], opinions),
        "opinion_counts": opinion_counts(opinions, len(boxes)),
        "box_count": len(boxes),
        "created_by": actor["uid"],
        "created_at": firestore.SERVER_TIMESTAMP,
    })
    batch.update(ref, {
        **updates,
        "completed_at": firestore.SERVER_TIMESTAMP,
        "updated_at": firestore.SERVER_TIMESTAMP,
    })
    history.add_event(batch, ref, history.make_event(case_id, actor, history.REPORT, {"report_id": report_ref.id}))
    history.add_event(batch, ref, history.make_event(case_id, actor, history.STATUS, {
        "from": case["status"], "to": updates["status"],
    }))
    batch.commit()
    return report_ref.id


def load_reports(case_id: str, id_token: str) -> list[dict]:
    """Saved reports of one case, newest first."""
    workflow.current_actor(id_token)
    ref = workflow.case_ref(case_id)
    workflow.load_case(ref)
    reports = [{"report_id": doc.id, **doc.to_dict()} for doc in ref.collection("reports").stream()]
    oldest = datetime.min.replace(tzinfo=timezone.utc)
    return sorted(reports, key=lambda report: report.get("created_at") or oldest, reverse=True)


def load_review_stats(id_token: str) -> list[dict]:
    """Boxes and opinions of every started case, for `summarize_reviews`."""
    from services import annotations

    workflow.current_actor(id_token)
    items = []
    for doc in database.get_db().collection("cases").stream():
        case = doc.to_dict()
        if not case.get("boxes_imported"):
            continue
        ref = workflow.case_ref(doc.id)
        boxes = annotations.read_saved_boxes(ref)
        items.append({
            "case_id": doc.id,
            "patient_id": case.get("patient_id"),
            "status": case.get("status"),
            "sources": [box.source for box in boxes],
            "opinions": _read_opinions(ref, boxes),
        })
    return items
