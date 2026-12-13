import logging
from pathlib import Path

import cv2
import numpy as np
import streamlit as st
from services.session import require_login
from services.cases import get_cases as get_registered_cases
from services.storage import get_images, get_image_path
from pydicom.pixels import apply_modality_lut

from algorithms.canny import canny_edges
from services.annotations import (
    IMAGE_CLASSES,
    AnnotationDataError,
    boxes_fit_image,
    draw_lesion_boxes,
    load_lesion_cases,
)
from PIL import Image

from services import annotations, history, review, workflow
from services.dicom_utils import DicomReadError, read_dicom
from services.roi import project_roi, roi_statistics, select_roi
from services.roi_widget import roi_selector
from services.viewer_display import get_viewport, render_grayscale
from services.xray_classifier import MODEL_WEIGHTS, load_classifier, predict_xray, prepare_xray

user = require_login()
logger = logging.getLogger(__name__)
get_classifier = st.cache_resource(show_spinner=False)(load_classifier)
AI_RESULT_KEY = "review_ai_scores"
DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "rsna"
LABELS_CSV = DATA_DIR / "review_labels.csv"
CLASSES_CSV = DATA_DIR / "review_classes.csv"
EDGE_COLOR = (0, 230, 255)
CLASS_NAMES = {
    "Lung Opacity": "폐렴 의심 음영 (Lung Opacity)",
    "No Lung Opacity / Not Normal": "음영 없음 · 비정상 (No Lung Opacity / Not Normal)",
    "Normal": "정상 (Normal)",
}
SHORT_CLASS_NAMES = {
    "Lung Opacity": "폐렴 의심",
    "No Lung Opacity / Not Normal": "기타 비정상",
    "Normal": "정상",
}


@st.cache_data(show_spinner="병변 주석 CSV를 읽는 중입니다.")
def get_cases(labels_mtime: float, classes_mtime: float):
    return load_lesion_cases(LABELS_CSV, CLASSES_CSV)


def available_cases(cases):
    """Registered Firestore case dicts keyed by patient ID, for images that have CSV labels."""
    registered = {}

    for item in get_registered_cases(user["id_token"]):
        patient_id = item.get("patient_id")
        if patient_id in cases:
            registered[patient_id] = item

    return registered


@st.cache_data(ttl=60, show_spinner=False)
def get_review_stats(uid: str, _token: str):
    return review.load_review_stats(_token)


STATUS_ACTIONS = {
    (workflow.PENDING, workflow.IN_REVIEW): "검토 시작",
    (workflow.IN_REVIEW, workflow.PENDING): "검토 중단",
    (workflow.IN_REVIEW, workflow.COMPLETED): "검토 완료",
    (workflow.COMPLETED, workflow.IN_REVIEW): "다시 열기",
}
PENDING_ROI_KEY = "review_pending_roi"


def clear_box_edit():
    st.session_state.pop("review_box", None)
    st.session_state.pop(PENDING_ROI_KEY, None)


def clear_selection():
    clear_box_edit()
    st.session_state.pop("review_draw", None)
    st.session_state.pop(AI_RESULT_KEY, None)


def go_to_image(patient_id):
    """Button callback: open another image from the current list."""
    clear_selection()
    st.session_state["review_patient"] = patient_id


def change_list():
    """A new filter starts from its own first image instead of keeping the open one."""
    clear_selection()
    st.session_state.pop("review_patient", None)


def run_action(action, success_message):
    """Run one save; on success show the message after a rerun with fresh data."""
    try:
        action()
    except (PermissionError, ValueError) as exc:
        st.error(str(exc))
        return
    except Exception:
        logger.exception("Review save failed")
        st.error("저장하지 못했습니다. 잠시 후 다시 시도하세요.")
        return
    st.session_state["review_flash"] = success_message
    clear_box_edit()
    get_review_stats.clear()
    st.rerun()


