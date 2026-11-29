from base64 import b64encode
from io import BytesIO

import streamlit as st
from PIL import Image


_selector = st.components.v2.component(
    "chestview_roi",
    html='<div class="viewer"><img alt="원본 DICOM" draggable="false"><div class="box" hidden></div></div>',
    css="""
    .viewer { position: relative; width: max-content; max-width: 100%;
              touch-action: none; cursor: crosshair; user-select: none; }
    img { display: block; max-width: 100%; height: auto; }
    .box { position: absolute; box-sizing: border-box; pointer-events: none;
           border: 2px solid #3ee8e1; background: #3ee8e129; }
    """,
    js="""
    export default function ({ parentElement, data, setTriggerValue }) {
        const viewer = parentElement.querySelector(".viewer");
        const image = viewer.querySelector("img");
        const box = viewer.querySelector(".box");
        image.src = data.image;
        image.width = data.width;
        image.height = data.height;
        let start;

        function draw(bounds) {
            box.hidden = !bounds;
            if (!bounds) return;
            const [x0, y0, x1, y1] = bounds;
            box.style.left = Math.min(x0, x1) * 100 + "%";
            box.style.top = Math.min(y0, y1) * 100 + "%";
            box.style.width = Math.abs(x1 - x0) * 100 + "%";
            box.style.height = Math.abs(y1 - y0) * 100 + "%";
        }

        function point(event) {
            const rect = image.getBoundingClientRect();
            const clamp = value => Math.max(0, Math.min(1, value));
            return [
                clamp((event.clientX - rect.left) / rect.width),
                clamp((event.clientY - rect.top) / rect.height),
            ];
        }

        draw(data.box);
        viewer.onpointerdown = event => {
            if (event.button !== 0 || !event.isPrimary || !image.naturalWidth) return;
            start = point(event);
            viewer.setPointerCapture(event.pointerId);
        };
        viewer.onpointermove = event => {
            if (start && event.isPrimary) draw([...start, ...point(event)]);
        };
        viewer.onpointerup = event => {
            if (!start || !event.isPrimary) return;
            const end = point(event);
            const changed = start[0] !== end[0] && start[1] !== end[1];
            const drag = [...start, ...end];
            start = undefined;
            if (changed) setTriggerValue("drag", drag);
            else draw(data.box);
        };
        viewer.onpointercancel = () => {
            start = undefined;
            draw(data.box);
        };
    }
    """,
)


def roi_selector(image: Image.Image, box: tuple[float, ...] | None) -> list[float] | None:
    with BytesIO() as buffer:
        image.save(buffer, format="PNG")
        encoded = b64encode(buffer.getvalue()).decode("ascii")

    result = _selector(
        key="viewer_roi_selector",
        data={
            "image": f"data:image/png;base64,{encoded}",
            "width": image.width,
            "height": image.height,
            "box": box,
        },
        on_drag_change=lambda: None,
    )
    return result.get("drag")
