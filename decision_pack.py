# -*- coding: utf-8 -*-
"""decision_pack.py - PharmaGuard-AR (العضو ج)

يبني حزمة القرار الكاملة لكل صنف ناقص/منخفض:
  الصنف | الحالة | أيام التغطية | البدائل | الأدلة | الثقة | يحتاج مراجعة صيدلاني

المبادئ:
  - لا مقترح بلا مرجع
  - الغامض / ثقة منخفضة → يُرفع للصيدلاني
  - كل مخرجات «اقتراح بانتظار موافقة صيدلاني مرخّص»
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pandas as pd

from alternatives import (
    APPROVAL_NOTE,
    build_context,
    find_alternative,
    resolve_product,
)
from catalog import load_catalog
from coverage import LOW_DAYS, run as run_coverage
from stock import load_stock, stock_evidence

# الحالات التي تدخل في حزمة القرار
SHORTAGE_STATUSES = {"OUT_OF_STOCK", "LOW_STOCK"}


def _confidence(alt: dict, coverage_days: float | None, status: str) -> str:
    """تقدير بسيط للثقة يُعرض للصيدلاني."""
    if alt.get("type") == "insufficient_data":
        return "low"
    if alt.get("type") == "possible_in_stock":
        return "medium"  # اسم المخزون غير كافٍ للتأكيد
    if alt.get("type") == "none":
        return "high"  # نثق أنه لا يوجد بديل مطابق
    if alt.get("type") == "in_stock":
        return "high"
    if alt.get("type") == "order_needed":
        return "medium"
    return "medium"


def _needs_review(alt: dict, conf: str) -> bool:
    """هل يجب أن يراجع الصيدلاني قبل الموافقة؟"""
    if alt.get("type") in ("possible_in_stock", "insufficient_data", "none"):
        return True
    if conf == "low":
        return True
    # حتى البديل المؤكد يبقى بانتظار موافقة مرخّص
    return True  # السياسة: كل شيء يحتاج موافقة صريحة


def build_one(
    drug_id: int,
    row: pd.Series,
    cat: pd.DataFrame,
    evidence: tuple,
    syria_set: set,
) -> dict[str, Any]:
    """يبني حزمة قرار لصنف واحد."""
    alt = find_alternative(cat, evidence, syria_set, int(drug_id))
    cov_days = row.get("coverage_days_full")
    if pd.isna(cov_days):
        cov_days = None
    else:
        cov_days = round(float(cov_days), 1)

    conf = _confidence(alt, cov_days, row.get("status", ""))
    needs = _needs_review(alt, conf)

    pack = {
        "drug_id": int(drug_id),
        "product_name": row.get("name") or alt.get("product") or "",
        "strength_key": row.get("strength_key"),
        "form_key": row.get("form_key"),
        "status": row.get("status"),
        "confirmed_qty": float(row["confirmed_qty"]) if pd.notna(row.get("confirmed_qty")) else 0.0,
        "sold_qty": float(row["sold_qty"]) if pd.notna(row.get("sold_qty")) else None,
        "coverage_days": cov_days,
        "threshold_days": LOW_DAYS,
        "alternative": alt,
        "confidence": conf,
        "needs_pharmacist_review": needs,
        "requires_pharmacist_approval": True,
        "note": APPROVAL_NOTE,
        "in_syria_registry": alt.get("in_syria_registry"),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    return pack


def build_packs(
    report: pd.DataFrame | None = None,
    only_statuses: set | None = None,
) -> list[dict[str, Any]]:
    """
    يبني قائمة حزم القرار للأصناف الناقصة/المنخفضة.

    إذا لم يُمرَّر report يستدعي coverage.run().
    """
    only_statuses = only_statuses or SHORTAGE_STATUSES
    cat, evidence, syria = build_context()

    if report is None:
        cov = run_coverage(verbose=False)
        report = cov["report"]

    shortages = report[report["status"].isin(only_statuses)].copy()
    packs = []
    for drug_id, row in shortages.iterrows():
        packs.append(build_one(int(drug_id), row, cat, evidence, syria))

    # ترتيب: OUT أولاً ثم LOW، ثم أقل تغطية
    order = {"OUT_OF_STOCK": 0, "LOW_STOCK": 1}
    packs.sort(
        key=lambda p: (
            order.get(p["status"], 9),
            p["coverage_days"] if p["coverage_days"] is not None else 999,
        )
    )
    return packs


def packs_to_dataframe(packs: list[dict]) -> pd.DataFrame:
    """جدول مبسّط للعرض في الواجهة أو Excel."""
    rows = []
    for p in packs:
        alt = p.get("alternative") or {}
        alt_name = None
        alt_type = alt.get("type")
        if alt.get("found") and alt.get("alternative"):
            alt_name = alt["alternative"].get("trade_name")
        elif alt.get("candidates"):
            alt_name = alt["candidates"][0].get("trade_name") if alt["candidates"] else None

        rows.append({
            "drug_id": p["drug_id"],
            "product_name": p["product_name"],
            "status": p["status"],
            "confirmed_qty": p["confirmed_qty"],
            "coverage_days": p["coverage_days"],
            "alt_type": alt_type,
            "alt_name": alt_name,
            "confidence": p["confidence"],
            "needs_review": p["needs_pharmacist_review"],
            "in_syria": p.get("in_syria_registry"),
            "reason": alt.get("reason"),
        })
    return pd.DataFrame(rows)


def summarize(packs: list[dict]) -> dict:
    """ملخص سريع لعدد الحزم حسب النوع."""
    from collections import Counter
    types = Counter((p.get("alternative") or {}).get("type") for p in packs)
    statuses = Counter(p["status"] for p in packs)
    return {
        "n_packs": len(packs),
        "by_status": dict(statuses),
        "by_alt_type": dict(types),
        "n_needs_review": sum(1 for p in packs if p["needs_pharmacist_review"]),
    }


if __name__ == "__main__":
    print("Building decision packs (may take a minute for matching)...")
    packs = build_packs()
    print(summarize(packs))
    df = packs_to_dataframe(packs)
    print(df.to_string(index=False))
    df.to_csv("decision_packs_preview.csv", index=False, encoding="utf-8-sig")
    print("\n→ decision_packs_preview.csv written")
