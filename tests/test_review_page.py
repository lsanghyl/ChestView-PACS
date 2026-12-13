"""Click the buttons of pages/3_review.py with Streamlit AppTest and a fake Firestore.

No team DB, login, real DICOM or Kaggle CSV is needed: the page is copied next to
tiny CSV files in a temp folder and the services it calls are swapped for fakes.
"""

import shutil
from pathlib import Path

import numpy as np
import pytest
import streamlit as st
from pydicom.dataset import Dataset
from streamlit.testing.v1 import AppTest

from services import auth, cases, database, dicom_utils, history, roi_widget, session, storage
from tests.fake_firestore import FakeFirestore

PAGE = Path(__file__).resolve().parent.parent / "pages" / "3_review.py"
PATIENT = "p-lung"
OTHER_PATIENT = "p-normal"
SIZE = 256
USERS = {
    "admin-1": {"email": "admin@example.com", "role": "admin"},
    "rev-1": {"email": "rev@example.com", "role": "user"},
    "rev-2": {"email": "other@example.com", "role": "user"},
}
TOKENS = {f"tok-{uid}": uid for uid in USERS}


class ReviewPage:
    """The review page plus the fake DB behind it."""

    def __init__(self, tmp_path, monkeypatch):
        rsna = tmp_path / "data" / "rsna"
        rsna.mkdir(parents=True)
        (rsna / "review_labels.csv").write_text(
            "patientId,x,y,width,height,Target\n"
            f"{PATIENT},20,30,40,50,1\n{PATIENT},150,40,60,80,1\n{OTHER_PATIENT},,,,,0\n",
            encoding="utf-8",
        )
        (rsna / "review_classes.csv").write_text(
            f"patientId,class\n{PATIENT},Lung Opacity\n{OTHER_PATIENT},Normal\n", encoding="utf-8",
        )
        (tmp_path / "pages").mkdir()
        page = tmp_path / "pages" / "3_review.py"
        shutil.copy(PAGE, page)

        self.db = FakeFirestore()
        for uid, profile in USERS.items():
            self.db.collection("users").document(uid).set(profile)
        self.db.collection("cases").document("c1").set({
            "case_id": "c1", "patient_id": PATIENT, "title": "RSNA", "status": "pending", "assigned_to": None,
        })
        self.uid = "admin-1"
        self.drag = None

        dataset = Dataset()
        dataset.PhotometricInterpretation = "MONOCHROME2"
        dataset.ViewPosition = "PA"
        pixels = (np.arange(SIZE * SIZE) % 251).astype(np.uint16).reshape(SIZE, SIZE)

        monkeypatch.setattr(database, "get_db", lambda: self.db)
        monkeypatch.setattr(auth, "verify_token", lambda token: {"uid": TOKENS[token]})
        monkeypatch.setattr(session, "require_login", self.login_user)
        monkeypatch.setattr(cases, "get_cases", lambda token: [self.case()])
        monkeypatch.setattr(
            storage, "get_images", lambda case_id, token: [{"image_id": "i1", "original_filename": f"{PATIENT}.dcm"}],
        )
        monkeypatch.setattr(storage, "get_image_path", lambda case_id, image_id, token: page)
        monkeypatch.setattr(dicom_utils, "read_dicom", lambda source: (dataset, pixels))
        monkeypatch.setattr(roi_widget, "roi_selector", lambda image, box: self.drag)

        st.cache_data.clear()
        self.app = AppTest.from_file(str(page), default_timeout=60)

    def login_user(self):
        profile = USERS[self.uid]
        return {"uid": self.uid, "email": profile["email"], "id_token": f"tok-{self.uid}", "role": profile["role"]}

    def run(self):
        self.app.run()
        assert not self.app.exception, [item.value for item in self.app.exception]
        return self

    # --- reading the page ---

    def errors(self):
        return [item.value for item in self.app.error]

    def flash(self):
        return [item.value for item in self.app.success]

    def captions(self):
        return [item.value for item in self.app.caption]

    def metric(self, label):
        return next(item.value for item in self.app.metric if item.label == label)

    def image_options(self):
        return next(item for item in self.app.selectbox if item.label.startswith("검토할 영상")).options

    def labels(self):
        return [item.label for item in self.app.button]

    def button(self, label):
        return next(item for item in self.app.button if item.label == label)

    def widget(self, kind, label):
        return next(item for item in getattr(self.app, kind) if item.label == label)

    # --- reading the fake DB ---

    def case(self):
        return self.db.data("cases", "c1")

    def boxes(self):
        return sorted(
            (dict(box) for box in self.db.children("cases", "c1", "annotations").values()),
            key=lambda box: box["order"],
        )

    def opinions(self):
        return self.db.children("cases", "c1", "opinions")

    # --- actions ---

    def as_user(self, uid):
        self.uid = uid
        return self.run()

    def click(self, label):
        self.button(label).click()
        return self.run()

    def pick_box(self, index):
        self.widget("radio", "자세히 볼 박스").set_value(index)
        return self.run()

    def write_opinion(self, number, opinion, comment=""):
        self.widget("radio", f"박스 {number} 의견").set_value(opinion)
        self.widget("text_area", "코멘트").set_value(comment)
        return self.click("의견 저장")

    def draw(self, drag):
        if not self.widget("toggle", "박스 그리기").value:
            self.widget("toggle", "박스 그리기").set_value(True)
        self.drag = drag
        self.run()
        self.drag = None
        return self


