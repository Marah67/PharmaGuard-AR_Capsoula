"""Small helpers for the simple pharmacist manual-entry form."""

from __future__ import annotations

import re


FORM_OPTIONS = {
    "غير معروف": None,
    "أقراص / TABLET": "TABLET",
    "كبسولات / CAPSULE": "CAPSULE",
    "شراب / LIQUID": "LIQUID",
    "حقن / INJECTION": "INJECTION",
    "كريم / CREAM": "CREAM",
    "مرهم / OINTMENT": "OINTMENT",
    "قطرات / DROPS": "DROPS",
    "بخاخ / SPRAY": "SPRAY",
    "لبوس / SUPPOSITORY": "SUPPOSITORY",
}


CONFIDENCE_LABELS = {
    "confirmed": "مؤكد من العبوة أو الجرد",
    "estimated": "تقديري",
    "unknown": "غير معروف",
}


def build_manual_entry(
    *,
    item_name: str,
    item_code: str = "",
    active_ingredient: str = "",
    strength: str = "",
    dosage_form: str | None = None,
    quantity: float | None = None,
    sales_quantity: float | None = None,
    branch: str = "",
    inventory_date: str = "",
    confidence: str = "unknown",
) -> dict:
    item_name = str(item_name or "").strip()
    if not item_name:
        raise ValueError("اسم الدواء إلزامي")
    if len(item_name) < 2 or item_name.isdigit():
        raise ValueError("اسم الدواء غير صالح")
    if re.fullmatch(r"[A-Za-z0-9\u0600-\u06FF\s\-./+()]{1,120}", item_name) is None:
        raise ValueError("اسم الدواء يحتوي رموزاً غير متوقعة")
    if confidence not in CONFIDENCE_LABELS:
        raise ValueError("مستوى وضوح غير صالح")

    return {
        "item_name": item_name,
        "item_code": str(item_code or "").strip() or None,
        "active_ingredient": str(active_ingredient or "").strip() or None,
        "strength": str(strength or "").strip() or None,
        "dosage_form": dosage_form,
        "quantity": quantity,
        "sales_quantity": sales_quantity,
        "branch": str(branch or "").strip() or None,
        "inventory_date": inventory_date or None,
        "data_confidence": confidence,
    }


def missing_manual_fields(entry: dict) -> list[str]:
    labels = {
        "item_code": "رمز الصنف",
        "active_ingredient": "المادة الفعالة",
        "strength": "التركيز",
        "dosage_form": "الشكل الدوائي",
        "quantity": "الكمية",
        "sales_quantity": "كمية المبيعات",
        "branch": "الفرع",
    }
    return [
        label
        for field, label in labels.items()
        if entry.get(field) in (None, "")
    ]
