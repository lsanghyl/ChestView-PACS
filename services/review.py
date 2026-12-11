"""Per-box review opinions, the reviewer memo, and the summary report.

These functions check input and build text; they never touch Firestore.
Opinions are kept as `{box_number: opinion_dict}` with 1-based box
numbers, matching the numbers drawn on the image by
`services.annotations.draw_lesion_boxes`.
"""

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone

from services.roi import ROI
from services.workflow import STATUS_LABELS

AGREE = "agree"
DISAGREE = "disagree"
UNSURE = "unsure"
OPINIONS = (AGREE, DISAGREE, UNSURE)
OPINION_LABELS = {
    AGREE: "동의",
    DISAGREE: "동의 안 함",
    UNSURE: "애매함",
}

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

    "동의 안 함" needs a comment so the next reader knows why.
    """
    _check_box_number(box, box_count)
    if opinion not in OPINIONS:
        raise ReviewError(f"알 수 없는 의견입니다: {opinion}")

    comment = (comment or "").strip()
    if len(comment) > MAX_COMMENT_LENGTH:
        raise ReviewError(f"코멘트는 {MAX_COMMENT_LENGTH}자 이하로 써 주세요.")
    if opinion == DISAGREE and not comment:
        raise ReviewError("'동의 안 함'을 고르면 이유를 코멘트로 적어 주세요.")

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


def check_ready_to_complete(opinions: Mapping[int, dict], box_count: int) -> None:
    """Raise unless every box has an opinion, so a case cannot be completed early."""
    missing = missing_boxes(opinions, box_count)
    if missing:
        numbers = ", ".join(str(box) for box in missing)
        raise ReviewError(f"의견을 아직 쓰지 않은 박스가 있습니다: {numbers}번")


def _cell(text: str) -> str:
    """Make text safe inside one Markdown table cell."""
    return " ".join(str(text).split()).replace("|", "\\|") or "-"


def _format_time(value: datetime | None) -> str:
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
        f"- 작성 시각: {_format_time(created_at)}",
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
            f"동의 {counts[AGREE]}개, 동의 안 함 {counts[DISAGREE]}개, "
            f"애매함 {counts[UNSURE]}개, 미작성 {counts['missing']}개",
        ]
    else:
        lines.append("병변 박스가 없는 영상입니다.")

    lines += ["", "## 메모", "", clean_memo(memo) or "(메모 없음)", ""]
    return "\n".join(lines)
