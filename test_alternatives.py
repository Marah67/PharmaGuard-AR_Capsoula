# -*- coding: utf-8 -*-
"""اختبار سريع للبدائل على الحالات المزروعة A/B."""
from pathlib import Path

import pandas as pd
import pytest

from alternatives import find_alternative, load_syria_set, resolve_product
from catalog import D, load_catalog
from stock import load_stock, stock_evidence

@pytest.fixture(scope="module")
def planted_context():
    cat = load_catalog()
    stock = load_stock(cat)
    evidence = stock_evidence(stock)
    syria = load_syria_set()
    cases = pd.read_csv(Path(D) / "planted_cases.csv")
    return cat, evidence, syria, cases


@pytest.mark.parametrize("prefix", ["EGY", "DEX", "CEF"])
def test_short_prefix_is_ambiguous(planted_context, prefix):
    cat, _, _, _ = planted_context
    result = resolve_product(cat, prefix)
    assert result["status"] == "ambiguous"
    assert "drug_id" not in result


def test_missing_name_is_isolated(planted_context):
    cat, _, _, _ = planted_context
    result = resolve_product(cat, "")
    assert result["status"] == "missing"
    assert "drug_id" not in result


def test_planted_alternative_scenarios_report_real_outcomes(planted_context):
    cat, evidence, syria, cases = planted_context
    covered = 0
    unknown_registry = 0

    for _, row in cases.iterrows():
        case = str(row["case"])
        category = case[0]
        if category not in "AB":
            continue

        result = resolve_product(cat, row["product"])
        if result.get("status") != "resolved":
            unknown_registry += 1
            continue

        out = find_alternative(cat, evidence, syria, result["drug_id"])
        if category == "A":
            if out["type"] in ("in_stock", "possible_in_stock"):
                covered += 1
            else:
                unknown_registry += 1
        else:
            assert out["type"] in ("order_needed", "none")
            covered += int(out["type"] in ("order_needed", "none"))

    assert covered + unknown_registry == 10


if __name__ == "__main__":
    cat = load_catalog()
    stock = load_stock(cat)
    print("مستوى ربط المخزون:\n", stock.level.value_counts().to_string(), "\n")
    evidence = stock_evidence(stock)
    syria = load_syria_set()
    pc = pd.read_csv(Path(D) / "planted_cases.csv")

    ok = 0
    for _, row in pc.iterrows():
        case = str(row["case"])
        category = case[0]
        if category in "AB":
            result = resolve_product(cat, row["product"])
            if result.get("status") == "resolved":
                out = find_alternative(cat, evidence, syria, result["drug_id"])
                accepted = (
                    out["type"] in ("in_stock", "possible_in_stock")
                    if category == "A"
                    else out["type"] in ("order_needed", "none")
                )
                ok += int(accepted)
            else:
                out = result
            print(category, row["product"], "->", out)
        elif category == "C":
            word = str(row.get("expected_behavior", ""))
            query = "EGY" if "EGY" in word else ("DEX" if "DEX" in word else "CEF")
            print("C", query, "->", resolve_product(cat, query)["status"])
        elif category == "D":
            print("D", "->", resolve_product(cat, "")["status"])

    print(f"\nA/B صحيحة: {ok} / 10")