def show_review_progress(review_case, actor, token, case_id, dataset_boxes, boxes, opinions, next_patient):
    st.subheader("검토 진행")
    status = review_case["status"]
    assigned = review_case.get("assigned_to")
    started = bool(review_case.get("boxes_imported"))

    status_col, reviewer_col, opinion_col = st.columns(3)
    status_col.metric("검토 상태", workflow.STATUS_LABELS[status])
    reviewer = review_case.get("assigned_email") or (assigned or "미배정")
    if assigned and assigned == actor["uid"]:
        reviewer += " (나)"
    reviewer_col.markdown(f"**담당 검토자**  \n{reviewer}")
    if started and boxes:
        done = len(boxes) - len(review.missing_boxes(opinions, len(boxes)))
        opinion_col.metric("의견 작성", f"{done} / {len(boxes)}")

    if workflow.is_admin(actor) and status != workflow.COMPLETED:
        reviewers = workflow.list_reviewers(token)
        labels = {None: "미배정", **{item["uid"]: item["email"] or item["uid"] for item in reviewers}}
        if assigned not in labels:
            labels[assigned] = review_case.get("assigned_email") or assigned
        options = list(labels)
        with st.form(f"review_assign_{case_id}"):
            chosen = st.selectbox(
                "검토자 배정", options, index=options.index(assigned), format_func=labels.get,
            )
            if not reviewers:
                st.caption("아직 검토자(일반 사용자) 계정이 없습니다.")
            if st.form_submit_button("배정 저장"):
                run_action(
                    lambda: workflow.save_assignment(case_id, chosen, token),
                    "검토자 배정을 저장했습니다.",
                )

    next_statuses = workflow.allowed_next_statuses(review_case, actor)
    if next_statuses:
        for column, target in zip(st.columns(len(next_statuses)), next_statuses):
            label = STATUS_ACTIONS[(status, target)]
            if not column.button(label, key=f"review_status_{target}", width="stretch"):
                continue
            if target == workflow.COMPLETED:
                run_action(lambda: review.complete_review(case_id, token), "검토를 완료하고 요약 보고서를 저장했습니다.")
            else:
                run_action(
                    lambda: workflow.save_status(case_id, target, token, dataset_boxes),
                    f"'{label}'을(를) 저장했습니다.",
                )
        if workflow.COMPLETED in next_statuses:
            missing = review.missing_boxes(opinions, len(boxes))
            if missing:
                st.caption(f"검토 완료 전에 모든 박스에 의견을 써 주세요. 남은 박스: {', '.join(map(str, missing))}번")
    elif status == workflow.PENDING and not assigned:
        st.info("관리자가 검토자를 배정하면 검토를 시작할 수 있습니다.")
    elif status != workflow.COMPLETED:
        st.caption("배정된 검토자만 검토를 진행할 수 있습니다. 지금은 읽기 전용입니다.")

    if status == workflow.COMPLETED and next_patient:
        st.button(
            "다음 영상으로 ▶", key="review_next_after_done",
            on_click=go_to_image, args=(next_patient,),
            help="지금 목록에서 다음 영상을 엽니다.",
        )


def show_opinion(review_box, number, entry, editable, started, token, case_id):
    if editable and review_box.box_id:
        kinds = list(review.OPINIONS)
        with st.form(f"review_opinion_{review_box.box_id}"):
            kind = st.radio(
                f"박스 {number} 의견", kinds,
                index=kinds.index(entry["opinion"]) if entry else None,
                format_func=review.OPINION_LABELS.get, horizontal=True,
            )
            comment = st.text_area(
                "코멘트", value=entry.get("comment", "") if entry else "",
                max_chars=review.MAX_COMMENT_LENGTH,
                placeholder="'음영 없음'을 고르면 이유를 적어 주세요.",
            )
            if st.form_submit_button("의견 저장"):
                if kind is None:
                    st.error("의견을 골라 주세요.")
                else:
                    run_action(
                        lambda: review.save_opinion(case_id, review_box.box_id, kind, comment, token),
                        f"박스 {number} 의견을 저장했습니다.",
                    )
    elif entry:
        text = f"**의견** · {review.OPINION_LABELS[entry['opinion']]}"
        if entry.get("comment"):
            text += f"  \n{entry['comment']}"
        st.markdown(text)
    elif started:
        st.caption("아직 이 박스에 의견이 없습니다.")
    else:
        st.caption("검토를 시작하면 박스별 의견을 쓸 수 있습니다.")


