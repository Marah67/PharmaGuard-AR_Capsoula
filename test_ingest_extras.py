from datetime import date

import pandas as pd

from ingest_extras import (extract_notes, extract_notes_llm, parse_date, parse_number,
                           read_table_safely, split_incomplete, to_western_digits)


def test_digits_and_numbers():
    assert to_western_digits("٠١٢٣٤٥٦٧٨٩") == "0123456789"
    assert parse_number("٤٢") == 42
    assert parse_number("١٬٢٣٤٫٥") == 1234.5
    assert parse_number("12 علبة") == 12
    assert parse_number("غير متوفر") is None
    assert parse_number("") is None and parse_number(None) is None


def test_dates():
    assert parse_date("٠٥/١٢/٢٠٢٦") == date(2026, 12, 5)
    assert parse_date("2026-12-05") == date(2026, 12, 5)
    assert parse_date("5-12-26") == date(2026, 12, 5)
    assert parse_date("31/02/2026") is None
    assert parse_date("كلام") is None
    assert parse_date(46000) is not None


def test_safe_read_never_raises(tmp_path):
    cases = {"empty.csv": b"", "broken.xlsx": b"not an excel", "x.pdf": b"%PDF", "bin.csv": bytes(range(256))}
    for name, content in cases.items():
        (tmp_path / name).write_bytes(content)
        df, warns = read_table_safely(tmp_path / name)
        assert isinstance(df, pd.DataFrame) and warns
    df, warns = read_table_safely(tmp_path / "missing.csv")
    assert df.empty and warns


def test_cp1256_semicolon_and_bad_lines(tmp_path):
    text = "الصنف;الكمية\nاسبرين;5\nباراسيتامول;7;زيادة;زيادة\nفيتامين;9\n"
    (tmp_path / "a.csv").write_bytes(text.encode("cp1256"))
    df, warns = read_table_safely(tmp_path / "a.csv")
    assert list(df.columns) == ["الصنف", "الكمية"]
    assert len(df) == 2 and any("cp1256" in w for w in warns) and any("تالف" in w for w in warns)


def test_split_incomplete():
    df = pd.DataFrame({"name": ["a", "", None, "d"], "qty": ["1", "2", "3", "nan"]})
    clean, bad = split_incomplete(df, ["name", "qty"])
    assert len(clean) == 1 and len(bad) == 3 and bad["reject_reason"].str.startswith("ناقص").all()


def test_extract_notes_regex():
    text = ("- Zefixa المورد تأخر بالتسليم\n- Cefimax وصلت ١٢٠ علبة\n"
            "- شراب قرب الانتهاء باقي ٢٤ علبة\nكلام عادي بلا إشارة\n- Panadex في أكثر من تركيز")
    out = extract_notes(text)
    by_hint = {tuple(o["item_hints"]): o for o in out}
    assert "supplier_delay" in by_hint[("Zefixa",)]["flags"]
    assert by_hint[("Cefimax",)]["quantity"] == 120 and "received" in by_hint[("Cefimax",)]["flags"]
    assert "needs_pharmacist" in by_hint[("Panadex",)]["flags"]
    assert any("near_expiry" in o["flags"] and o["quantity"] == 24 for o in out)
    assert len(out) == 4


def test_llm_falls_back_to_regex_when_ollama_missing():
    out = extract_notes_llm("- Zefixa المورد تأخر بالتسليم", host="http://127.0.0.1:9", timeout=1)
    assert out and out[0]["source"] == "regex"
