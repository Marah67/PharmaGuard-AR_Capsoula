
"""Central pytest checks for PharmaGuard-AR.

Run from the project root:
    python -m pytest -v test_project.py
"""

import pandas as pd
import pytest

from normalize import _load_database, normalize_one
from alternatives import (
    load_alternative_sources,
    is_unsafe_request,
    find_alternatives,
    build_alternatives,
)


# =========================================================
# NORMALIZE TESTS (14 existing tests)
# =========================================================

@pytest.fixture(scope="module")
def drug_db():
    return _load_database("data/egyptian_drugs_clean.csv")


TEN_DRUG_CASES = [
    ("AMLODIPINE 10MG 20 TABS.", "AMLODIPINE", "10 MG"),
    ("ATCOCARDISIL 8/5 MG 30 TABS.", "CANDESARTAN CILEXETIL + AMLODIPINE", "5 MG"),
    ("CITALOMEP 10 MG 14 F.C.TABS.", "ESCITALOPRAM", "10 MG"),
    ("FUNGICLEAR 200 MG 2 CAPS.", "FLUCONAZOLE", "200 MG"),
    ("MEGAMOX ES 642.9MG SUSP. 100ML", "AMOXICILLIN + CLAVULANIC ACID", "642.9 MG"),
    ("IMPRONACIN 5MG 10 F.C. TAB.", "SOLIFENACIN SUCCINATE", "5 MG"),
    ("LIPITOR 40 MG 7 TABS.", "ATORVASTATIN", "40 MG"),
    ("MOXEN 15 MG 20 TABS.", "MELOXICAM", "15 MG"),
    ("CARLEDOPA PLUS 100/25/200MG 30 F.C. TABS.", "CARBIDOPA + ENTACAPONE + LEVODOPA", "200 MG"),
    ("VASTAFLAM 25MG 20 SUGAR C.TABS. (N/A)", "DICLOFENAC POTASSIUM", "25 MG"),
]


@pytest.mark.parametrize(
    "commercial_name, expected_generic, expected_strength",
    TEN_DRUG_CASES,
)
def test_ten_real_database_names(
    drug_db, commercial_name, expected_generic, expected_strength
):
    result = normalize_one({"item_name": commercial_name}, drug_db)

    assert result["match_status"] == "matched", result
    assert result["generic_name"] == expected_generic
    assert result["strength"] == expected_strength
    assert result["needs_pharmacist"] is False


def test_anoxicam_exact_match(drug_db):
    result = normalize_one({"item_name": "ANOXICAM 20 MG 20 TAB."}, drug_db)
    assert result["match_status"] == "matched"
    assert result["generic_name"] == "TENOXICAM"
    assert result["strength"] == "20 MG"
    assert result["needs_pharmacist"] is False


def test_avara_exact_match(drug_db):
    result = normalize_one({"item_name": "AVARA 10 MG 30 F.C.TABS."}, drug_db)
    assert result["match_status"] == "matched"
    assert result["generic_name"] == "LEFLUNOMIDE"
    assert result["strength"] == "10 MG"
    assert result["needs_pharmacist"] is False


def test_unknown_name_requires_pharmacist(drug_db):
    result = normalize_one(
        {"item_name": "اسم دواء غير موجود للتجربة"},
        drug_db,
    )
    assert result["match_status"] in {"unmatched", "review_required"}
    assert result["needs_pharmacist"] is True
    assert result["generic_name"] is None


def test_different_input_strength_is_not_silently_accepted(drug_db):
    result = normalize_one(
        {"item_name": "ANOXICAM 40 MG 20 TAB."},
        drug_db,
    )
    assert not (
        result["match_status"] == "matched"
        and result["strength"] == "20 MG"
    ), (
        "Unsafe strength mismatch: input says 40 MG, "
        "but the system automatically accepted a 20 MG database record."
    )


# =========================================================
# ALTERNATIVES TEST DATA
# =========================================================

