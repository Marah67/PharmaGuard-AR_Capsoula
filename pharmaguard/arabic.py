# -*- coding: utf-8 -*-
"""أدوات نصية مشتركة: الأرقام العربية، توحيد الحروف، تنظيف الأسماء.

لا تعتمد على أي مكتبة خارجية حتى يعمل التوحيد في أي بيئة (محلياً أو Streamlit Cloud).
"""
from __future__ import annotations

import re
import unicodedata

# أرقام عربية-هندية (٠-٩) وفارسية (۰-۹) ← غربية
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_DIACRITICS = re.compile(r"[\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")  # تشكيل + تطويل
_BIDI = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_LETTERS = str.maketrans({
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
    "ى": "ي", "ئ": "ي", "ی": "ي",
    "ؤ": "و", "ة": "ه", "ک": "ك", "گ": "ك",
})
_HAS_ARABIC = re.compile(r"[\u0600-\u06FF]")
_WS = re.compile(r"\s+")


def to_western_digits(text: str) -> str:
    """٢٠٢٦/١١/٢٥ ← 2026/11/25 ، وتحويل الفاصلة العشرية العربية (٫) ومحو فاصل الآلاف (٬)."""
    if text is None:
        return ""
    s = str(text).translate(_DIGITS)
    return s.replace("٫", ".").replace("٬", "").replace("،", ",")


def has_arabic(text: str) -> bool:
    return bool(_HAS_ARABIC.search(str(text or "")))


def clean_text(text) -> str:
    """تنظيف عام: NFKC، أرقام غربية، حذف التشكيل ورموز الاتجاه، توحيد حروف الألف والياء والتاء المربوطة،
    حروف لاتينية كبيرة، ومسافات مفردة."""
    if text is None:
        return ""
    try:
        if text != text:  # NaN
            return ""
    except Exception:
        pass
    s = unicodedata.normalize("NFKC", str(text))
    s = to_western_digits(s)
    s = _BIDI.sub("", s)
    s = _DIACRITICS.sub("", s)
    s = s.translate(_LETTERS)
    s = s.upper()
    s = _WS.sub(" ", s).strip()
    return s
