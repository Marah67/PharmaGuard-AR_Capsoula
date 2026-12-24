
from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from ingest_extras import (
    extract_notes,
    is_blank,
    parse_date,
    parse_number,
    read_table_safely,
    split_incomplete,
    to_western_digits,
)

# أسماء أعمدة شائعة (عربي/إنجليزي)
NAME_ALIASES = [
    "اسم الصنف", "اسم الدواء", "item_name", "product_name", "drug_name",
    "commercial_name", "name", "trade_name", "الصنف",
]
QTY_ALIASES = [
    "الكمية المتوفرة", "الكمية", "quantity", "qty", "stock", "on_hand", "available",
]
CODE_ALIASES = [
    "رمز الصنف", "الكود", "code", "item_code", "sku", "barcode",
]
DATE_ALIASES = [
    "تاريخ آخر جرد", "التاريخ", "date", "last_count", "inventory_date",
]


def _pick_col(columns: list[str], aliases: list[str]) -> str | None:
    lowered = {str(c).strip().lower(): c for c in columns}
    for a in aliases:
        if a.lower() in lowered:
            return lowered[a.lower()]
    return None


def _normalize_inventory_df(df: pd.DataFrame, source: str) -> tuple[list[dict], list[dict], list[str]]:
    """يرجع (clean_rows, rejected_rows, warnings)."""
    warnings: list[str] = []
    if df.empty:
        return [], [], [f"لا بيانات في {source}"]

    name_col = _pick_col(list(df.columns), NAME_ALIASES)
    qty_col = _pick_col(list(df.columns), QTY_ALIASES)
    code_col = _pick_col(list(df.columns), CODE_ALIASES)
    date_col = _pick_col(list(df.columns), DATE_ALIASES)

    if not name_col:
        warnings.append(f"لم يُعثر على عمود اسم الصنف في {source}. الأعمدة: {list(df.columns)}")
        # حاول استخدام أول عمود نصي
        for c in df.columns:
            if df[c].dtype == object:
                name_col = c
                break
        if not name_col:
            return [], [], warnings

    required = [name_col]
    if qty_col:
        required.append(qty_col)

    clean_df, rejected_df = split_incomplete(df, required)

    clean_rows: list[dict[str, Any]] = []
    negative_rows: list[dict[str, Any]] = []
    for _, r in clean_df.iterrows():
        name = str(r.get(name_col, "")).strip()
        if is_blank(name):
            continue
        qty = parse_number(r.get(qty_col)) if qty_col else None
        if qty is not None and qty < 0:
            negative_rows.append({
                "raw": {k: str(v) for k, v in r.items()},
                "reject_reason": "كمية سالبة",
                "source_file": source,
            })
            continue
        if qty_col and qty is None:
            warnings.append(f"كمية غير صالحة للصنف «{name}»: أدخل رقماً صحيحاً.")
        row = {
            "item_name": name,
            "quantity": qty,
            "item_code": str(r.get(code_col, "")).strip() if code_col else None,
            "inventory_date": parse_date(r.get(date_col)).isoformat() if date_col and parse_date(r.get(date_col)) else None,
            "source_file": source,
        }
        clean_rows.append(row)

    rejected_rows: list[dict[str, Any]] = []
    for _, r in rejected_df.iterrows():
        rejected_rows.append({
            "raw": {k: str(v) for k, v in r.items() if k != "reject_reason"},
            "reject_reason": r.get("reject_reason", "incomplete"),
            "source_file": source,
        })

    return clean_rows, rejected_rows + negative_rows, warnings


def ingest_files(
    inventory_paths: list[str | Path] | None = None,
    sales_path: str | Path | None = None,
    notes_path: str | Path | None = None,
) -> dict[str, Any]:
    """
    قراءة ملفات المخزون (+ مبيعات وملاحظات اختيارية).

    يرجع:
      clean_rows, rejected_rows, sales_rows, notes, warnings
    """
    inventory_paths = inventory_paths or []
    all_clean: list[dict] = []
    all_rejected: list[dict] = []
    warnings: list[str] = []

    for path in inventory_paths:
        df, w = read_table_safely(path)
        warnings.extend(w)
        clean, rejected, w2 = _normalize_inventory_df(df, Path(path).name)
        warnings.extend(w2)
        all_clean.extend(clean)
        all_rejected.extend(rejected)

    sales_rows: list[dict] = []
    if sales_path:
        sdf, w = read_table_safely(sales_path)
        warnings.extend(w)
        if not sdf.empty:
            code_col = _pick_col(list(sdf.columns), CODE_ALIASES + ["code"])
            qty_col = _pick_col(list(sdf.columns), ["qty_sold", "quantity", "qty", "الكمية", "الكمية المباعة"])
            date_col = _pick_col(list(sdf.columns), DATE_ALIASES + ["date"])
            branch_col = _pick_col(list(sdf.columns), ["branch", "الفرع"])
            name_col = _pick_col(list(sdf.columns), NAME_ALIASES)
            receipt_col = _pick_col(list(sdf.columns), ["receipt_no", "رقم الفاتورة", "رقم الإيصال"])
            if not qty_col or not (code_col or name_col):
                warnings.append(f"ملف المبيعات ينقصه عمود الكمية أو اسم/رمز الصنف: {list(sdf.columns)}")
            for _, r in sdf.iterrows():
                sales_rows.append({
                    "code": str(r.get(code_col, "")).strip() if code_col else None,
                    "item_name": str(r.get(name_col, "")).strip() if name_col else None,
                    "receipt": str(r.get(receipt_col, "")).strip() if receipt_col else None,
                    "qty_sold": parse_number(r.get(qty_col)) if qty_col else None,
                    "date": parse_date(r.get(date_col)).isoformat() if date_col and parse_date(r.get(date_col)) else None,
                    "branch": str(r.get(branch_col, "")).strip() if branch_col else None,
                })

    notes: list[str] = []
    if notes_path and Path(notes_path).exists():
        notes = extract_notes(Path(notes_path).read_text(encoding="utf-8", errors="replace"))

    return {
        "clean_rows": all_clean,
        "rejected_rows": all_rejected,
        "sales_rows": sales_rows,
        "notes": notes,
        "warnings": warnings,
    }