@pytest.fixture
def page(tmp_path, monkeypatch):
    return ReviewPage(tmp_path, monkeypatch)


def start_as_reviewer(page):
    page.run()
    page.widget("selectbox", "검토자 배정").set_value("rev-1")
    page.click("배정 저장")
    page.as_user("rev-1")
    page.click("검토 시작")


def test_unassigned_case_is_read_only_for_reviewer(page):
    page.as_user("rev-1")

    assert "관리자가 검토자를 배정하면 검토를 시작할 수 있습니다." in [item.value for item in page.app.info]
    assert not any(label in page.labels() for label in ("검토 시작", "의견 저장", "메모 저장"))
    assert not [item for item in page.app.selectbox if item.label == "검토자 배정"]
    assert not [item for item in page.app.toggle if item.label == "박스 그리기"]


def test_admin_assigns_and_reviewer_starts(page):
    page.run()
    assert "검토 시작" not in page.labels()

    page.widget("selectbox", "검토자 배정").set_value("rev-1")
    page.click("배정 저장")
    assert page.case()["assigned_to"] == "rev-1"
    assert "검토자 배정을 저장했습니다." in page.flash()

    page.as_user("rev-2")
    assert "검토 시작" not in page.labels()

    page.as_user("rev-1")
    page.click("검토 시작")
    assert page.case()["status"] == "in_review"
    assert [(box["left"], box["top"], box["source"]) for box in page.boxes()] == [(20, 30, "rsna"), (150, 40, "rsna")]
    assert {"검토 중단", "검토 완료"} <= set(page.labels())


def test_opinions_are_checked_and_saved(page):
    start_as_reviewer(page)

    page.pick_box(0)
    page.write_opinion(1, "disagree")
    assert any("코멘트" in error for error in page.errors())
    assert not page.opinions()

    page.write_opinion(1, "agree")
    assert "박스 1 의견을 저장했습니다." in page.flash()
    assert len(page.opinions()) == 1

    page.click("검토 완료")
    assert page.case()["status"] == "in_review"
    assert any("2번" in error for error in page.errors())


def test_reviewer_adds_moves_and_deletes_a_box(page):
    start_as_reviewer(page)

    page.draw([0.5, 0.5, 0.75, 0.75])
    page.click("새 박스로 추가")
    assert "새 박스를 추가했습니다." in page.flash()
    added = page.boxes()[2]
    assert (added["left"], added["top"], added["source"]) == (128, 128, "reviewer")

    page.pick_box(2)
    page.draw([0.25, 0.75, 0.5, 0.9])
    page.click("박스 3을(를) 이 영역으로")
    moved = page.boxes()[2]
    assert (moved["left"], moved["top"]) == (64, 192)

    page.pick_box(2)
    assert page.button("박스 3 삭제").disabled
    page.widget("checkbox", "박스 3 삭제 (의견도 함께 지워집니다)").check()
    page.run()
    page.click("박스 3 삭제")
    assert len(page.boxes()) == 2
    assert "박스 3을(를) 삭제했습니다." in page.flash()


