from pathlib import Path
from collections import Counter
import json
import os
import subprocess
import sys

import pytest
from streamlit.testing.v1 import AppTest

import db


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def _element(elements, label):
    return next(
        element
        for element in elements
        if element.label.removesuffix(" ✓") == label
    )


def _submit_manual_entry(
    at,
    *,
    item_name,
    active_ingredient="",
    strength="",
    dosage_form="غير معروف",
    quantity_unknown=True,
    quantity=0.0,
    confidence="confirmed",
):
    if quantity_unknown is False:
        _element(at.checkbox, "الكمية غير معروفة").set_value(False).run()

    _element(at.text_input, "اسم الدواء أو العبوة *").set_value(item_name)
    _element(at.text_input, "المادة الفعالة (إن عُرفت)").set_value(active_ingredient)
    _element(at.text_input, "التركيز (مثال: 500 MG)").set_value(strength)
    _element(at.selectbox, "الشكل الدوائي").select(dosage_form)
    _element(at.radio, "مستوى وضوح البيانات").set_value(confidence)

    if quantity_unknown is False:
        _element(at.number_input, "الكمية المتوفرة").set_value(quantity)

    _element(at.button, "إضافة الإدخال").click().run()


def _approve_manual_entry(at):
    _element(at.text_input, "اسم الصيدلاني المراجع (إلزامي للموافقة)").set_value("د. رامي")
    _element(at.button, "اعتماد الإدخال").click().run()


def _run_agent(at):
    _element(at.button, "2. تشغيل الوكيل").click().run()
    _element(at.button, "تشغيل الوكيل حتى نقطة الموافقة").click().run()


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setenv("PHARMA_DB", str(tmp_path / "ui.db"))
    at = AppTest.from_file(str(APP_PATH), default_timeout=30).run()
    assert not at.exception
    assert not at.error
    return at


def test_friend_app_loads_without_ui_errors(app):
    assert app.session_state["current_step"] == 0
    assert len(app.button) >= 3


def test_manual_entry_with_unknown_quantities_is_saved(app):
    _element(app.text_input, "اسم الدواء أو العبوة *").set_value("دواء تجريبي")
    _element(app.button, "إضافة الإدخال").click().run()

    entries = app.session_state["manual_entries"]
    assert len(entries) == 1
    assert entries[0]["item_name"] == "دواء تجريبي"
    assert entries[0]["quantity"] is None
    assert entries[0]["sales_quantity"] is None
    assert entries[0]["review_status"] == "pending"


def test_empty_manual_entry_shows_required_name_error(app):
    _element(app.button, "إضافة الإدخال").click().run()

    assert any("اسم الدواء إلزامي" in error.value for error in app.error)
    assert app.session_state["manual_entries"] == []


def test_navigation_moves_to_agent_step(app):
    _element(app.button, "2. تشغيل الوكيل").click().run()

    assert app.session_state["current_step"] == 1
    assert any(
        "تشغيل الوكيل حتى نقطة الموافقة" in button.label
        for button in app.button
    )


def test_approval_requires_pharmacist_name(app):
    app.session_state["current_step"] = 2
    app.session_state["paused"] = True
    app.session_state["last_values"] = {
        "shortages": [{
            "original_name": "دواء ناقص",
            "below_threshold": True,
        }],
        "chat_id": "",
    }
    app.run()

    _element(app.button, "تأكيد القرار ومتابعة").click().run()

    assert any(
        "الموافقة تتطلب اسم الصيدلاني" in error.value
        for error in app.error
    )


def test_rejection_requires_reason(app):
    app.session_state["current_step"] = 2
    app.session_state["paused"] = True
    app.session_state["last_values"] = {
        "shortages": [{
            "original_name": "دواء ناقص",
            "below_threshold": True,
        }],
        "chat_id": "",
    }
    app.run()

    _element(app.radio, "القرار النهائي").set_value("rejected").run()
    _element(app.button, "تأكيد القرار ومتابعة").click().run()

    assert any(
        "سبب الرفض إلزامي" in error.value
        for error in app.error
    )


def test_real_sample_data_run_through_ui(tmp_path):
    code = """
import json
from collections import Counter
from streamlit.testing.v1 import AppTest

at = AppTest.from_file("app.py", default_timeout=90).run()
next(c for c in at.checkbox if "العيّنة" in c.label).check().run()
next(b for b in at.button if b.label.startswith("2. تشغيل الوكيل")).click().run()
next(b for b in at.button if b.label == "تشغيل الوكيل حتى نقطة الموافقة").click().run()
alternatives = at.session_state["last_values"]["alternatives"]
print(json.dumps({
    "exceptions": len(at.exception),
    "errors": len(at.error),
    "paused": at.session_state["paused"],
    "alternatives": len(alternatives),
    "statuses": dict(Counter(x["status"] for x in alternatives)),
    "candidate_count": sum(len(x["candidates"]) for x in alternatives),
}))
"""
    env = {
        **os.environ,
        "PHARMA_DB": str(tmp_path / "real-ui.db"),
        "PYTHONIOENCODING": "utf-8",
    }
    completed = subprocess.run(
        [sys.executable, "-c", code],
        cwd=APP_PATH.parent,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )

    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout.strip().splitlines()[-1])
    assert result["exceptions"] == 0
    assert result["errors"] == 0
    assert result["paused"] is True
    assert result["alternatives"] == 163
    assert result["statuses"] == {
        "candidates_found": 29,
        "review_required": 111,
        "rejected_no_registry_evidence": 23,
    }
    assert result["candidate_count"] == 134


