"""
db.py  —  طبقة SQLite (العضو د)

الجداول:
  egypt_drugs   قاعدة الأدوية المصرية المفتوحة (اسم تجاري ← مادة فعالة + تركيز + شكل)
  syria_list    اللائحة السورية (مادة فعالة فقط، بلا تركيز أو شكل تقريباً)
  decisions     سجل القرارات (القرار، الوقت، اسم الموافق)

ملاحظة: أي تغيير في أسماء الجداول أو الأعمدة يحتاج اتفاق الأربعة.
"""
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

DB_PATH = os.environ.get("PHARMA_DB", "pharmaguard.db")
VALID_DECISIONS = {"approved", "rejected", "edited"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS egypt_drugs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_name      TEXT NOT NULL,
    trade_name_ar   TEXT,
    active_ingredient TEXT NOT NULL,
    strength        TEXT,
    dosage_form     TEXT,
    company         TEXT
);
CREATE INDEX IF NOT EXISTS idx_egypt_trade   ON egypt_drugs(trade_name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_egypt_active  ON egypt_drugs(active_ingredient COLLATE NOCASE);

CREATE TABLE IF NOT EXISTS syria_list (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    active_ingredient TEXT NOT NULL UNIQUE COLLATE NOCASE,
    active_ingredient_ar TEXT
);

CREATE TABLE IF NOT EXISTS decisions (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    item_code TEXT,
    item_name TEXT,
    decision  TEXT NOT NULL CHECK (decision IN ('approved','rejected','edited')),
    approver  TEXT NOT NULL,
    ts_utc    TEXT NOT NULL,
    details   TEXT
);
CREATE TABLE IF NOT EXISTS manual_entries (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    item_name          TEXT NOT NULL,
    item_code          TEXT,
    active_ingredient  TEXT,
    strength           TEXT,
    dosage_form        TEXT,
    quantity           REAL,
    sales_quantity     REAL,
    branch             TEXT,
    inventory_date     TEXT,
    confidence         TEXT NOT NULL CHECK (confidence IN ('confirmed','estimated','unknown')),
    ts_utc             TEXT NOT NULL,
    details            TEXT,
    updated_at         TEXT,
    review_status      TEXT NOT NULL DEFAULT 'pending' CHECK (review_status IN ('pending','approved','rejected','needs_correction')),
    reviewed_by        TEXT,
    reviewed_at        TEXT,
    review_note        TEXT
);
"""


@contextmanager
def connect(path=None):
    conn = sqlite3.connect(path or DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(path=None):
    with connect(path) as c:
        c.executescript(SCHEMA)
        columns = {r[1] for r in c.execute("PRAGMA table_info(manual_entries)").fetchall()}
        if "updated_at" not in columns:
            c.execute("ALTER TABLE manual_entries ADD COLUMN updated_at TEXT")
        if "review_status" not in columns:
            c.execute("ALTER TABLE manual_entries ADD COLUMN review_status TEXT NOT NULL DEFAULT 'pending'")
        if "reviewed_by" not in columns:
            c.execute("ALTER TABLE manual_entries ADD COLUMN reviewed_by TEXT")
        if "reviewed_at" not in columns:
            c.execute("ALTER TABLE manual_entries ADD COLUMN reviewed_at TEXT")
        if "review_note" not in columns:
            c.execute("ALTER TABLE manual_entries ADD COLUMN review_note TEXT")


def _norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


# ---------------------------------------------------------------- تحميل المراجع
_EGYPT_ALIASES = {
    "trade_name": ["trade_name", "tradename", "trade name", "name", "product", "brand", "الاسم التجاري"],
    "trade_name_ar": ["trade_name_ar", "name_ar", "arabic", "الاسم العربي"],
    "active_ingredient": ["active_ingredient", "active", "activeingredient", "generic", "generic_name", "المادة الفعالة"],
    "strength": ["strength", "concentration", "التركيز"],
    "dosage_form": ["dosage_form", "form", "pharmaceutical_form", "الشكل"],
    "company": ["company", "manufacturer", "الشركة"],
}


def _pick(row_keys, aliases):
    lowered = {k.lower().strip(): k for k in row_keys}
    for a in aliases:
        if a.lower() in lowered:
            return lowered[a.lower()]
    return None


def load_egypt_csv(csv_path, path=None, encoding="utf-8-sig"):
    """يحمّل CSV المصري المفتوح مع مرونة بأسماء الأعمدة. يرجع عدد الصفوف المحمّلة."""
    import pandas as pd
    df = pd.read_csv(csv_path, dtype=str, encoding=encoding).fillna("")
    cols = {k: _pick(df.columns, v) for k, v in _EGYPT_ALIASES.items()}
    if not cols["trade_name"] or not cols["active_ingredient"]:
        raise ValueError(f"أعمدة الاسم التجاري/المادة الفعالة غير موجودة. الأعمدة: {list(df.columns)}")
    rows = []
    for _, r in df.iterrows():
        name = r[cols["trade_name"]].strip()
        active = r[cols["active_ingredient"]].strip()
        if not name or not active:
            continue
        rows.append((
            name,
            r[cols["trade_name_ar"]].strip() if cols["trade_name_ar"] else None,
            active,
            r[cols["strength"]].strip() if cols["strength"] else None,
            r[cols["dosage_form"]].strip() if cols["dosage_form"] else None,
            r[cols["company"]].strip() if cols["company"] else None,
        ))
    with connect(path) as c:
        c.executemany(
            "INSERT INTO egypt_drugs(trade_name,trade_name_ar,active_ingredient,strength,dosage_form,company) "
            "VALUES (?,?,?,?,?,?)", rows)
    return len(rows)


def load_syria_list(ingredients, path=None):
    """ingredients: قائمة نصوص أو (en, ar). يتجاهل المكرر. يرجع عدد المضاف."""
    added = 0
    with connect(path) as c:
        for item in ingredients:
            en, ar = (item if isinstance(item, (tuple, list)) else (item, None))
            en = _norm(en)
            if not en:
                continue
            cur = c.execute(
                "INSERT OR IGNORE INTO syria_list(active_ingredient, active_ingredient_ar) VALUES (?,?)",
                (en, ar))
            added += cur.rowcount
    return added


def load_syria_csv(csv_path, path=None, encoding="utf-8-sig"):
    import pandas as pd
    df = pd.read_csv(csv_path, dtype=str, encoding=encoding).fillna("")
    col = _pick(df.columns, ["active_ingredient", "active", "المادة الفعالة"])
    col_ar = _pick(df.columns, ["active_ingredient_ar", "arabic", "المادة_عربي"])
    if not col:
        raise ValueError(f"عمود المادة الفعالة غير موجود. الأعمدة: {list(df.columns)}")
    items = [(r[col], r[col_ar] if col_ar else None) for _, r in df.iterrows()]
    return load_syria_list(items, path)


def load_demo_reference(ref_dir, path=None):
    """يحمّل المرجع الاصطناعي الذي ينتجه generate_data.py (لتشغيل النظام بدون تنزيل)."""
    n1 = load_egypt_csv(os.path.join(ref_dir, "egypt_reference.csv"), path)
    n2 = load_syria_csv(os.path.join(ref_dir, "syria_active_ingredients.csv"), path)
    return n1, n2


# ---------------------------------------------------------------- استعلامات
def find_products(name_query, limit=20, path=None):
    """بحث بالاسم التجاري (إنجليزي أو عربي). تطابق تام أولاً ثم جزئي."""
    q = _norm(name_query)
    if not q:
        return []
    with connect(path) as c:
        exact = c.execute(
            "SELECT * FROM egypt_drugs WHERE lower(trade_name)=? OR lower(trade_name_ar)=? LIMIT ?",
            (q, q, limit)).fetchall()
        if exact:
            return [dict(r) for r in exact]
        like = c.execute(
            "SELECT * FROM egypt_drugs WHERE lower(trade_name) LIKE ? OR lower(trade_name_ar) LIKE ? LIMIT ?",
            (f"%{q}%", f"%{q}%", limit)).fetchall()
        return [dict(r) for r in like]


def same_formulation(active, strength, form, exclude_trade=None, path=None):
    """منتجات بنفس المادة والتركيز والشكل (مرشحو البدائل)."""
    with connect(path) as c:
        rows = c.execute(
            "SELECT * FROM egypt_drugs WHERE lower(active_ingredient)=? "
            "AND lower(coalesce(strength,''))=? AND lower(coalesce(dosage_form,''))=?",
            (_norm(active), _norm(strength), _norm(form))).fetchall()
    ex = _norm(exclude_trade)
    return [dict(r) for r in rows if _norm(r["trade_name"]) != ex]


def in_syrian_list(active, path=None):
    """التحقق على المادة الفعالة فقط (اللائحة السورية بلا تراكيز/أشكال)."""
    with connect(path) as c:
        row = c.execute("SELECT 1 FROM syria_list WHERE active_ingredient=?", (_norm(active),)).fetchone()
    return row is not None


# ---------------------------------------------------------------- إدخالات الصيدلي
VALID_CONFIDENCE = {"confirmed", "estimated", "unknown"}


def log_manual_entry(
    item_name,
    item_code=None,
    active_ingredient=None,
    strength=None,
    dosage_form=None,
    quantity=None,
    sales_quantity=None,
    branch=None,
    inventory_date=None,
    confidence="unknown",
    details=None,
    path=None,
    ts=None,
):
    """يحفظ إدخالاً يدويةً مع تصنيف وضوح البيانات."""
    item_name = str(item_name or "").strip()
    if not item_name:
        raise ValueError("اسم الدواء إلزامي")
    if confidence not in VALID_CONFIDENCE:
        raise ValueError(f"ثقة غير صالحة: {confidence!r}")

    ts = ts or datetime.now(timezone.utc).isoformat(timespec="seconds")
    with connect(path) as c:
        cur = c.execute(
            """
            INSERT INTO manual_entries(
                item_name,item_code,active_ingredient,strength,dosage_form,
                quantity,sales_quantity,branch,inventory_date,confidence,ts_utc,details,
                updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                item_name,
                str(item_code or "").strip() or None,
                str(active_ingredient or "").strip() or None,
                str(strength or "").strip() or None,
                str(dosage_form or "").strip() or None,
                quantity,
                sales_quantity,
                str(branch or "").strip() or None,
                inventory_date,
                confidence,
                ts,
                details,
                ts,
            ),
        )
        return cur.lastrowid