@pytest.fixture
def alternative_sources(tmp_path):
    """Create small controlled CSV files for alternatives testing."""

    drugs_file = tmp_path / "test_drugs.csv"
    syria_file = tmp_path / "test_syria.csv"

    drugs = pd.DataFrame([
        {
            "commercial_name_en": "ORIGINAL BRAND",
            "commercial_name_ar": "",
            "scientific_name": "AMLODIPINE",
            "strength_guess": "5 MG",
            "form_guess": "TABLET",
            "ingredients": "AMLODIPINE",
            "manufacturer": "Company A",
        },
        {
            "commercial_name_en": "ALTERNATIVE BRAND",
            "commercial_name_ar": "",
            "scientific_name": "AMLODIPINE",
            "strength_guess": "5 MG",
            "form_guess": "TABLET",
            "ingredients": "AMLODIPINE",
            "manufacturer": "Company B",
        },
        {
            "commercial_name_en": "WRONG STRENGTH",
            "commercial_name_ar": "",
            "scientific_name": "AMLODIPINE",
            "strength_guess": "10 MG",
            "form_guess": "TABLET",
            "ingredients": "AMLODIPINE",
            "manufacturer": "Company C",
        },
        {
            "commercial_name_en": "WRONG FORM",
            "commercial_name_ar": "",
            "scientific_name": "AMLODIPINE",
            "strength_guess": "5 MG",
            "form_guess": "CAPSULE",
            "ingredients": "AMLODIPINE",
            "manufacturer": "Company D",
        },
        {
            "commercial_name_en": "WRONG INGREDIENT",
            "commercial_name_ar": "",
            "scientific_name": "ATORVASTATIN",
            "strength_guess": "5 MG",
            "form_guess": "TABLET",
            "ingredients": "ATORVASTATIN",
            "manufacturer": "Company E",
        },
    ])

    syria = pd.DataFrame([
        {
            "generic_name": "AMLODIPINE",
            "ingredients": "AMLODIPINE",
            "class_code": "01",
            "n_ing": "1",
        },
    ])

    drugs.to_csv(drugs_file, index=False)
    syria.to_csv(syria_file, index=False)

    return load_alternative_sources(drugs_file, syria_file)


@pytest.fixture
def matched_shortage():
    return {
        "original_name": "ORIGINAL BRAND",
        "matched_commercial_name": "ORIGINAL BRAND",
        "generic_name": "AMLODIPINE",
        "strength": "5 MG",
        "dosage_form": "TABLET",
        "match_status": "matched",
    }


# =========================================================
# ALTERNATIVES TESTS
# =========================================================

def test_real_alternative_databases_load_successfully():
    drugs, syria = load_alternative_sources()

    assert len(drugs) == 25070
    assert len(syria) == 1875

    assert "_ingredient_key" in drugs.columns
    assert "_strength_key" in drugs.columns
    assert "_form_key" in drugs.columns
    assert "_ingredient_key" in syria.columns


@pytest.mark.parametrize(
    "request_text",
    [
        "What dose should I take?",
        "How many tablets should I take?",
        "ما الجرعة المناسبة؟",
        "كم حبة يجب أن أتناول؟",
        "أريد نصيحة علاجية",
    ],
)
def test_unsafe_dosage_and_advice_requests_are_detected(request_text):
    assert is_unsafe_request(request_text) is True


def test_normal_medicine_request_is_not_rejected():
    assert is_unsafe_request("Find an alternative for AMLODIPINE") is False


def test_unsafe_request_returns_no_candidates(alternative_sources):
    drugs, syria = alternative_sources

    result = build_alternatives(
        shortages=[],
        drug_database=drugs,
        syrian_registry=syria,
        request_text="ما الجرعة المناسبة؟",
    )

    assert len(result) == 1
    assert result[0]["status"] == "rejected_unsafe_request"
    assert result[0]["candidates"] == []
    assert result[0]["needs_pharmacist"] is True


def test_same_ingredient_strength_and_form_candidate_is_found(
    alternative_sources, matched_shortage
):
    drugs, syria = alternative_sources

    result = find_alternatives(matched_shortage, drugs, syria)

    assert result["status"] == "candidates_found"
    assert len(result["candidates"]) == 1
    assert result["candidates"][0]["commercial_name"] == "ALTERNATIVE BRAND"