def show_box_editor(boxes, choice, image_size, token, case_id):
    pending = st.session_state.get(PENDING_ROI_KEY)
    st.markdown("**박스 편집**")
    if pending is None:
        st.caption("'박스 그리기'를 켜고 영상 위를 드래그하면 영역을 고를 수 있습니다.")
    else:
        st.write(f"고른 영역 · 좌상단 ({pending.left}, {pending.top}) · {pending.width} × {pending.height} px")
        add_col, update_col = st.columns(2)
        if add_col.button("새 박스로 추가", key="review_add_box", width="stretch"):
            run_action(
                lambda: annotations.add_box(case_id, pending, image_size, token),
                "새 박스를 추가했습니다.",
            )
        if choice is not None and update_col.button(
            f"박스 {choice + 1}을(를) 이 영역으로", key="review_update_box", width="stretch",
        ):
            run_action(
                lambda: annotations.update_box(case_id, boxes[choice].box_id, pending, image_size, token),
                f"박스 {choice + 1}을(를) 수정했습니다.",
            )
        if st.button("고른 영역 지우기", key="review_clear_roi"):
            st.session_state.pop(PENDING_ROI_KEY, None)
            st.rerun()

    if choice is not None:
        confirm = st.checkbox(f"박스 {choice + 1} 삭제 (의견도 함께 지워집니다)", key="review_delete_confirm")
        if st.button(f"박스 {choice + 1} 삭제", key="review_delete_box", disabled=not confirm):
            st.session_state.pop("review_delete_confirm", None)
            run_action(
                lambda: annotations.delete_box(case_id, boxes[choice].box_id, token),
                f"박스 {choice + 1}을(를) 삭제했습니다.",
            )


def show_memo(review_case, editable, token, case_id):
    st.subheader("메모")
    memo = review_case.get("memo") or ""
    if editable:
        with st.form(f"review_memo_{case_id}"):
            text = st.text_area(
                "케이스 메모", value=memo, max_chars=review.MAX_MEMO_LENGTH,
                placeholder="영상 전체에 대한 소견이나 추적 검사 의견을 적어 주세요.",
            )
            if st.form_submit_button("메모 저장"):
                run_action(lambda: review.save_memo(case_id, text, token), "메모를 저장했습니다.")
    else:
        st.write(memo or "(메모 없음)")


def report_pictures(picture, rows):
    """Overview JPEG and {box number: crop JPEG} for report rows, drawn on the plain image."""
    overview, crops = annotations.report_images(
        picture, [review.row_roi(row) for row in rows], [review.row_color(row) for row in rows],
    )
    return overview, {row["number"]: crop for row, crop in zip(rows, crops)}


def show_report_pictures(overview, crops, rows):
    st.image(overview, caption=f"전체 영상 · {review.OPINION_LEGEND}", width="stretch")
    for start in range(0, len(rows), 4):
        for column, row in zip(st.columns(4), rows[start:start + 4]):
            label = review.OPINION_LABELS.get(row.get("opinion"), "미작성")
            column.image(crops[row["number"]], caption=f"박스 {row['number']} · {label}", width="stretch")