def test_image_case_1_zero_quantity_is_shortage(monkeypatch, tmp_path):
    monkeypatch.setenv("PHARMA_DB", str(tmp_path / "case1.db"))
    at = AppTest.from_file(str(APP_PATH), default_timeout=90).run()

    _submit_manual_entry(
        at,
        item_name="ANOXICAM 20 MG 20 TAB.",
        quantity_unknown=False,
        quantity=0,
    )
    _approve_manual_entry(at)
    _run_agent(at)

    shortage = at.session_state["last_values"]["shortages"][0]
    assert shortage["match_status"] == "matched"
    assert shortage["generic_name"] == "TENOXICAM"
    assert shortage["strength"] == "20 MG"
    assert shortage["coverage_days"] == 0.0
    assert shortage["below_threshold"] is True


def test_image_case_2_confirmed_database_identity_is_matched(monkeypatch, tmp_path):
    monkeypatch.setenv("PHARMA_DB", str(tmp_path / "case2.db"))
    at = AppTest.from_file(str(APP_PATH), default_timeout=90).run()

    _submit_manual_entry(
        at,
        item_name="BRUFEN",
        active_ingredient="IBUPROFEN",
        strength="400 MG",
        dosage_form="أقراص / TABLET",
        quantity_unknown=False,
        quantity=0,
    )
    _approve_manual_entry(at)
    _run_agent(at)

    shortage = at.session_state["last_values"]["shortages"][0]
    assert shortage["match_status"] == "matched"
    assert shortage["generic_name"] == "IBUPROFEN"
    assert shortage["strength"] == "400 MG"
    assert shortage["dosage_form"] == "TABLET"


def test_image_case_3_confirmed_but_unverified_identity_requires_review(
    monkeypatch,
    tmp_path,
):
    monkeypatch.setenv("PHARMA_DB", str(tmp_path / "case3.db"))
    at = AppTest.from_file(str(APP_PATH), default_timeout=90).run()

    _submit_manual_entry(
        at,
        item_name="Zzzfake",
        active_ingredient="AMLODIPINE",
        strength="5 MG",
        dosage_form="أقراص / TABLET",
        quantity_unknown=False,
        quantity=0,
    )
    _approve_manual_entry(at)
    _run_agent(at)

    shortage = at.session_state["last_values"]["shortages"][0]
    assert shortage["match_status"] == "review_required"
    assert shortage["generic_name"] == "AMLODIPINE"
    assert shortage["needs_pharmacist"] is True


def test_image_case_4_duplicate_is_updated_as_one_database_row(monkeypatch, tmp_path):
    db_path = str(tmp_path / "case4.db")
    monkeypatch.setenv("PHARMA_DB", db_path)
    at = AppTest.from_file(str(APP_PATH), default_timeout=60).run()

    for _ in range(2):
        _submit_manual_entry(
            at,
            item_name="BRUFEN",
            active_ingredient="IBUPROFEN",
            strength="400 MG",
            dosage_form="أقراص / TABLET",
        )

    assert at.session_state["pending_manual_duplicate"] is not None
    _element(at.button, "تحديث السجل السابق بالكمية الجديدة").click().run()

    assert at.session_state["pending_manual_duplicate"] is None
    assert len(db.get_manual_entries(path=db_path)) == 1


def test_image_case_5_unknown_quantity_goes_to_review_without_alternatives(
    monkeypatch,
    tmp_path,
):
    monkeypatch.setenv("PHARMA_DB", str(tmp_path / "case5.db"))
    at = AppTest.from_file(str(APP_PATH), default_timeout=90).run()

    _submit_manual_entry(
        at,
        item_name="BRUFEN",
        active_ingredient="IBUPROFEN",
        strength="400 MG",
        dosage_form="أقراص / TABLET",
    )
    _approve_manual_entry(at)
    _run_agent(at)

    # الكمية غير المعروفة تظهر للمراجعة فقط: ليست نقصاً ولا تأخذ بدائل.
    shortage = at.session_state["last_values"]["shortages"][0]
    assert shortage["below_threshold"] is False
    assert all(
        x["candidates"] == []
        for x in at.session_state["last_values"]["alternatives"]
    )


def test_image_case_6_approved_entry_returns_after_reopen(monkeypatch, tmp_path):
    db_path = str(tmp_path / "case6.db")
    monkeypatch.setenv("PHARMA_DB", db_path)
    at = AppTest.from_file(str(APP_PATH), default_timeout=60).run()

    _submit_manual_entry(at, item_name="BRUFEN")
    _approve_manual_entry(at)

    reopened = AppTest.from_file(str(APP_PATH), default_timeout=60).run()
    assert reopened.session_state["manual_entries"][0]["item_name"] == "BRUFEN"
    assert reopened.session_state["manual_entries"][0]["review_status"] == "approved"


@pytest.mark.parametrize("quantity", [-5, None])
def test_image_case_7_invalid_quantity_does_not_execute_action(
    monkeypatch,
    tmp_path,
    quantity,
):
    monkeypatch.setenv("PHARMA_DB", str(tmp_path / f"case7-{quantity}.db"))
    at = AppTest.from_file(str(APP_PATH), default_timeout=90).run()

    _submit_manual_entry(
        at,
        item_name="BRUFEN",
        quantity_unknown=False,
        quantity=quantity,
    )
    _approve_manual_entry(at)
    _run_agent(at)

    assert at.session_state["manual_entries"][0]["quantity"] == 0.0
    assert at.session_state["paused"] is True
    result = at.session_state["last_values"]["result"]
    assert "excel_path" not in result
    assert "telegram" not in result
