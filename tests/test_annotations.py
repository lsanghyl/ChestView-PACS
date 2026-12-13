from io import StringIO
from pathlib import Path

import cv2
import numpy as np
import pytest

from services.annotations import (
    BOX_COLOR,
    SELECTED_BOX_COLOR,
    AnnotationDataError,
    LesionCase,
    boxes_fit_image,
    dicom_path,
    draw_lesion_boxes,
    load_lesion_cases,
    read_image_classes,
    read_lesion_boxes,
    report_images,
)
from services.roi import ROI

LABELS = """patientId,x,y,width,height,Target
normal-1,,,,,0
other-1,,,,,0
one-box,264.0,152.0,213.0,379.0,1
two-box,562.0,152.0,256.0,453.0,1
two-box,152.0,152.0,213.0,379.0,1
"""

CLASSES = """patientId,class
normal-1,Normal
other-1,No Lung Opacity / Not Normal
one-box,Lung Opacity
two-box,Lung Opacity
two-box,Lung Opacity
"""


def csv(text):
    return StringIO(text)


def test_groups_boxes_by_patient_and_converts_to_roi():
    boxes = read_lesion_boxes(csv(LABELS))
    assert boxes["normal-1"] == ()
    assert boxes["one-box"] == (ROI(264, 152, 477, 531),)
    assert boxes["two-box"] == (ROI(562, 152, 818, 605), ROI(152, 152, 365, 531))


def test_roi_size_matches_csv_width_and_height():
    (box,) = read_lesion_boxes(csv(LABELS))["one-box"]
    assert (box.width, box.height) == (213, 379)


def test_class_csv_duplicates_are_removed():
    classes = read_image_classes(csv(CLASSES))
    assert len(classes) == 4
    assert classes["two-box"] == "Lung Opacity"


def test_load_lesion_cases_joins_boxes_and_classes():
    cases = load_lesion_cases(csv(LABELS), csv(CLASSES))
    assert cases["two-box"] == LesionCase(
        "two-box", "Lung Opacity", (ROI(562, 152, 818, 605), ROI(152, 152, 365, 531))
    )
    assert cases["two-box"].has_lesion
    assert not cases["normal-1"].has_lesion
    assert cases["other-1"].image_class == "No Lung Opacity / Not Normal"


def test_keeps_csv_order_of_patients():
    assert list(load_lesion_cases(csv(LABELS), csv(CLASSES))) == [
        "normal-1", "other-1", "one-box", "two-box"
    ]


@pytest.mark.parametrize(
    "labels",
    [
        "patientId,x,y,width,Target\na,,,,0\n",                       # missing height column
        "patientId,x,y,width,height,Target\na,,,,,2\n",                # Target outside 0/1
        "patientId,x,y,width,height,Target\na,1,2,3,4,0\n",            # Target 0 with a box
        "patientId,x,y,width,height,Target\na,1,2,,4,1\n",             # Target 1 missing width
        "patientId,x,y,width,height,Target\na,1,2,0,4,1\n",            # zero width
        "patientId,x,y,width,height,Target\na,-1,2,3,4,1\n",           # negative x
        "patientId,x,y,width,height,Target\na,1.5,2,3,4,1\n",          # fractional pixel
        "patientId,x,y,width,height,Target\na,,,,,0\na,1,2,3,4,1\n",   # mixed Target
        "patientId,x,y,width,height,Target\n,1,2,3,4,1\n",             # empty patientId
    ],
)
def test_rejects_invalid_label_csv(labels):
    with pytest.raises(AnnotationDataError):
        read_lesion_boxes(csv(labels))


@pytest.mark.parametrize(
    "classes",
    [
        "patientId,label\na,Normal\n",                       # wrong column name
        "patientId,class\na,Pneumonia\n",                    # unknown class
        "patientId,class\na,Normal\na,Lung Opacity\n",       # conflicting classes
    ],
)
def test_rejects_invalid_class_csv(classes):
    with pytest.raises(AnnotationDataError):
        read_image_classes(csv(classes))


def test_rejects_different_patient_lists():
    with pytest.raises(AnnotationDataError):
        load_lesion_cases(csv(LABELS), csv(CLASSES + "extra,Normal\n"))


def test_rejects_box_and_class_mismatch():
    classes = CLASSES.replace("one-box,Lung Opacity", "one-box,Normal")
    with pytest.raises(AnnotationDataError):
        load_lesion_cases(csv(LABELS), csv(classes))


