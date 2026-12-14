"""sales_link.py - ربط المبيعات بالمخزون عندما لا يوجد رمز صنف (المبيعات بالاسم فقط).

يُنشئ لكل صنف في المخزون أسماء مقبولة (اسم الملف، الاسم التجاري، العربي، أول كلمتين)،
وأي اسم يدل على أكثر من صنف يُهمل بدل التخمين.
"""
from __future__ import annotations

from rapidfuzz import fuzz, process

from normalize import _clean_text, _load_database

FUZZY_CUTOFF = 93


def _product_key(row: dict, norm: dict) -> str:
    if norm.get("match_status") == "matched" and norm.get("matched_commercial_name"):
        return _clean_text(norm["matched_commercial_name"])
    return _clean_text(row.get("item_name"))


def daily_sales_by_row(clean_rows: list, normalized: list, sales_rows: list) -> dict:
    """يرجع {رقم صف المخزون: متوسط البيع اليومي}."""
    if not sales_rows or not clean_rows:
        return {}
    db = _load_database()
    arabic = dict(zip(db["_name_en_norm"], db["_name_ar_norm"]))
    norms = list(normalized or []) + [{}] * len(clean_rows)

    keys, aliases = [], {}
    for row, norm in zip(clean_rows, norms):
        key = _product_key(row, norm)
        keys.append(key)
        names = {_clean_text(row.get("item_name")), key}
        if norm.get("match_status") == "matched":
            names.add(arabic.get(key, ""))
            names.add(" ".join(key.split()[:2]))
            if arabic.get(key) and norm.get("strength"):
                names.add(_clean_text(f"{arabic[key]} {norm['strength']}"))
        for name in names:
            if name:
                aliases.setdefault(name, set()).add(key)
    unique = {n: next(iter(k)) for n, k in aliases.items() if len(k) == 1}

    totals, cache, seen, dates = {}, {}, set(), []
    for sale in sales_rows:
        if sale.get("date"):
            dates.append(sale["date"])
        qty, raw = sale.get("qty_sold"), sale.get("item_name")
        if qty is None or qty < 0 or not raw:
            continue
        if sale.get("receipt"):  # سطر مكرر حرفياً
            signature = (sale.get("date"), sale["receipt"], raw, qty)
            if signature in seen:
                continue
            seen.add(signature)
        if raw not in cache:
            name = _clean_text(raw)
            key = unique.get(name)
            if key is None and name not in aliases and len(name) >= 6:
                hit = process.extractOne(name, list(unique), scorer=fuzz.ratio, score_cutoff=FUZZY_CUTOFF)
                # لا نطابق تقريبياً إذا اختلفت الأرقام (تركيز أو عبوة)
                if hit and [c for c in hit[0] if c.isdigit()] == [c for c in name if c.isdigit()]:
                    key = unique[hit[0]]
            cache[raw] = key
        if cache[raw]:
            totals[cache[raw]] = totals.get(cache[raw], 0.0) + float(qty)

    if not dates:
        return {}
    from datetime import date
    span = (date.fromisoformat(max(dates)) - date.fromisoformat(min(dates))).days + 1
    return {i: totals[k] / span for i, k in enumerate(keys) if totals.get(k)}