def get_manual_entries(limit=100, path=None):
    with connect(path) as c:
        rows = c.execute(
            "SELECT * FROM manual_entries ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


VALID_REVIEW_STATUS = {"approved", "rejected", "needs_correction"}


def get_manual_review_queue(status="pending", limit=100, path=None):
    """Return manual entries awaiting review or a specific review status."""
    with connect(path) as c:
        rows = c.execute(
            """
            SELECT * FROM manual_entries
            WHERE coalesce(review_status, 'pending')=?
            ORDER BY id DESC LIMIT ?
            """,
            (status, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def review_manual_entry(entry_id, decision, reviewer, note=None, path=None, ts=None):
    """A pharmacist explicitly approves, rejects, or requests correction."""
    decision = str(decision or "").strip().lower()
    reviewer = str(reviewer or "").strip()
    if decision not in VALID_REVIEW_STATUS:
        raise ValueError("قرار المراجعة غير صالح")
    if not reviewer:
        raise ValueError("اسم المراجع إلزامي")
    ts = ts or datetime.now(timezone.utc).isoformat(timespec="seconds")
    with connect(path) as c:
        cur = c.execute(
            """
            UPDATE manual_entries
            SET review_status=?, reviewed_by=?, reviewed_at=?, review_note=?,
                updated_at=?
            WHERE id=?
            """,
            (decision, reviewer, ts, str(note or "").strip() or None, ts, entry_id),
        )
        if cur.rowcount != 1:
            raise ValueError("الإدخال غير موجود")
        return entry_id


def find_manual_duplicate(item_name, item_code=None, branch=None, inventory_date=None, path=None):
    """Find a likely duplicate before inserting a manual inventory entry."""
    item_name = str(item_name or "").strip()
    item_code = str(item_code or "").strip()
    branch = str(branch or "").strip()

    with connect(path) as c:
        if item_code:
            row = c.execute(
                """
                SELECT * FROM manual_entries
                WHERE lower(trim(coalesce(item_code,'')))=lower(trim(?))
                ORDER BY id DESC LIMIT 1
                """,
                (item_code,),
            ).fetchone()
            if row:
                return dict(row)

        if not item_name:
            return None

        row = c.execute(
            """
            SELECT * FROM manual_entries
            WHERE lower(trim(item_name))=lower(trim(?))
              AND lower(trim(coalesce(branch,'')))=lower(trim(?))
              AND coalesce(inventory_date,'')=coalesce(?, '')
            ORDER BY id DESC LIMIT 1
            """,
            (item_name, branch, inventory_date),
        ).fetchone()
        return dict(row) if row else None


def update_manual_entry(entry_id, quantity=None, sales_quantity=None, confidence="unknown",
                        details=None, path=None, ts=None):
    """Update an existing manual entry instead of inserting a duplicate."""
    ts = ts or datetime.now(timezone.utc).isoformat(timespec="seconds")
    if confidence not in VALID_CONFIDENCE:
        raise ValueError(f"ثقة غير صالحة: {confidence!r}")
    with connect(path) as c:
        cur = c.execute(
            """
            UPDATE manual_entries
            SET quantity=?, sales_quantity=?, confidence=?, details=?,
                updated_at=?,
                review_status='pending', reviewed_by=NULL, reviewed_at=NULL, review_note=NULL
            WHERE id=?
            """,
            (quantity, sales_quantity, confidence, details, ts, entry_id),
        )
        if cur.rowcount != 1:
            raise ValueError("الإدخال السابق غير موجود")
        return entry_id


# ---------------------------------------------------------------- سجل القرارات
def log_decision(item_code, decision, approver, item_name=None, details=None, path=None, ts=None):
    """يسجّل القرار. الموافق إلزامي (المطلوب: القرار + الوقت + اسم الموافق)."""
    if decision not in VALID_DECISIONS:
        raise ValueError(f"قرار غير صالح: {decision!r}. المسموح: {sorted(VALID_DECISIONS)}")
    if not str(approver or "").strip():
        raise ValueError("اسم الموافق إلزامي")
    ts = ts or datetime.now(timezone.utc).isoformat(timespec="seconds")
    with connect(path) as c:
        cur = c.execute(
            "INSERT INTO decisions(item_code,item_name,decision,approver,ts_utc,details) VALUES (?,?,?,?,?,?)",
            (item_code, item_name, decision, approver.strip(), ts, details))
        return cur.lastrowid


def get_decisions(limit=100, path=None):
    with connect(path) as c:
        rows = c.execute("SELECT * FROM decisions ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


if __name__ == "__main__":
    init_db()
    print(f"تم إنشاء {DB_PATH}")
