import pytest

import db
import generate_data


@pytest.fixture()
def dbpath(tmp_path):
    p = str(tmp_path / "t.db")
    db.init_db(p)
    ref = tmp_path / "ref"
    generate_data.generate(str(ref), seed=3)
    db.load_demo_reference(str(ref), p)
    return p


def test_init_creates_tables(tmp_path):
    p = str(tmp_path / "x.db")
    db.init_db(p)
    with db.connect(p) as c:
        names = {r[0] for r in c.execute("select name from sqlite_master where type='table'")}
    assert {"egypt_drugs", "syria_list", "decisions"} <= names


def test_find_exact_and_arabic(dbpath):
    assert db.find_products("zefixa", path=dbpath)[0]["active_ingredient"] == "cefixime"
    assert db.find_products("زيفيكسا", path=dbpath)


def test_panadex_is_ambiguous(dbpath):
    assert len(db.find_products("Panadex", path=dbpath)) == 3


def test_same_formulation_gives_the_seeded_alternative(dbpath):
    alts = db.same_formulation("cefixime", "400 mg", "capsule", exclude_trade="Zefixa", path=dbpath)
    assert [a["trade_name"] for a in alts] == ["Cefimax"]


def test_rivaroxaban_has_no_alternative_and_not_in_syria(dbpath):
    assert db.same_formulation("rivaroxaban", "20 mg", "tablet", exclude_trade="Rivaxa", path=dbpath) == []
    assert not db.in_syrian_list("rivaroxaban", path=dbpath)
    assert db.in_syrian_list("cefixime", path=dbpath)


def test_log_decision_requires_approver_and_valid_decision(dbpath):
    with pytest.raises(ValueError):
        db.log_decision("A-S001", "approved", "  ", path=dbpath)
    with pytest.raises(ValueError):
        db.log_decision("A-S001", "maybe", "Dr X", path=dbpath)
    rid = db.log_decision("A-S001", "approved", "Dr X", item_name="Zefixa", path=dbpath)
    rows = db.get_decisions(path=dbpath)
    assert rows[0]["id"] == rid and rows[0]["approver"] == "Dr X" and rows[0]["ts_utc"]