def show_report(review_case, boxes, opinions, token, case_id, patient_id, picture):
    with st.expander("요약 보고서", expanded=review_case["status"] == workflow.COMPLETED):
        reports = review.load_reports(case_id, token)
        if reports:
            latest = reports[0]
            st.markdown(latest["markdown"])
            rows = latest.get("boxes")
            html_report = None
            if rows is not None:
                overview, crops = report_pictures(picture, rows)
                show_report_pictures(overview, crops, rows)
                html_report = review.build_report_html(latest, overview, crops)
            md_col, html_col = st.columns(2)
            md_col.download_button(
                "보고서 내려받기 (.md, 글자만)", latest["markdown"],
                file_name=f"review_{patient_id}.md", mime="text/markdown",
                key="review_report_download",
            )
            if html_report:
                html_col.download_button(
                    "보고서 내려받기 (.html, 그림 포함)", html_report,
                    file_name=f"review_{patient_id}.html", mime="text/html",
                    key="review_report_html",
                )
            if len(reports) > 1:
                st.caption(f"이전 보고서 {len(reports) - 1}개가 더 저장되어 있습니다.")
        elif review_case["status"] == workflow.IN_REVIEW:
            st.caption("미리보기입니다. '검토 완료'를 누르면 이 내용으로 저장됩니다.")
            st.markdown(review.build_report(
                review_case, [box.roi for box in boxes], opinions,
                review_case.get("memo", ""), review_case.get("assigned_email", ""),
            ))
            rows = review.report_rows([box.roi for box in boxes], opinions)
            show_report_pictures(*report_pictures(picture, rows), rows)
        else:
            st.caption("검토를 완료하면 요약 보고서가 저장됩니다.")


def show_history(token, case_id):
    with st.expander("작업 이력"):
        events = history.load_history(case_id, token)
        if not events:
            st.caption("아직 기록이 없습니다.")
            return
        kinds = ["all", *history.ACTION_LABELS]
        kind = st.selectbox(
            "기록 종류", kinds, format_func=lambda key: "전체" if key == "all" else history.ACTION_LABELS[key],
            key="review_history_kind",
        )
        shown = history.filter_events(events, action=kind)
        st.dataframe(
            {
                "시각": [review.format_time(event.get("created_at")) for event in shown],
                "사용자": [event.get("actor_email") or event.get("actor_uid") for event in shown],
                "내용": [history.describe_event(event) for event in shown],
            },
            hide_index=True,
        )


def show_review_stats(dataset_box_counts):
    with st.expander("전체 검토 통계"):
        try:
            items = get_review_stats(user["uid"], user["id_token"])
        except (PermissionError, ValueError) as exc:
            st.error(str(exc))
            return
        except Exception:
            logger.exception("Review stats load failed")
            st.error("검토 통계를 불러오지 못했습니다.")
            return
        stats = review.summarize_reviews(items, dataset_box_counts)
        if not stats["started"]:
            st.caption("아직 검토를 시작한 케이스가 없습니다.")
            return

        rate = stats["agree_rate"]
        started_col, completed_col, rate_col, change_col = st.columns(4)
        started_col.metric("검토 시작한 케이스", f"{stats['started']}개")
        completed_col.metric("검토 완료", f"{stats['completed']}개")
        rate_col.metric(
            "데이터셋 박스 일치율", "-" if rate is None else f"{rate * 100:.0f}%",
            help="의견을 쓴 RSNA 데이터셋 박스 중 검토자도 '음영 있음'으로 본 비율입니다.",
        )
        change_col.metric(
            "검토자 추가 / 삭제", f"{stats['added']} / {stats['removed']}",
            help="검토자가 새로 그린 박스 수 / 검토자가 지운 데이터셋 박스 수",
        )
        rows = stats["by_source"]
        st.dataframe(
            {
                "박스 출처": ["데이터셋", "검토자"],
                **{
                    label: [rows["rsna"][key], rows["reviewer"][key]]
                    for key, label in [*review.OPINION_LABELS.items(), ("missing", "의견 없음")]
                },
            },
            hide_index=True,
        )
        st.caption("검토를 시작한 모든 케이스 기준입니다. 검토 중인 케이스의 의견은 아직 바뀔 수 있습니다.")


