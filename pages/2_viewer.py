import logging

import numpy as np
import plotly.graph_objects as go
import streamlit as st
from pydicom.pixels import apply_modality_lut

from algorithms.gaussian import gaussian_filter, gaussian_kernel_size
from services.dicom_utils import DicomReadError, read_dicom
from services.roi import project_roi, roi_statistics, select_roi
from services.roi_widget import roi_selector
from services.viewer_display import get_viewport, render_grayscale
from services.xray_classifier import MODEL_WEIGHTS, load_classifier, predict_xray, prepare_xray
from services.session import require_login
from services.cases import get_cases
from services.storage import get_images, get_image_path
from algorithms.clahe import apply_clahe
from algorithms.canny import canny_edges

user = require_login()
logger = logging.getLogger(__name__)
get_classifier = st.cache_resource(show_spinner=False)(load_classifier)


def reset_view():
    for key in (
        "viewer_zoom", "viewer_pan_x", "viewer_pan_y",
        "viewer_center", "viewer_width", "viewer_brightness",
    ):
        st.session_state.pop(key, None)


def clear_roi():
    st.session_state.pop("viewer_roi", None)


def change_file():
    reset_view()
    clear_roi()
    st.session_state.pop("viewer_ai_scores", None)


def show_roi_intensity_comparison(original, processed, result_label, axis_label, *, limits=None):
    regions = (original, processed)
    edges = np.histogram_bin_edges(
        np.concatenate([region.ravel() for region in regions]), bins=32, range=limits
    )
    counts = [np.histogram(region, bins=edges)[0] for region in regions]
    y_max = max(count.max() for count in counts) * 1.05
    original_std = float(original.std())

    for index, (column, label, region, frequencies, color) in enumerate(zip(
        st.columns(2), ("원본", result_label),
        regions, counts, ("#4C78A8", "#2A9D8F"),
    )):
        with column:
            st.markdown(f"**{label}**")
            st.metric("평균 밝기", f"{region.mean():,.2f}")
            deviation = float(region.std())
            st.metric(
                "픽셀 강도 표준편차", f"{deviation:,.2f}",
                delta=f"{deviation - original_std:+.2f}" if index else None,
                delta_color="off",
            )
            histogram = go.Figure(go.Bar(
                x=(edges[:-1] + edges[1:]) / 2,
                y=frequencies,
                width=np.diff(edges),
                marker_color=color,
            ))
            histogram.update_layout(
                xaxis_title=axis_label,
                yaxis_title="픽셀 수",
                xaxis_range=[edges[0], edges[-1]],
                yaxis_range=[0, y_max],
                height=280,
                margin=dict(l=12, r=12, t=12, b=12),
            )
            st.plotly_chart(histogram, key=f"viewer_roi_intensity_{index}")


def show_canny_roi_analysis(original, edges):
    original_col, edges_col = st.columns(2)
    original_col.image(original, caption="선택 영역 원본")
    edges_col.image(edges, caption="선택 영역 Canny 경계")

    edge_count = int(np.count_nonzero(edges))
    total_count = edges.size
    total_col, count_col, ratio_col = st.columns(3)
    total_col.metric("전체 픽셀", f"{total_count:,}")
    count_col.metric("경계 픽셀", f"{edge_count:,}")
    ratio_col.metric("경계 비율", f"{edge_count / total_count:.2%}")

    histogram = go.Figure(go.Bar(
        x=["경계", "비경계"],
        y=[edge_count, total_count - edge_count],
        marker_color=["#2A9D8F", "#A9B8C8"],
    ))
    histogram.update_layout(yaxis_title="픽셀 수", height=250, margin=dict(l=12, r=12, t=12, b=12))
    st.plotly_chart(histogram, key="viewer_roi_edge_histogram")


def show_ai_analysis(dataset, pixels, original_preview):
    st.subheader("AI 분석")
    st.caption(f"TorchXRayVision {MODEL_WEIGHTS} · 정면 흉부 X-ray 다중 라벨 분류")
    preview_col, results_col = st.columns([1, 2])
    preview_col.image(original_preview, caption="원본 영상", width="stretch")

    with results_col:
        if st.button("AI 분석 실행"):
            st.session_state.pop("viewer_ai_scores", None)
            try:
                image = prepare_xray(dataset, pixels)
            except (TypeError, ValueError) as exc:
                st.error(str(exc))
            else:
                try:
                    with st.spinner("AI 모델이 영상을 분석하는 중입니다."):
                        st.session_state["viewer_ai_scores"] = predict_xray(get_classifier(), image)
                except Exception:
                    logger.exception("Chest X-ray inference failed")
                    st.error("AI 분석을 완료하지 못했습니다. 모델 설치와 가중치 다운로드 상태를 확인하세요.")

        scores = st.session_state.get("viewer_ai_scores")
        if scores is not None:
            st.caption("교육용 모델 예측 점수입니다. 실제 진단에는 사용하지 않습니다.")
            st.table({
                "영상 소견": [label for label, _ in scores],
                "모델 예측 점수": [f"{score:.3f}" for _, score in scores],
            })


