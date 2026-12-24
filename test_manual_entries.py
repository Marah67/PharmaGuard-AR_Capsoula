from pathlib import Path

import db
from ingest import ingest_node
from normalize import _load_database, normalize_one
from manual_entry import FORM_OPTIONS, build_manual_entry, missing_manual_fields


def test_unreviewed_manual_entry_is_queued_before_review(tmp_path):
    path = str(tmp_path / "manual.db")
    db.init_db(path)
    row_id = db.log_manual_entry(
        item_name="باراسيتامول",
        item_code="PARA-1",
        quantity=10,
        path=path,
    )

    queue = db.get_manual_review_queue(status="pending", path=path)
    assert len(queue) == 1
    assert queue[0]["id"] == row_id
    assert queue[0]["review_status"] == "pending"


def test_manual_entry_requires_named_reviewer_before_approval(tmp_path):
    path = str(tmp_path / "manual.db")
    db.init_db(path)
    row_id = db.log_manual_entry(item_name="باراسيتامول", path=path)

    try:
        db.review_manual_entry(row_id, "approved", "  ", path=path)
        assert False
    except ValueError:
        pass

    db.review_manual_entry(row_id, "approved", "د. رامي", "تم التأكد", path=path)
    approved = db.get_manual_entries(path=path)[0]
    assert approved["review_status"] == "approved"
    assert approved["reviewed_by"] == "د. رامي"
    assert approved["reviewed_at"]


def test_rejected_manual_entry_is_not_pending(tmp_path):
    path = str(tmp_path / "manual.db")
    db.init_db(path)
    row_id = db.log_manual_entry(item_name="دوا اسمه احمد", path=path)

    db.review_manual_entry(row_id, "rejected", "د. رامي", "اسم غير دوائي", path=path)
    assert db.get_manual_review_queue(status="pending", path=path) == []


def test_manual_entry_helper_never_invents_missing_values():
    entry = build_manual_entry(
        item_name="دواء بسيط",
        confidence="unknown",
        quantity=None,
        sales_quantity=None,
        dosage_form=None,
    )

    assert entry["quantity"] is None
    assert entry["sales_quantity"] is None
    assert entry["dosage_form"] is None
    assert "الكمية" in missing_manual_fields(entry)
    assert "الشكل الدوائي" in missing_manual_fields(entry)


def test_manual_entry_helper_maps_common_forms_and_validates_name():
    assert FORM_OPTIONS["أقراص / TABLET"] == "TABLET"
    assert FORM_OPTIONS["كبسولات / CAPSULE"] == "CAPSULE"
    assert FORM_OPTIONS["غير معروف"] is None

    entry = build_manual_entry(
        item_name="دواء تجريبي",
        dosage_form=FORM_OPTIONS["أقراص / TABLET"],
        quantity=0.0,
        confidence="confirmed",
    )
    assert entry["dosage_form"] == "TABLET"
    assert entry["quantity"] == 0.0

    try:
        build_manual_entry(item_name=" ")
        assert False
    except ValueError:
        pass


def test_manual_entry_saved_and_retrieved(tmp_path):
    path = str(tmp_path / "manual.db")
    db.init_db(path)

    row_id = db.log_manual_entry(
        item_name="دواء تجريبي",
        item_code="TEST-1",
        active_ingredient="AMLODIPINE",
        strength="5 MG",
        dosage_form="TABLET",
        quantity=12,
        sales_quantity=3,
        branch="فرع أ",
        inventory_date="2026-12-12",
        confidence="confirmed",
        path=path,
    )

    rows = db.get_manual_entries(path=path)
    assert rows[0]["id"] == row_id
    assert rows[0]["item_name"] == "دواء تجريبي"
    assert rows[0]["confidence"] == "confirmed"