def show_ai_comparison(dataset, pixels, image_key):
    st.subheader("AI 영상 분석")
    st.caption(f"TorchXRayVision {MODEL_WEIGHTS} · 선택한 흉부 X-ray 전체를 분석합니다.")
    result = st.session_state.get(AI_RESULT_KEY)
    if result is not None and result[0] != image_key:
        st.session_state.pop(AI_RESULT_KEY)
        result = None

    if st.button("선택 영상 AI 분석 실행", key="review_run_ai"):
        st.session_state.pop(AI_RESULT_KEY, None)
        result = None
        try:
            model_input = prepare_xray(dataset, pixels)
        except (TypeError, ValueError) as exc:
            st.error(str(exc))
        else:
            try:
                with st.spinner("AI 모델이 선택 영상을 분석하는 중입니다."):
                    scores = predict_xray(get_classifier(), model_input)
                    result = (image_key, scores)
                    st.session_state[AI_RESULT_KEY] = result
            except Exception:
                logger.exception("Review AI inference failed")
                st.error("AI 분석을 완료하지 못했습니다. 모델과 가중치 상태를 확인하세요.")

    if result is None:
        return None

    scores = result[1]
    st.markdown("**AI 모델 점수 상위 3개**")
    for column, (label, score) in zip(st.columns(3), scores[:3]):
        column.metric(label.replace("_", " "), f"{score:.3f}")
    st.caption("영상 전체의 모델 점수입니다. 실제 진단에는 사용하지 않습니다.")
    return dict(scores).get("Lung Opacity")


st.title("영상 검토")
st.caption("선택한 영상의 AI 점수를 확인한 뒤 RSNA 참고 주석과 대조합니다.")
if message := st.session_state.pop("review_flash", None):
    st.success(message)

if not (LABELS_CSV.exists() and CLASSES_CSV.exists()):
    st.info("data/rsna/에 검토용 CSV 파일을 넣어 주세요.")
    st.stop()

try:
    cases = get_cases(
        LABELS_CSV.stat().st_mtime,
        CLASSES_CSV.stat().st_mtime
    )
    registered = available_cases(cases)
except Exception:
    st.error("케이스 또는 병변 정보를 조회하지 못했습니다.")
    st.stop()

patient_ids = sorted(
    registered,
    key=lambda pid: (-len(cases[pid].boxes), pid)
)

if not patient_ids:
    st.info("등록된 RSNA 영상이 없습니다.")
    st.stop()

class_col, view_col = st.columns([3, 2])
class_filter = class_col.multiselect(
    "영상 분류", IMAGE_CLASSES, default=list(IMAGE_CLASSES),
    format_func=CLASS_NAMES.get, on_change=change_list,
)
view = view_col.selectbox(
    "검토 상태", workflow.CASE_VIEWS, format_func=workflow.CASE_VIEW_LABELS.get,
    key="review_view", on_change=change_list,
)
patient_ids = [patient_id for patient_id in patient_ids if cases[patient_id].image_class in class_filter]
if not patient_ids:
    st.warning("선택한 분류에 해당하는 영상이 없습니다.")
    st.stop()

# The open image stays in the list after its own status changes (e.g. '검토 시작' under '검토 대기').
current_patient = st.session_state.get("review_patient")
patient_ids = [
    patient_id for patient_id in patient_ids
    if patient_id == current_patient or workflow.matches_view(registered[patient_id], view, user["uid"])
]
if not patient_ids:
    st.info(f"'{workflow.CASE_VIEW_LABELS[view]}'에 해당하는 영상이 없습니다.")
    st.stop()


def image_label(pid):
    item = registered[pid]
    label = f"{pid} · 박스 {len(cases[pid].boxes)}개 · {workflow.STATUS_LABELS.get(item.get('status'), '-')}"
    if item.get("assigned_to") == user["uid"]:
        label += " · 내 담당"
    return label


