from io import StringIO
from pathlib import Path

import pytest

from services.annotations import (
    AnnotationDataError,
    LesionCase,
    boxes_fit_image,
    dicom_path,
    load_lesion_cases,
    read_image_classes,
    read_lesion_boxes,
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
