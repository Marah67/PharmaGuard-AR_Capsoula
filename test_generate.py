import json

import pandas as pd

import generate_data
from ingest_extras import read_table_safely, split_incomplete


def test_files_and_size(tmp_path):
    m = generate_data.generate(str(tmp_path), seed=5)
    for f in ["branchA_inventory.csv", "branchB_inventory.xlsx", "sales_6months.csv",
              "notes_branchA.txt", "egypt_reference.csv", "syria_active_ingredients.csv", "manifest.json"]:
        assert (tmp_path / f).exists(), f
    assert 295 <= m["n_inventory_items"] <= 310


def test_deterministic(tmp_path):
    generate_data.generate(str(tmp_path / "a"), seed=9)
    generate_data.generate(str(tmp_path / "b"), seed=9)
    a = (tmp_path / "a" / "branchA_inventory.csv").read_text(encoding="utf-8-sig")
    b = (tmp_path / "b" / "branchA_inventory.csv").read_text(encoding="utf-8-sig")
    assert a == b


def test_four_cases_are_present(tmp_path):
    generate_data.generate(str(tmp_path), seed=5)
    a, _ = read_table_safely(tmp_path / "branchA_inventory.csv")
    b, _ = read_table_safely(tmp_path / "branchB_inventory.xlsx")
    sales, _ = read_table_safely(tmp_path / "sales_6months.csv")
    assert "A-9999" in set(a["رمز الصنف"])                                  # صف ناقص
    clean, rejected = split_incomplete(a, ["رمز الصنف", "اسم الصنف", "الكمية المتوفرة"])
    assert list(rejected["رمز الصنف"]) == ["A-9999"]
    assert "Panadex" in set(b["item_name"])                                   # غامض
    s = sales.copy()
    s["qty_sold"] = pd.to_numeric(s["qty_sold"], errors="coerce")
    rate = s[s["code"] == "A-S001"]["qty_sold"].sum() / 183
    stock = float(a[a["رمز الصنف"] == "A-S001"]["الكمية المتوفرة"].iloc[0])
    assert stock / rate < 3                                                   # Zefixa ناقص فعلاً
    assert "B-S002" in set(b["code"])                                         # بديله بالمخزون


def test_arabic_digits_and_different_schemas(tmp_path):
    generate_data.generate(str(tmp_path), seed=5)
    a, _ = read_table_safely(tmp_path / "branchA_inventory.csv")
    assert any(ch in "٠١٢٣٤٥٦٧٨٩" for v in a["الكمية المتوفرة"] for ch in str(v))
    b, _ = read_table_safely(tmp_path / "branchB_inventory.xlsx")
    assert set(a.columns).isdisjoint(set(b.columns))


def test_manifest_valid_json(tmp_path):
    generate_data.generate(str(tmp_path), seed=5)
    m = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert set(m["cases"]) == {"shortage_with_alt", "shortage_no_alt", "ambiguous_name", "incomplete_row"}