if st.session_state.get("review_patient") not in patient_ids:
    st.session_state["review_patient"] = patient_ids[0]
position = patient_ids.index(st.session_state["review_patient"])
previous_patient = patient_ids[position - 1] if position > 0 else None
next_patient = patient_ids[position + 1] if position + 1 < len(patient_ids) else None

select_col, previous_col, next_col = st.columns([6, 1, 1], vertical_alignment="bottom")
patient_id = select_col.selectbox(
    f"검토할 영상 ({position + 1} / {len(patient_ids)}장)", patient_ids,
    format_func=image_label, key="review_patient", on_change=clear_selection,
)
previous_col.button(
    "◀ 이전", key="review_previous", width="stretch", disabled=previous_patient is None,
    on_click=go_to_image, args=(previous_patient,),
)
next_col.button(
    "다음 ▶", key="review_next", width="stretch", disabled=next_patient is None,
    on_click=go_to_image, args=(next_patient,),
)
case = cases[patient_id]

try:
    case_id = registered[patient_id]["case_id"]
    images = get_images(case_id, user["id_token"])

    image = next(
        (
            img for img in images
            if img.get("original_filename") == f"{patient_id}.dcm"
        ),
        None
    )

    if image is None:
        st.warning("해당 환자의 RSNA 등록 영상이 없습니다.")
        st.stop()

    source = get_image_path(
        case_id, image["image_id"], user["id_token"]
    )
    dataset, pixels = read_dicom(source)
    intensities = apply_modality_lut(pixels, dataset)
except (DicomReadError, OSError, ValueError, PermissionError) as exc:
    st.error(str(exc))
    st.stop()

lung_opacity = show_ai_comparison(dataset, pixels, (user["uid"], case_id, image["image_id"]))

height, width = pixels.shape
if not boxes_fit_image(case, width, height):
    st.error("CSV 박스가 영상 크기를 벗어납니다. 영상과 CSV가 같은 데이터셋인지 확인하세요.")
    st.stop()

token = user["id_token"]
try:
    review_case, actor = workflow.get_review_case(case_id, token)
    boxes = annotations.load_review_boxes(case_id, case.boxes, token)
    opinions = review.load_opinions(case_id, boxes, token)
except (PermissionError, ValueError) as exc:
    st.error(str(exc))
    st.stop()
except Exception:
    logger.exception("Review data load failed")
    st.error("검토 정보를 불러오지 못했습니다.")
    st.stop()

rois = [box.roi for box in boxes]
started = bool(review_case.get("boxes_imported"))
editable = workflow.can_work_on(review_case, actor)

info = st.columns(3)
info[0].metric("영상 분류", SHORT_CLASS_NAMES[case.image_class], help=case.image_class)
info[1].metric("병변 박스", f"{len(rois)}개", help="검토를 시작하면 검토자가 고친 박스 기준입니다.")
info[2].metric("촬영 방향", str(dataset.get("ViewPosition", "-")) or "-")

show_review_progress(review_case, actor, token, case_id, case.boxes, boxes, opinions, next_patient)

minimum, maximum = float(intensities.min()), float(intensities.max())
display = render_grayscale(
    intensities, (minimum + maximum) / 2, max(1e-6, maximum - minimum), 0,
    dataset.PhotometricInterpretation == "MONOCHROME1",
)

with st.expander("Canny 경계 보조 보기"):
    show_edges = st.toggle("경계 겹쳐 보기", key="review_canny")
    sigma_col, low_col, high_col = st.columns(3)
    sigma = sigma_col.slider("σ (px)", 0.0, 3.0, 1.5, 0.25, disabled=not show_edges)
    low = low_col.slider("낮은 임계값", 0, 100, 10, disabled=not show_edges)
    high = high_col.slider("높은 임계값", 0, 100, 30, disabled=not show_edges)
    if show_edges and low > high:
        st.warning("낮은 임계값은 높은 임계값보다 클 수 없습니다.")
        show_edges = False
    st.caption("Canny는 폐렴 판별이 아니라 박스 안 구조를 확인하는 보조 화면입니다.")