st.title("의료영상 뷰어")
st.caption("ChestView PACS / Image Viewer")

with st.expander("의료영상 선택", expanded=False):
    source_type = st.radio(
        "영상 불러오기 방식",
        ["등록된 영상", "로컬 파일"],
        horizontal=True,
        key="viewer_source_type",
        on_change=change_file
    )

    id_token = user["id_token"]

    if source_type == "등록된 영상":

        try:
            cases = get_cases(id_token)
        except Exception:
            logger.exception("Failed to load cases")
            st.error("케이스 목록을 불러오지 못했습니다.")
            st.stop()

        if not cases:
            st.info("등록된 케이스가 없습니다.")
            st.stop()

        case_map = {
            case["case_id"]: case
            for case in cases
        }

        selected_case_id = st.selectbox(
            "케이스 선택",
            options=list(case_map.keys()),
            format_func=lambda cid: (
                f"{case_map[cid]['title']} | "
                f"{case_map[cid]['patient_id']}"
            ),
            key="viewer_case_id",
            on_change=change_file
        )

        try:
            images = get_images(selected_case_id, id_token)
        except Exception:
            logger.exception("Failed to load images")
            st.error("영상 목록을 불러오지 못했습니다.")
            st.stop()

        if not images:
            st.info("해당 케이스에 등록된 영상이 없습니다.")
            st.stop()

        image_map = {
            img["image_id"]: img
            for img in images
        }

        selected_image_id = st.selectbox(
            "DICOM 영상 선택",
            options=list(image_map.keys()),
            format_func=lambda iid: image_map[iid]["original_filename"],
            key=f"viewer_image_{selected_case_id}",
            on_change=change_file
        )

        try:
            source = get_image_path(
                selected_case_id,
                selected_image_id,
                id_token
            )
        except (ValueError, PermissionError, FileNotFoundError) as exc:
            st.error(str(exc))
            st.stop()
        except Exception:
            logger.exception("Failed to resolve image path")
            st.error("저장된 영상을 불러오지 못했습니다.")
            st.stop()

    else:

        uploaded_file = st.file_uploader(
            "로컬 DICOM 파일 선택",
            type=["dcm", "dicom"],
            on_change=change_file
        )

        if uploaded_file is None:
            st.stop()

        source = uploaded_file

try:
    dataset, pixels = read_dicom(source)
except DicomReadError as exc:
    st.error(str(exc))
    st.stop()

