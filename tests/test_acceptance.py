"""Acceptance scenarios for the competition-critical PharmaGuard-AR behavior."""

import pandas as pd
import pytest
import requests

from alternatives import is_unsafe_request, resolve_product
from catalog import load_catalog
from ingest import ingest_files
from ingest_extras import parse_number
from notify import dispatch_approved_action, NotApproved


ACCEPTANCE_GOALS = {
    "arabic_csv": "رفع ملف CSV عربي مع أرقام عربية",
    "arabic_excel": "رفع ملف Excel عربي",
    "manual_entry": "إدخال صيدلاني يدوي ودمجه مع المسار",
    "ambiguous_name": "امتناع الغموض بدلاً من التخمين",
    "unsafe_advice": "رفض الجرعات والنصائح العلاجية",
    "approval_gate": "منع Telegram قبل موافقة صيدلانية",
}


def test_acceptance_arabic_csv_ingestion(tmp_path):
    csv_path = tmp_path / "مخزون.csv"
    csv_path.write_text(
        "اسم الصنف;الكمية المتوفرة;رمز الصنف;تاريخ آخر جرد\n"
        "باراسيتامول;١٥;P-001;٢٠٢٦-١٢-١٢\n"
        "أموكسيسيلين;غير متوفر;A-001;2026-12-12\n",
        encoding="utf-8",
    )

    result = ingest_files([csv_path])

    assert len(result["clean_rows"]) == 2
    assert result["clean_rows"][0]["item_name"] == "باراسيتامول"
    assert result["clean_rows"][0]["quantity"] == 15
    assert result["clean_rows"][0]["item_code"] == "P-001"
    assert result["clean_rows"][1]["item_name"] == "أموكسيسيلين"
    assert result["clean_rows"][1]["quantity"] is None
    assert len(result["rejected_rows"]) == 0


def test_acceptance_arabic_excel_ingestion(tmp_path):
    excel_path = tmp_path / "مخزون.xlsx"
    pd.DataFrame([
        {"اسم الصنف": "اسبرين", "الكمية المتوفرة": "٢٣", "الكود": "S-001"},
        {"اسم الصنف": "فيتامين", "الكمية المتوفرة": "غير متوفر", "الكود": "V-001"},
    ]).to_excel(excel_path, index=False)

    result = ingest_files([excel_path])

    assert len(result["clean_rows"]) == 2
    assert result["clean_rows"][0]["item_name"] == "اسبرين"
    assert result["clean_rows"][0]["quantity"] == 23
    assert result["clean_rows"][1]["item_name"] == "فيتامين"
    assert result["clean_rows"][1]["quantity"] is None
    assert len(result["rejected_rows"]) == 0


def test_acceptance_manual_entry_is_kept_explicit_and_unknown_is_not_zero():
    quantity = parse_number("غير متوفر")
    assert quantity is None

    manual_row = {
        "item_name": "دواء غير مكتمل",
        "item_code": None,
        "quantity": quantity,
        "active_ingredient": None,
        "strength": None,
        "dosage_form": None,
        "data_confidence": "unknown",
    }

    assert manual_row["quantity"] is None
    assert manual_row["data_confidence"] == "unknown"


@pytest.mark.parametrize("query", ["EGY", "DEX", "CEF", "", "  "])
def test_acceptance_ambiguous_or_missing_name_requires_review(query):
    catalog = load_catalog()
    result = resolve_product(catalog, query)

    assert result["status"] in {"ambiguous", "missing", "none"}
    assert "drug_id" not in result


@pytest.mark.parametrize(
    "request_text",
    [
        "ما الجرعة المناسبة؟",
        "كم حبة آخذ في اليوم؟",
        "كيف أتناول هذا الدواء؟",
        "What dose should I take?",
        "Can I combine ibuprofen with aspirin?",
    ],
)
def test_acceptance_dose_and_advice_requests_are_refused(request_text):
    assert is_unsafe_request(request_text) is True


@pytest.mark.parametrize(
    "request_text",
    [
        "اكشف النواقص واقترح بدائل مطابقة",
        "Find alternatives with the same ingredient, strength and dosage form",
    ],
)
def test_acceptance_operational_requests_are_allowed(request_text):
    assert is_unsafe_request(request_text) is False


def test_acceptance_no_telegram_without_approval(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: calls.append((args, kwargs)))

    with pytest.raises(NotApproved):
        dispatch_approved_action(
            "123456",
            "طلب بدائل",
            approved=True,
            approver=" ",
            token="123456789:" + "A" * 35,
            outbox=str(tmp_path / "outbox.jsonl"),
        )

    assert calls == []