overlay = cv2.cvtColor(display, cv2.COLOR_GRAY2RGB)
if show_edges:
    overlay[canny_edges(intensities, low, high, sigma) > 0] = EDGE_COLOR

selected = st.session_state.get("review_box")
if selected is not None and selected >= len(rois):
    selected = None
    clear_box_edit()
boxed = draw_lesion_boxes(overlay, rois, selected, review.box_colors(opinions, len(rois)))

image_col, detail_col = st.columns([3, 2])
with image_col:
    drawing = editable and st.toggle(
        "박스 그리기", key="review_draw", help="켜고 영상 위를 드래그하면 새 박스나 수정할 영역을 고릅니다.",
    )
    if drawing:
        viewport = get_viewport(width, height, 1, 0, 0)
        pending = st.session_state.get(PENDING_ROI_KEY)
        drag = roi_selector(Image.fromarray(boxed), project_roi(viewport, pending) if pending else None)
        if drag is not None:
            chosen = select_roi(viewport, drag)
            if chosen is not None and chosen != pending:
                st.session_state[PENDING_ROI_KEY] = chosen
                st.rerun()
    else:
        st.image(boxed, width="stretch")
    st.caption(f"{review.OPINION_LEGEND} · 고른 박스는 굵은 선")
    st.caption(f"원본 크기 (가로 × 세로) · {width} × {height} px")

with detail_col:
    st.subheader("병변 박스")
    if lung_opacity is not None:
        st.metric("AI · Lung Opacity 점수", f"{lung_opacity:.3f}")
        st.caption("RSNA 참고 박스와 대조하는 영상 전체 점수입니다.")
    if not rois:
        st.info("병변 박스가 없습니다." if started else "이 영상에는 데이터셋 병변 박스가 없습니다.")
    else:
        st.dataframe(
            {
                "번호": [index + 1 for index in range(len(rois))],
                "좌상단 (x, y)": [f"({box.left}, {box.top})" for box in rois],
                "크기 (가로 × 세로)": [f"{box.width} × {box.height}" for box in rois],
                "출처": ["데이터셋" if box.source == "rsna" else "검토자" for box in boxes],
                "의견": [
                    review.OPINION_LABELS[opinions[number]["opinion"]] if number in opinions else "-"
                    for number in range(1, len(rois) + 1)
                ],
            },
            hide_index=True,
        )
        choice = st.radio(
            "자세히 볼 박스",
            [None, *range(len(rois))],
            format_func=lambda index: "선택 안 함" if index is None else f"박스 {index + 1}",
            horizontal=True,
            key="review_box",
        )
        if choice is not None:
            box = rois[choice]
            stats = roi_statistics(pixels, box)
            mean_col, variance_col = st.columns(2)
            mean_col.metric("평균", f"{stats.mean:,.2f}")
            variance_col.metric("분산 (모분산)", f"{stats.variance:,.2f}")
            crop = overlay[box.top:box.bottom, box.left:box.right]
            st.image(crop, caption=f"박스 {choice + 1} 확대", width="stretch")
            if show_edges:
                edge_ratio = float(np.mean(np.all(crop == EDGE_COLOR, axis=-1)))
                st.caption(f"박스 안 경계 픽셀 비율 · {edge_ratio * 100:.2f}%")
            show_opinion(boxes[choice], choice + 1, opinions.get(choice + 1), editable, started, token, case_id)

    if editable:
        st.divider()
        show_box_editor(boxes, st.session_state.get("review_box"), (width, height), token, case_id)

st.divider()
show_memo(review_case, editable, token, case_id)
show_report(review_case, boxes, opinions, token, case_id, patient_id, display)
show_history(token, case_id)
show_review_stats({pid: len(item.boxes) for pid, item in cases.items()})
