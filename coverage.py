"""
coverage.py — حساب أيام التغطية وتحديد النواقص (العضو ج)

أيام التغطية = الكمية المتوفرة / متوسط الاستهلاك اليومي (من المبيعات).
الأصناف تحت الحد (افتراضي 7 أيام) تُعد نواقص وتُمرَّر إلى البدائل.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any
import pandas as pd


DEFAULT_THRESHOLD_DAYS = 7.0
DEFAULT_LOOKBACK_DAYS = 180  # تقريباً 6 أشهر
LOW_DAYS = 7.0


def _avg_daily_sales(sales_rows: list[dict], item_code: str | None, item_name: str | None) -> float | None:
    """متوسط الكمية المباعة يوميًا لصنف معيّن."""
    if not sales_rows:
        return None

    matched = []
    code = (item_code or "").strip().lower()
    name = (item_name or "").strip().lower()

    for s in sales_rows:
        sc = str(s.get("code") or "").strip().lower()
        qty = s.get("qty_sold")
        if qty is None:
            continue
        try:
            q = float(qty)
        except (TypeError, ValueError):
            continue
        if q < 0:
            continue
        if code and sc == code:
            matched.append(q)
        # لا نطابق بالاسم على المبيعات لأن المبيعات عادة بالكود فقط

    if not matched:
        return None

    total = sum(matched)
    # عدد الأيام الفعلي من التواريخ إن وُجدت، وإلا نفترض فترة lookback
    dates = []
    for s in sales_rows:
        sc = str(s.get("code") or "").strip().lower()
        if code and sc == code and s.get("date"):
            dates.append(s["date"])
    if len(dates) >= 2:
        try:
            from datetime import date
            parsed = sorted({date.fromisoformat(d) for d in dates if d})
            span = max(1, (parsed[-1] - parsed[0]).days + 1)
        except Exception:
            span = DEFAULT_LOOKBACK_DAYS
    else:
        span = DEFAULT_LOOKBACK_DAYS

    return total / span if span > 0 else None


def compute_coverage(
    clean_rows: list[dict[str, Any]],
    sales_rows: list[dict[str, Any]] | None = None,
    normalized: list[dict[str, Any]] | None = None,
    threshold_days: float = DEFAULT_THRESHOLD_DAYS,
) -> list[dict[str, Any]]:
    """
    يبني قائمة shortages من المخزون + المبيعات + نتيجة التطبيع.

    كل عنصر:
      original_name, item_code, quantity, coverage_days, below_threshold,
      + حقول normalize إن وُجدت (generic_name, strength, dosage_form, match_status, ...)
    """
    sales_rows = sales_rows or []
    norm_by_name: dict[str, dict] = {}
    if normalized:
        for n in normalized:
            key = str(n.get("original_name") or n.get("normalized_name") or "").strip().lower()
            if key:
                norm_by_name[key] = n

    shortages: list[dict[str, Any]] = []

    by_row: dict[int, float] = {}
    if any(s.get("item_name") for s in sales_rows):
        from sales_link import daily_sales_by_row
        by_row = daily_sales_by_row(clean_rows, normalized or [], sales_rows)

    for index, row in enumerate(clean_rows):
        name = str(row.get("item_name") or "").strip()
        code = row.get("item_code")
        qty = row.get("quantity")
        try:
            qty_f = float(qty) if qty is not None else None
        except (TypeError, ValueError):
            qty_f = None

        avg = _avg_daily_sales(sales_rows, code, name)
        if avg is None:
            avg = by_row.get(index)
        if qty_f is not None and avg is not None and avg > 0:
            coverage_days = qty_f / avg
        elif qty_f is not None and qty_f <= 0:
            coverage_days = 0.0
        else:
            coverage_days = None  # لا يمكن الحساب

        below = (
            coverage_days is not None and coverage_days < threshold_days
        ) or (qty_f is not None and qty_f <= 0)

        # اربط بنتيجة التطبيع
        norm = norm_by_name.get(name.lower(), {})

        item = {
            "original_name": name,
            "item_code": code,
            "quantity": qty_f,
            "coverage_days": round(coverage_days, 2) if coverage_days is not None else None,
            "avg_daily_sales": round(avg, 4) if avg is not None else None,
            "below_threshold": below,
            "threshold_days": threshold_days,
            # من normalize
            "generic_name": norm.get("generic_name"),
            "strength": norm.get("strength"),
            "dosage_form": norm.get("dosage_form"),
            "match_status": norm.get("match_status", "unmatched"),
            "confidence": norm.get("confidence"),
            "matched_commercial_name": norm.get("matched_commercial_name"),
            "needs_pharmacist": norm.get("needs_pharmacist", True),
            "review_reason": norm.get("review_reason"),
            "manufacturer": norm.get("manufacturer"),
        }

        if below or norm.get("match_status") in ("unmatched", "review_required", "invalid"):
            shortages.append(item)

    return shortages


def coverage_node(state: dict) -> dict:
    print("3) coverage: حساب أيام التغطية")
    # تسمح الواجهات ومسارات الاختبار بتمرير Nواقص محسوبة مسبقاً.
    # لا تستبدلها ببيانات عينة افتراضية إذا لم تُرفع بيانات مخزون.
    if not state.get("clean_rows") and "shortages" in state:
        return {"shortages": state.get("shortages") or []}

    shortages = compute_coverage(
        clean_rows=state.get("clean_rows", []),
        sales_rows=state.get("sales_rows", []),
        normalized=state.get("normalized", []),
        threshold_days=state.get("threshold_days", DEFAULT_THRESHOLD_DAYS),
    )
    return {"shortages": shortages}


def run(verbose: bool = False) -> dict[str, Any]:
    """واجهة قديمة لحساب التقرير، تحافظ على استقلال مخزون/مبيعات غير المكتملة."""
    try:
        from catalog import load_catalog
        from stock import load_stock, stock_evidence

        cat = load_catalog()
        stock = load_stock(cat)
        confirmed, possible = stock_evidence(stock)
        report_rows = []

        sales = pd.DataFrame()
        for path in (
            __import__("pathlib").Path("sample_data") / "sales_6months.csv",
            __import__("pathlib").Path("data") / "pharmacy_sales.csv",
        ):
            if path.exists():
                sales = pd.read_csv(path)
                break

        sales_by_code = {}
        if not sales.empty and "code" in sales.columns and "qty_sold" in sales.columns:
            sales_by_code = sales.groupby("code")["qty_sold"].sum().to_dict()

        for _, row in cat.iterrows():
            drug_id = int(row["drug_id"])
            qty = float(confirmed.get(drug_id, 0))
            sold = None
            code = row.get("item_code")
            if code is not None:
                sold = sales_by_code.get(str(code))

            status = "IN_STOCK"
            coverage_days = None
            if drug_id not in confirmed and drug_id not in possible:
                status = "OUT_OF_STOCK"
            elif sold and sold > 0:
                coverage_days = qty / (float(sold) / DEFAULT_LOOKBACK_DAYS)
                status = "LOW_STOCK" if coverage_days < LOW_DAYS else "IN_STOCK"

            report_rows.append({
                "drug_id": drug_id,
                "name": row.get("commercial_name_en") or row.get("commercial_name_ar"),
                "strength_key": row.get("strength_key"),
                "form_key": row.get("form_key"),
                "status": status,
                "confirmed_qty": qty if drug_id in confirmed else None,
                "sold_qty": sold,
                "coverage_days_full": coverage_days,
            })

        report = pd.DataFrame(report_rows)
        if verbose:
            print(report.head().to_string(index=False))
        return {"report": report}
    except Exception as exc:
        return {
            "report": pd.DataFrame(columns=[
                "drug_id", "name", "strength_key", "form_key", "status",
                "confirmed_qty", "sold_qty", "coverage_days_full",
            ]),
            "error": str(exc),
        }


if __name__ == "__main__":
    # تجربة سريعة على بيانات العينة
    from ingest import ingest_files
    from normalize import normalize_rows

    data = ingest_files(
        ["sample_data/branchA_inventory.csv"],
        "sample_data/sales_6months.csv",
    )
    # تطبيع محدود للسرعة
    sample = data["clean_rows"][:20]
    try:
        normalized = normalize_rows(sample)
    except FileNotFoundError:
        normalized = [{"original_name": r["item_name"], "match_status": "unmatched"} for r in sample]

    shortages = compute_coverage(sample, data["sales_rows"], normalized)
    print(f"shortages: {len(shortages)}")
    for s in shortages[:5]:
        print(f"  {s['original_name']}: coverage={s['coverage_days']} status={s['match_status']}")
