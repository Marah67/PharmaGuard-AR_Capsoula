import pandas as pd
import pytest

from alternatives import find_alternatives, load_alternative_sources


DRUG_COLUMNS = [
    "commercial_name_en",
    "commercial_name_ar",
    "scientific_name",
    "ingredients",
    "strength_guess",
    "form_guess",
    "manufacturer",
]
REGISTRY_COLUMNS = ["generic_name", "ingredients"]


def _drug_row(
    name,
    strength="5 MG",
    form="TABLET",
    ingredients="AMLODIPINE",
):
    return {
        "commercial_name_en": name,
        "commercial_name_ar": name,
        "scientific_name": ingredients,
        "ingredients": ingredients,
        "strength_guess": strength,
        "form_guess": form,
        "manufacturer": "Test Manufacturer",
    }


def _registry_row(generic_name="AMLODIPINE", ingredients="AMLODIPINE"):
    return {
        "generic_name": generic_name,
        "ingredients": ingredients,
    }


def _load_sources(tmp_path, drug_rows, registry_rows):
    drug_path = tmp_path / "drugs.csv"
    registry_path = tmp_path / "registry.csv"

    pd.DataFrame(drug_rows, columns=DRUG_COLUMNS).to_csv(drug_path, index=False)
    pd.DataFrame(registry_rows, columns=REGISTRY_COLUMNS).to_csv(
        registry_path,
        index=False,
    )

    return load_alternative_sources(drug_path, registry_path)


def _shortage(**overrides):
    shortage = {
        "original_name": "ORIGINAL AMLODIPINE",
        "matched_commercial_name": "ORIGINAL AMLODIPINE",
        "generic_name": "AMLODIPINE",
        "strength": "5 MG",
        "dosage_form": "TABLET",
        "match_status": "matched",
    }
    shortage.update(overrides)
    return shortage


def test_9_same_ingredient_strength_and_form_is_candidate(tmp_path):
    drug_database, registry = _load_sources(
        tmp_path,
        [
            _drug_row("ORIGINAL AMLODIPINE"),
            _drug_row("ALTERNATIVE AMLODIPINE"),
        ],
        [_registry_row()],
    )

    result = find_alternatives(_shortage(), drug_database, registry)

    assert result["status"] == "candidates_found"
    assert [candidate["commercial_name"] for candidate in result["candidates"]] == [
        "ALTERNATIVE AMLODIPINE"
    ]


def test_10_different_strength_is_not_candidate(tmp_path):
    drug_database, registry = _load_sources(
        tmp_path,
        [
            _drug_row("ORIGINAL AMLODIPINE"),
            _drug_row("AMLODIPINE 10 MG TABLET", strength="10 MG"),
        ],
        [_registry_row()],
    )

    result = find_alternatives(_shortage(), drug_database, registry)

    assert result["status"] == "no_matching_candidate"
    assert result["candidates"] == []


def test_11_different_dosage_form_is_not_candidate(tmp_path):
    drug_database, registry = _load_sources(
        tmp_path,
        [
            _drug_row("ORIGINAL AMLODIPINE"),
            _drug_row("AMLODIPINE 5 MG CAPSULE", form="CAPSULE"),
        ],
        [_registry_row()],
    )

    result = find_alternatives(_shortage(), drug_database, registry)

    assert result["status"] == "no_matching_candidate"
    assert result["candidates"] == []


def test_12_no_registry_evidence_is_rejected(tmp_path):
    drug_database, registry = _load_sources(
        tmp_path,
        [_drug_row("ORIGINAL AMLODIPINE"), _drug_row("ALTERNATIVE AMLODIPINE")],
        [],
    )

    result = find_alternatives(_shortage(), drug_database, registry)

    assert result["status"] == "rejected_no_registry_evidence"
    assert result["candidates"] == []


def test_13_partial_registry_evidence_requires_review(tmp_path):
    drug_database, registry = _load_sources(
        tmp_path,
        [
            _drug_row(
                "ORIGINAL AMLODIPINE + VALSARTAN",
                ingredients="AMLODIPINE + VALSARTAN",
            ),
            _drug_row(
                "ALTERNATIVE AMLODIPINE + VALSARTAN",
                ingredients="AMLODIPINE + VALSARTAN",
            ),
        ],
        [_registry_row()],
    )

    result = find_alternatives(
        _shortage(generic_name="AMLODIPINE + VALSARTAN"),
        drug_database,
        registry,
    )

    assert result["status"] == "review_required"
    assert result["candidates"] == []


@pytest.mark.parametrize("match_status", ["unmatched", "ambiguous", "missing"])
def test_14_unconfirmed_or_ambiguous_name_requires_review(
    tmp_path,
    match_status,
):
    drug_database, registry = _load_sources(
        tmp_path,
        [_drug_row("ORIGINAL AMLODIPINE")],
        [_registry_row()],
    )

    result = find_alternatives(
        _shortage(match_status=match_status),
        drug_database,
        registry,
    )

    assert result["status"] == "review_required"
    assert result["candidates"] == []


def test_cascade_radar_warns_when_candidate_would_drop_below_safety(tmp_path):
    drug_database, registry = _load_sources(
        tmp_path,
        [
            _drug_row("ORIGINAL AMLODIPINE"),
            _drug_row("ALTERNATIVE AMLODIPINE"),
        ],
        [_registry_row()],
    )
    stock_rows = [{
        "commercial_name": "ALTERNATIVE AMLODIPINE",
        "ingredients": "AMLODIPINE",
        "strength": "5 MG",
        "dosage_form": "TABLET",
        "quantity": "10",
    }]

    result = find_alternatives(
        _shortage(
            avg_daily_sales=1,
            threshold_days=14,
            quantity=0,
        ),
        drug_database,
        registry,
        stock_rows=stock_rows,
    )

    radar = result["candidates"][0]["cascade_shortage_radar"]
    assert radar["status"] == "cascade_risk"
    assert radar["required_units_for_safety"] == 14
    assert radar["projected_candidate_quantity"] == 0
    assert radar["warehouse_reorder_suggested"] is True
    assert "طلب المستودع" in radar["warning"]


def test_cascade_radar_is_safe_when_candidate_stays_above_safety(tmp_path):
    drug_database, registry = _load_sources(
        tmp_path,
        [
            _drug_row("ORIGINAL AMLODIPINE"),
            _drug_row("ALTERNATIVE AMLODIPINE"),
        ],
        [_registry_row()],
    )
    stock_rows = [{
        "commercial_name": "ALTERNATIVE AMLODIPINE",
        "ingredients": "AMLODIPINE",
        "strength": "5 MG",
        "dosage_form": "TABLET",
        "quantity": "30",
    }]

    result = find_alternatives(
        _shortage(
            avg_daily_sales=1,
            threshold_days=14,
            quantity=0,
        ),
        drug_database,
        registry,
        stock_rows=stock_rows,
    )

    radar = result["candidates"][0]["cascade_shortage_radar"]
    assert radar["status"] == "safe"
    assert radar["projected_candidate_quantity"] == 16
    assert radar["projected_candidate_coverage_days"] == 16
    assert radar["warehouse_reorder_suggested"] is False
    assert radar["warning"] is None