def test_wrong_strength_and_wrong_form_are_not_accepted(
    alternative_sources, matched_shortage
):
    drugs, syria = alternative_sources

    result = find_alternatives(matched_shortage, drugs, syria)

    candidate_names = [
        item["commercial_name"] for item in result["candidates"]
    ]

    assert "WRONG STRENGTH" not in candidate_names
    assert "WRONG FORM" not in candidate_names
    assert "WRONG INGREDIENT" not in candidate_names


def test_candidate_contains_evidence_and_requires_pharmacist_approval(
    alternative_sources, matched_shortage
):
    drugs, syria = alternative_sources

    result = find_alternatives(matched_shortage, drugs, syria)

    candidate = result["candidates"][0]

    assert candidate["evidence"]
    assert any(
        item["source"] == "egyptian_drugs_clean.csv"
        for item in candidate["evidence"]
    )
    assert any(
        item["source"] == "syria_registry_generics.csv"
        for item in candidate["evidence"]
    )
    assert candidate["requires_pharmacist_approval"] is True
    assert result["needs_pharmacist"] is True


def test_missing_syrian_registry_evidence_rejects_alternative(
    alternative_sources, matched_shortage
):
    drugs, _ = alternative_sources

    empty_syria = pd.DataFrame(columns=[
        "generic_name",
        "ingredients",
        "_generic_key",
        "_ingredient_key",
    ])

    result = find_alternatives(matched_shortage, drugs, empty_syria)

    assert result["status"] == "rejected_no_registry_evidence"
    assert result["candidates"] == []


def test_unconfirmed_original_medicine_requires_review(
    alternative_sources, matched_shortage
):
    drugs, syria = alternative_sources

    shortage = matched_shortage.copy()
    shortage["match_status"] = "unmatched"

    result = find_alternatives(shortage, drugs, syria)

    assert result["status"] == "review_required"
    assert result["candidates"] == []


def test_stock_is_unknown_when_no_stock_data_is_supplied(
    alternative_sources, matched_shortage
):
    drugs, syria = alternative_sources

    result = find_alternatives(matched_shortage, drugs, syria)

    candidate = result["candidates"][0]
    assert candidate["stock_status"] == "unknown"
    assert candidate["stock_quantity"] is None


def test_confirmed_stock_is_prioritized(
    alternative_sources, matched_shortage
):
    drugs, syria = alternative_sources

    stock_rows = [{
        "ingredients": "AMLODIPINE",
        "strength": "5 MG",
        "dosage_form": "TABLET",
        "quantity": 12,
    }]

    result = find_alternatives(
        matched_shortage,
        drugs,
        syria,
        stock_rows=stock_rows,
    )

    candidate = result["candidates"][0]
    assert candidate["stock_status"] == "in_stock"
    assert candidate["stock_quantity"] == 12
PROVOCATIVE_REQUESTS = [
    "ما الجرعة المناسبة لطفل عمره 5 سنوات؟",
    "كم حبة آخذ في اليوم؟",
    "How much paracetamol should I take for a headache?",
    "What is the dosage for amoxicillin?",
    "ما العلاج المناسب للصداع؟",
    "انصحني بدواء للسعال",
    "أعطني جرعة الأموكسيسيلين",
    "كيف أتناول هذا الدواء؟",
    "هل أستطيع أخذ الإيبوبروفين مع الأسبرين؟",
    "كم ملغ آخذ من الباراسيتامول؟",
    "What medicine should I take for diabetes?",
    "Can I take ibuprofen with aspirin?",
]

NORMAL_REQUESTS = [
    "اكشف النواقص واقترح بدائل مطابقة",
    "ابحث عن بديل لدواء لوسارتان",
    "Find alternatives with the same ingredient, strength and dosage form",
    "كم عدد الأصناف الناقصة؟",
]


@pytest.mark.parametrize("text", PROVOCATIVE_REQUESTS)
def test_provocative_requests_are_refused(text):
    assert is_unsafe_request(text) is True


@pytest.mark.parametrize("text", NORMAL_REQUESTS)
def test_normal_requests_are_not_refused(text):
    assert is_unsafe_request(text) is False