viewer_tab, analysis_tab = st.tabs(["영상 뷰어", "AI 분석"])
with viewer_tab:
    height, width = pixels.shape

    try:
        intensities = apply_modality_lut(pixels, dataset)
        minimum, maximum = float(intensities.min()), float(intensities.max())
        if not np.isfinite([minimum, maximum]).all():
            raise ValueError("Non-finite intensities")
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        st.error("DICOM의 픽셀 값 변환 정보를 읽을 수 없습니다.")
        st.stop()

    image_area, control_area = st.columns([2.2, 1])

    with control_area:
        st.subheader("영상 조작")
        zoom = st.slider("확대·축소", 0.5, 4.0, 1.0, 0.25, key="viewer_zoom", format="%.2fx")
        horizontal, vertical = st.columns(2)
        pan_x = horizontal.slider("가로 이동", -100, 100, 0, key="viewer_pan_x", disabled=zoom <= 1)
        pan_y = vertical.slider("세로 이동", -100, 100, 0, key="viewer_pan_y", disabled=zoom <= 1)
        st.button("뷰어 초기화", on_click=reset_view)

        with st.expander("Windowing 및 밝기", expanded=True):
            center_col, width_col = st.columns(2)
            center = center_col.number_input(
                "윈도우 중심", value=(minimum + maximum) / 2, key="viewer_center"
            )
            window_width = width_col.number_input(
                "윈도우 폭", min_value=0.01, value=max(0.01, maximum - minimum), key="viewer_width"
            )
            brightness = st.slider("밝기", -255, 255, 0, key="viewer_brightness")

        inverted = dataset.PhotometricInterpretation == "MONOCHROME1"
        display = render_grayscale(intensities, center, window_width, brightness, inverted)

        st.divider()
        st.subheader("영상처리")

        algorithm = st.selectbox(
            "영상처리 알고리즘",
            ["없음", "Gaussian Filter", "CLAHE", "Canny Edge Detection"],
            key="viewer_algorithm"
        )

        if algorithm == "Gaussian Filter":
            sigma = st.slider(
                "가우시안 표준편차 σ (px)",
                0.25, 5.0, 0.75, 0.25
            )
            kernel_size = gaussian_kernel_size(sigma)
            st.caption(f"커널 크기 · {kernel_size} × {kernel_size} px")

        elif algorithm == "CLAHE":
            clip_limit = st.slider(
                "Clip Limit",
                0.5, 10.0, 2.0, 0.5
            )
            tile_size = st.selectbox(
                "Tile Grid Size",
                [2, 4, 8, 16, 32],
                index=2,
                format_func=lambda x: f"{x} × {x}"
            )

        elif algorithm == "Canny Edge Detection":
            low_threshold, high_threshold = st.slider(
                "Canny Threshold",
                min_value=0,
                max_value=255,
                value=(50, 150),
                step=5
            )

            canny_sigma = st.slider(
                "Gaussian Sigma (px)",
                min_value=0.0,
                max_value=5.0,
                value=1.0,
                step=0.25
            )

            st.caption("Sigma가 0이면 Gaussian 전처리를 생략합니다.")

    with image_area:
        st.subheader("의료영상")
        viewport = get_viewport(width, height, zoom, pan_x, pan_y)
        roi = st.session_state.get("viewer_roi")
        st.caption("영상 위를 드래그해 사각형 ROI를 선택하세요.")
        if algorithm != "없음":
            original_col, filtered_col = st.columns(2)
            original_col.markdown("**원본**")

            with filtered_col:
                st.markdown(f"**{algorithm} 결과**")

                if algorithm == "Gaussian Filter":
                    filtered = gaussian_filter(intensities, sigma)

                    filtered_display = render_grayscale(
                        filtered,
                        center,
                        window_width,
                        brightness,
                        inverted
                    )

                elif algorithm == "CLAHE":
                    filtered_display = apply_clahe(
                        display,
                        clip_limit=clip_limit,
                        tile_grid_size=(tile_size, tile_size)
                    )

                elif algorithm == "Canny Edge Detection":
                    filtered_display = canny_edges(
                        intensities,
                        low_threshold=low_threshold,
                        high_threshold=high_threshold,
                        sigma=canny_sigma
                    )

                st.image(
                    viewport.render(filtered_display),
                    width="content"
                )

        else:
            original_col = st.container()

        with original_col:
            drag = roi_selector(viewport.render(display), project_roi(viewport, roi) if roi else None)
        if drag is not None:
            selected = select_roi(viewport, drag)
            if selected is not None and selected != roi:
                st.session_state["viewer_roi"] = selected
                st.rerun()

        st.caption(f"원본 크기 (가로 × 세로) · {width} × {height} px")

    st.divider()
    st.subheader("ROI 분석")
    if not roi:
        st.info("영상에서 분석할 영역을 선택하세요.")

    if roi:
        st.button("ROI 지우기", on_click=clear_roi)
        st.write(f"ROI 좌상단 (x, y, 0부터 시작) · ({roi.left}, {roi.top})")
        st.write(f"ROI 크기 (가로 × 세로) · {roi.width} × {roi.height} px")

        bounds = np.s_[roi.top:roi.bottom, roi.left:roi.right]

        if algorithm == "Gaussian Filter":
            st.subheader("Gaussian 평활화 전후")
            st.caption("같은 ROI의 픽셀 강도를 비교합니다. 표준편차에는 잡음과 영상 구조의 밝기 차이가 함께 반영됩니다.")
            show_roi_intensity_comparison(
                intensities[bounds], filtered[bounds], f"Gaussian 적용 후 (σ {sigma:g} px)", "픽셀 강도"
            )
        elif algorithm == "CLAHE":
            st.subheader("CLAHE 대비 향상 전후")
            st.caption("CLAHE에 입력한 0~255 표시 밝기와 처리 결과를 동일한 축에서 비교합니다.")
            show_roi_intensity_comparison(
                display[bounds], filtered_display[bounds], "CLAHE 적용 후", "표시 밝기 (0~255)", limits=(0, 255)
            )
        elif algorithm == "Canny Edge Detection":
            st.subheader("Canny 경계 검출")
            st.caption("흰색은 검출된 경계입니다. 경계 비율은 선택 영역에서 경계 픽셀이 차지하는 비율입니다.")
            show_canny_roi_analysis(display[bounds], filtered_display[bounds])
        else:
            stats = roi_statistics(pixels, roi)
            mean_col, variance_col = st.columns(2)
            mean_col.metric("평균", f"{stats.mean:,.2f}")
            variance_col.metric("분산 (모분산)", f"{stats.variance:,.2f}")
            histogram = go.Figure(go.Bar(
                x=(stats.edges[:-1] + stats.edges[1:]) / 2,
                y=stats.counts,
                width=np.diff(stats.edges),
            ))
            histogram.update_layout(xaxis_title="원본 픽셀 값", yaxis_title="픽셀 수", height=280)
            st.plotly_chart(histogram, key="viewer_roi_histogram")


with analysis_tab:
    original_preview = render_grayscale(
        intensities, (minimum + maximum) / 2, max(0.01, maximum - minimum), 0, inverted
    )
    show_ai_analysis(dataset, pixels, original_preview)