def test_barcode_duplicate_is_found_and_existing_entry_can_be_updated(tmp_path):
    path = str(tmp_path / "manual.db")
    db.init_db(path)

    row_id = db.log_manual_entry(
        item_name="دواء الباركود",
        item_code="6291234567890",
        quantity=5,
        sales_quantity=2,
        confidence="confirmed",
        path=path,
    )

    duplicate = db.find_manual_duplicate(
        item_name="اسم مختلف",
        item_code="6291234567890",
        path=path,
    )
    assert duplicate["id"] == row_id

    db.update_manual_entry(
        entry_id=row_id,
        quantity=9,
        sales_quantity=4,
        confidence="confirmed",
        details="updated",
        path=path,
    )
    updated = db.get_manual_entries(path=path)[0]
    assert updated["quantity"] == 9
    assert updated["sales_quantity"] == 4


def test_duplicate_by_name_branch_and_date(tmp_path):
    path = str(tmp_path / "manual.db")
    db.init_db(path)

    row_id = db.log_manual_entry(
        item_name="باراسيتامول",
        branch="فرع دمشق",
        inventory_date="2026-12-12",
        quantity=10,
        path=path,
    )

    duplicate = db.find_manual_duplicate(
        item_name="باراسيتامول",
        branch="فرع دمشق",
        inventory_date="2026-12-12",
        path=path,
    )
    assert duplicate["id"] == row_id


def test_manual_entry_requires_name_and_valid_confidence(tmp_path):
    path = str(tmp_path / "manual.db")
    db.init_db(path)

    try:
        db.log_manual_entry(item_name="  ", path=path)
        assert False, "اسم فارغ يجب أن يرفض"
    except ValueError:
        pass

    try:
        db.log_manual_entry(item_name="دواء", confidence="maybe", path=path)
        assert False, "ثقة غير صالحة يجب أن ترفض"
    except ValueError:
        pass


def test_ingest_merges_manual_inventory_and_sales(tmp_path):
    state = {
        "manual_inventory_rows": [{
            "item_name": "دواء يدوي",
            "item_code": "M-1",
            "quantity": 7,
            "inventory_date": "2026-12-12",
            "active_ingredient": "AMLODIPINE",
            "strength": "5 MG",
            "dosage_form": "TABLET",
            "data_confidence": "confirmed",
            "branch": "فرع أ",
        }],
        "manual_sales_rows": [{
            "code": "M-1",
            "qty_sold": 2,
            "date": "2026-12-12",
            "branch": "فرع أ",
        }],
    }

    result = ingest_node(state)
    assert len(result["clean_rows"]) == 1
    assert len(result["sales_rows"]) == 1
    assert result["clean_rows"][0]["source_file"] == "manual_entry"
    assert result["clean_rows"][0]["quantity"] == 7


def test_confirmed_alone_is_not_proof_of_identity():
    drug_db = _load_database("data/egyptian_drugs_clean.csv")
    result = normalize_one({
        "item_name": "اسم غير معروف",
        "active_ingredient": "AMLODIPINE",
        "strength": "5 MG",
        "dosage_form": "TABLET",
        "data_confidence": "confirmed",
    }, drug_db)

    assert result["match_status"] == "review_required"
    assert result["needs_pharmacist"] is True


def test_confirmed_entry_verified_by_database_is_matched():
    drug_db = _load_database("data/egyptian_drugs_clean.csv")
    result = normalize_one({
        "item_name": "BRUFEN",
        "active_ingredient": "IBUPROFEN",
        "strength": "400 MG",
        "dosage_form": "TABLET",
        "data_confidence": "confirmed",
    }, drug_db)

    assert result["match_status"] == "matched"
    assert result["matched_commercial_name"].startswith("BRUFEN 400")


def test_estimated_manual_identity_requires_review():
    drug_db = _load_database("data/egyptian_drugs_clean.csv")
    result = normalize_one({
        "item_name": "اسم غير معروف",
        "active_ingredient": "AMLODIPINE",
        "strength": "5 MG",
        "dosage_form": "TABLET",
        "data_confidence": "estimated",
    }, drug_db)

    assert result["match_status"] == "review_required"
    assert result["needs_pharmacist"] is True
