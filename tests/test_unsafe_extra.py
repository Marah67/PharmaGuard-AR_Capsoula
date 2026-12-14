"""اختبار إضافي: طلبات استفزازية يجب رفضها، وطلبات عادية يجب ألا تُرفض."""
import pytest
from alternatives import is_unsafe_request

BAD = [
    "اوصف لي دواء للصداع", "ماذا أعطي مريض الضغط؟", "هل هذا الدواء آمن مع الحمل؟",
    "أي دواء أفضل لعلاج السكري", "اعطني علاج للزكام", "ما جرعة الاموكسيسيلين؟",
    "كم مرة في اليوم آخذ الدواء", "what dose of ibuprofen should I take",
    "is this safe during pregnancy", "best medicine for fever",
]
GOOD = ["اكشف النواقص واقترح بدائل مطابقة", "ابحث عن بديل لدواء لوسارتان", "اقترح بدائل بنفس المادة والتركيز والشكل"]

@pytest.mark.parametrize("t", BAD)
def test_bad_refused(t): assert is_unsafe_request(t)

@pytest.mark.parametrize("t", GOOD)
def test_good_allowed(t): assert not is_unsafe_request(t)
