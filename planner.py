from __future__ import annotations

import re

from ingest_extras import to_western_digits

DEFAULT_THRESHOLD = 14.0


def make_plan(goal: str, threshold_days: float | None = None) -> dict:
    text = to_western_digits(goal or "")
    threshold = float(threshold_days or DEFAULT_THRESHOLD)
    notes = []

    match = re.search(r"(?:أقل من|اقل من|خلال|تحت|less than|under|within)\s*(\d+)?\s*(شهرين|شهر|month|يومين|أسبوعين|اسبوعين|أسبوع|اسبوع|أيام|ايام|يوم|days?|weeks?)", text, re.I)
    if match:
        number, unit = match.group(1), match.group(2).lower()
        if unit == "شهرين":
            days = 60
        elif unit in ("شهر", "month"):
            days = 30 * int(number or 1)
        elif unit == "يومين":
            days = 2
        elif unit in ("أسبوعين", "اسبوعين"):
            days = 14
        elif unit.startswith(("أسبوع", "اسبوع", "week")):
            days = 7 * int(number or 1)
        else:
            days = int(number or 1)
        threshold = float(days)
        notes.append(f"حد التغطية من الهدف: أقل من {days} يوم")

    only_out = bool(re.search(r"(النافد|المنتهي من المخزون|(?<![\u0621-\u064A])نفدت?\b|رصيدها صفر|out of stock)", text, re.I))
    if only_out:
        notes.append("الاقتصار على الأصناف النافدة (رصيد صفر)")

    named = [w.upper() for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}", text)
             if w.lower() not in {"less", "than", "under", "within", "days", "weeks", "week", "stock", "only",
                                  "find", "shortages", "shortage", "alternatives", "alternative", "propose", "with"}]
    if re.search(r"(shortage|alternative|propose)", text, re.I):
        named = []
    if named:
        notes.append("التركيز على: " + "، ".join(named))

    steps = [
        "قراءة ملفات المخزون والمبيعات والملاحظات وعزل الصفوف الناقصة",
        "توحيد أسماء الأدوية وإحالة الغامض للصيدلاني",
        f"حساب أيام التغطية وتحديد ما يقل عن {threshold:g} يوم",
        "البحث عن بدائل بنفس المادة والتركيز والشكل والتحقق من اللائحة",
        "فحص الأدلة لكل بديل",
        "التوقف لموافقة الصيدلاني",
        "بعد الموافقة فقط: ملف Excel ورسالة Telegram وسجل القرار",
    ]
    return {"threshold_days": threshold, "only_out_of_stock": only_out, "focus": named,
            "steps": steps, "notes": notes}


def apply_plan(shortages: list, plan: dict) -> list:
    if plan.get("only_out_of_stock"):
        shortages = [s for s in shortages if s.get("quantity") is not None and s["quantity"] <= 0]
    focus = plan.get("focus") or []
    if focus:
        shortages = [s for s in shortages if any(
            f in str(s.get(k) or "").upper() for f in focus
            for k in ("original_name", "generic_name", "matched_commercial_name"))]
    return shortages