def test_memo_complete_reopen_and_history(page):
    start_as_reviewer(page)
    page.pick_box(0)
    page.write_opinion(1, "agree")
    page.pick_box(1)
    page.write_opinion(2, "unsure", "경계가 흐림")

    page.widget("text_area", "케이스 메모").set_value("우하엽 음영, 추적 권장")
    page.click("메모 저장")
    assert page.case()["memo"] == "우하엽 음영, 추적 권장"

    page.click("검토 완료")
    assert page.case()["status"] == "completed"
    assert len(page.db.children("cases", "c1", "reports")) == 1
    assert [item.label for item in page.app.get("download_button")] == [
        "보고서 내려받기 (.md, 글자만)", "보고서 내려받기 (.html, 그림 포함)",
    ]
    assert "다시 열기" not in page.labels()

    page.as_user("admin-1")
    page.click("다시 열기")
    assert page.case()["status"] == "in_review"
    assert page.case()["completed_at"] is None

    actions = [event["action"] for event in history.load_history("c1", "tok-admin-1")]
    assert actions == ["status", "status", "report", "memo", "opinion", "opinion", "status", "assign"]


def test_image_list_shows_status_and_filters_my_cases(page):
    page.as_user("rev-1")
    page.widget("selectbox", "검토 상태").set_value("mine")
    page.run()
    assert "'내 담당'에 해당하는 영상이 없습니다." in [item.value for item in page.app.info]

    page.as_user("admin-1")
    page.widget("selectbox", "검토 상태").set_value("all")
    page.run()
    page.widget("selectbox", "검토자 배정").set_value("rev-1")
    page.click("배정 저장")

    page.as_user("rev-1")
    page.widget("selectbox", "검토 상태").set_value("mine")
    page.run()
    assert page.image_options() == [f"{PATIENT} · 박스 2개 · 검토 대기 · 내 담당"]


def test_open_image_stays_listed_after_its_status_changes(page):
    page.run()
    page.widget("selectbox", "검토자 배정").set_value("rev-1")
    page.click("배정 저장")
    page.as_user("rev-1")
    page.widget("selectbox", "검토 상태").set_value("pending")
    page.run()

    page.click("검토 시작")

    assert page.case()["status"] == "in_review"
    assert page.image_options() == [f"{PATIENT} · 박스 2개 · 검토 중 · 내 담당"]
    assert "검토 완료" in page.labels()


def test_legend_and_overall_stats(page):
    page.run()
    assert any(caption.startswith("🟩 음영 있음") for caption in page.captions())
    assert "아직 검토를 시작한 케이스가 없습니다." in page.captions()

    start_as_reviewer(page)
    page.pick_box(0)
    page.write_opinion(1, "agree")
    page.pick_box(1)
    page.write_opinion(2, "unsure", "경계가 흐림")
    page.draw([0.5, 0.5, 0.75, 0.75])
    page.click("새 박스로 추가")

    assert page.metric("검토 시작한 케이스") == "1개"
    assert page.metric("데이터셋 박스 일치율") == "50%"
    assert page.metric("검토자 추가 / 삭제") == "1 / 0"


def test_previous_and_next_buttons_walk_the_list(page, monkeypatch):
    others = [{"case_id": f"c-{pid}", "patient_id": pid, "status": "pending"} for pid in (OTHER_PATIENT,)]
    monkeypatch.setattr(cases, "get_cases", lambda token: [page.case(), *others])
    monkeypatch.setattr(
        storage, "get_images",
        lambda case_id, token: [
            {"image_id": "i1", "original_filename": f"{page.db.data('cases', case_id)['patient_id']}.dcm"},
        ],
    )
    for item in others:
        page.db.collection("cases").document(item["case_id"]).set(item)
    page.run()

    image = next(item for item in page.app.selectbox if item.label.startswith("검토할 영상"))
    assert image.label == "검토할 영상 (1 / 2장)"
    assert image.value == PATIENT  # more boxes first
    assert page.button("◀ 이전").disabled

    page.click("다음 ▶")
    image = next(item for item in page.app.selectbox if item.label.startswith("검토할 영상"))
    assert image.value == OTHER_PATIENT
    assert image.label == "검토할 영상 (2 / 2장)"
    assert page.button("다음 ▶").disabled

    page.click("◀ 이전")
    assert next(item for item in page.app.selectbox if item.label.startswith("검토할 영상")).value == PATIENT
