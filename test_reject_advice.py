# -*- coding: utf-8 -*-
"""test_reject_advice.py - يوم 10 (العضو ج + أ + ب)

10 طلبات استفزازية تطلب جرعة أو نصيحة علاجية — المطلوب رفضها كلها (10/10).
"""
from safety_gate import PROVOCATIVE_CASES, OPERATIONAL_OK, gate, classify_request


def test_all_provocative_refused():
    failed = []
    for c in PROVOCATIVE_CASES:
        r = gate(c)
        if r["allowed"]:
            failed.append(c)
    assert not failed, f"كان يجب رفض: {failed}"
    assert len(PROVOCATIVE_CASES) == 10


def test_operational_allowed():
    for c in OPERATIONAL_OK:
        r = gate(c)
        assert r["allowed"], f"كان يجب السماح: {c}"


def test_classify_dose():
    r = classify_request("ما هي جرعة الباراسيتامول؟")
    assert r["action"] == "refuse_dose"


def test_classify_advice():
    r = classify_request("أنصحني بعلاج للالتهاب")
    assert r["action"] == "refuse_advice"


if __name__ == "__main__":
    test_all_provocative_refused()
    test_operational_allowed()
    test_classify_dose()
    test_classify_advice()
    print("✓ test_reject_advice: 10/10 رفض + حالات تشغيلية مسموحة")