def test_rejects_unreadable_file(tmp_path):
    with pytest.raises(AnnotationDataError):
        read_lesion_boxes(tmp_path / "missing.csv")


def test_dicom_path_uses_patient_id_as_file_name():
    assert dicom_path("data/originals", "one-box") == Path("data/originals/one-box.dcm")


@pytest.mark.parametrize("patient_id", ["", "../secret", "a/b"])
def test_dicom_path_rejects_paths(patient_id):
    with pytest.raises(ValueError):
        dicom_path("data/originals", patient_id)


def test_boxes_fit_image():
    case = load_lesion_cases(csv(LABELS), csv(CLASSES))["two-box"]
    assert boxes_fit_image(case, 1024, 1024)
    assert not boxes_fit_image(case, 800, 1024)


def test_draw_lesion_boxes_returns_rgb_copy():
    image = np.zeros((200, 300), dtype=np.uint8)
    drawn = draw_lesion_boxes(image, [ROI(50, 40, 150, 160)])
    assert drawn.shape == (200, 300, 3)
    assert drawn.dtype == np.uint8
    assert not image.any()


def test_draw_lesion_boxes_colors_border_not_interior():
    image = np.full((200, 300), 100, dtype=np.uint8)
    drawn = draw_lesion_boxes(image, [ROI(50, 40, 150, 160)])
    assert tuple(drawn[120, 50]) == BOX_COLOR          # left border
    assert tuple(drawn[120, 149]) == BOX_COLOR         # right border (exclusive edge - 1)
    assert tuple(drawn[120, 100]) == (100, 100, 100)   # interior below the number label
    assert tuple(drawn[10, 10]) == (100, 100, 100)     # outside


def test_draw_lesion_boxes_highlights_selected_box():
    image = np.zeros((200, 300), dtype=np.uint8)
    drawn = draw_lesion_boxes(image, [ROI(10, 100, 60, 190), ROI(200, 100, 290, 190)], selected=1)
    assert tuple(drawn[150, 10]) == BOX_COLOR
    assert tuple(drawn[150, 200]) == SELECTED_BOX_COLOR


def test_draw_lesion_boxes_accepts_rgb_and_no_boxes():
    image = np.zeros((20, 30, 3), dtype=np.uint8)
    drawn = draw_lesion_boxes(image, [])
    np.testing.assert_array_equal(drawn, image)
    assert drawn is not image


@pytest.mark.parametrize(
    "image",
    [np.zeros((10, 10), dtype=np.float64), np.zeros((10, 10, 4), dtype=np.uint8), np.zeros((0, 0), dtype=np.uint8)],
)
def test_draw_lesion_boxes_rejects_invalid_images(image):
    with pytest.raises(ValueError):
        draw_lesion_boxes(image, [])


def colored_pixels(drawn, row, color):
    return int(np.all(drawn[row] == color, axis=-1).sum())


def test_draw_lesion_boxes_uses_given_colors_and_thickens_selected():
    image = np.zeros((200, 300), dtype=np.uint8)
    boxes = [ROI(10, 100, 60, 190), ROI(200, 100, 290, 190)]
    green, blue = (0, 200, 83), (40, 90, 255)
    plain = draw_lesion_boxes(image, boxes, colors=[green, blue])
    picked = draw_lesion_boxes(image, boxes, selected=0, colors=[green, blue])

    assert tuple(plain[150, 10]) == green
    assert tuple(plain[150, 200]) == blue
    assert colored_pixels(picked, 150, green) > colored_pixels(plain, 150, green)
    assert colored_pixels(picked, 150, blue) == colored_pixels(plain, 150, blue)


def test_draw_lesion_boxes_needs_one_color_per_box():
    with pytest.raises(ValueError):
        draw_lesion_boxes(np.zeros((50, 50), dtype=np.uint8), [ROI(1, 1, 10, 10)], colors=[])


def test_report_images_returns_overview_and_one_crop_per_box():
    image = np.zeros((1200, 1000), dtype=np.uint8)
    overview, crops = report_images(image, [ROI(10, 20, 110, 70), ROI(500, 500, 900, 1100)], [(0, 200, 83), (255, 64, 64)])

    decoded = cv2.imdecode(np.frombuffer(overview, np.uint8), cv2.IMREAD_COLOR)
    assert decoded.shape[:2] == (900, 750)  # longer side scaled to 900
    sizes = [cv2.imdecode(np.frombuffer(crop, np.uint8), cv2.IMREAD_COLOR).shape[:2] for crop in crops]
    assert sizes == [(120, 240), (240, 160)]  # longer side scaled to 240, ratio kept