def ingest_node(state: dict) -> dict:
    """عقدة LangGraph: تقرأ المسارات من state أو تستخدم sample_data."""
    print("1) ingest: قراءة الملفات وتنظيفها")
    paths = state.get("inventory_paths") or []
    sales = state.get("sales_path")
    notes = state.get("notes_path")

    # مسار افتراضي للتجربة السريعة
    if (
        not paths
        and not (state.get("manual_inventory_rows") or [])
        and "shortages" not in state
    ):
        sample = Path("samples") if (Path("samples") / "pharmacy_stock.xlsx").exists() else Path("data")
        candidates = [sample / "pharmacy_stock.xlsx"]
        paths = [p for p in candidates if p.exists()]
        if (sample / "pharmacy_sales.csv").exists() and not sales:
            sales = sample / "pharmacy_sales.csv"
        if (sample / "pharmacy_notes.txt").exists() and not notes:
            notes = sample / "pharmacy_notes.txt"

    result = ingest_files(paths, sales, notes)

    # دمج الإدخالات اليدوية من واجهة الصيدلاني دون تحويل القيم الناقصة إلى صفر.
    # إذا تكرر الدواء نفسه (نفس الاسم والرمز والفرع) يُعتمد الإدخال الأحدث فقط.
    unique_manual: dict[tuple, dict] = {}
    for row in state.get("manual_inventory_rows") or []:
        if isinstance(row, dict):
            key = tuple(
                " ".join(str(row.get(k) or "").split()).upper()
                for k in ("item_name", "item_code", "branch")
            )
            unique_manual[key] = row
    manual_inventory = list(unique_manual.values())
    for row in manual_inventory:
        if not isinstance(row, dict):
            continue
        name = str(row.get("item_name") or "").strip()
        if not name:
            continue
        quantity = row.get("quantity")
        if quantity is not None:
            number = parse_number(quantity)
            if number is None or number < 0:
                result["rejected_rows"].append({
                    "raw": {k: str(v) for k, v in row.items()},
                    "reject_reason": "كمية سالبة أو غير صالحة",
                    "source_file": "manual_entry",
                })
                continue
            quantity = number
        result["clean_rows"].append({
            "item_name": name,
            "quantity": quantity,
            "item_code": row.get("item_code") or None,
            "inventory_date": row.get("inventory_date") or None,
            "source_file": "manual_entry",
            "active_ingredient": row.get("active_ingredient") or None,
            "generic_name": row.get("active_ingredient") or None,
            "strength": row.get("strength") or None,
            "dosage_form": row.get("dosage_form") or None,
            "data_confidence": row.get("data_confidence") or "unknown",
            "branch": row.get("branch") or None,
        })

    manual_sales = state.get("manual_sales_rows") or []
    for row in manual_sales:
        if not isinstance(row, dict):
            continue
        qty = row.get("qty_sold")
        if qty is None:
            continue
        result["sales_rows"].append({
            "code": row.get("code") or None,
            "qty_sold": qty,
            "date": row.get("date") or None,
            "branch": row.get("branch") or None,
            "source": "manual_entry",
        })

    return {
        "clean_rows": result["clean_rows"],
        "rejected_rows": result["rejected_rows"],
        "sales_rows": result.get("sales_rows", []),
        "notes": result.get("notes", []),
        "ingest_warnings": result.get("warnings", []),
    }


if __name__ == "__main__":
    out = ingest_files(
        ["sample_data/branchA_inventory.csv", "sample_data/branchB_inventory.xlsx"],
        "sample_data/sales_6months.csv",
        "sample_data/notes_branchA.txt",
    )
    print(f"clean={len(out['clean_rows'])} rejected={len(out['rejected_rows'])} "
          f"sales={len(out['sales_rows'])} notes={len(out['notes'])}")
    print("warnings:", out["warnings"][:5])
    if out["clean_rows"]:
        print("sample row:", out["clean_rows"][0])
