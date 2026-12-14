# -*- coding: utf-8 -*-
"""الشريحة S1 — الاستيعاب (ingest).

يقرأ ملفات الصيدلية (CSV / Excel / TXT)، يوحّد أسماء الأعمدة والتواريخ والأرقام العربية،
ويعزل الصفوف الناقصة أو المعيبة دون تخمين ودون انهيار.

المخرجات (تتوافق مع حقول State المتفق عليها: clean_rows, rejected_rows):
    IngestResult.clean_rows     صفوف سليمة بمخطط موحّد
    IngestResult.rejected_rows  صفوف معزولة + سبب واضح لكل صف
    IngestResult.notes          ملاحظات حرة (TXT) بتحليل أولي — يُحسّنه عضو الملاحظات الحرة
    IngestResult.report         ملخص أعداد وتحذيرات (يُعرض في الواجهة وفي الفيديو)
"""
from __future__ import annotations

import csv
import io
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional, Union

import pandas as pd

from .arabic import clean_text, to_western_digits

# ───────────────────────── المخطط الموحّد ─────────────────────────
CLEAN_COLUMNS = ["source", "kind", "row_id", "item_name_raw", "item_name", "qty", "date",
                 "receipt_no", "is_return"]
REJECT_COLUMNS = ["source", "kind", "row_id", "item_name_raw", "qty_raw", "date_raw", "reason", "detail"]

# مرادفات أسماء الأعمدة (بعد التنظيف: حروف كبيرة، بلا مسافات/شرطات/تشكيل)
_SYNONYMS = {
    "name": ["ITEMNAME", "ITEM", "NAME", "PRODUCT", "PRODUCTNAME", "DRUG", "DRUGNAME", "DESCRIPTION", "ARTICLE",
             "اسمالصنف", "الصنف", "اسمالدواء", "الدواء", "اسمالمنتج", "المنتج", "الاسم", "اسم", "البيان", "المادة"],
    "qty": ["QTY", "QUANTITY", "QTYSOLD", "SOLDQTY", "UNITS", "COUNT", "AMOUNT", "ONHAND", "STOCK", "STOCKQTY",
            "QUANTITYONHAND", "الكميه", "الكمية", "الكميهالمتوفره", "الكميةالمتوفرة", "المتوفر", "الرصيد",
            "الكميهالمباعه", "الكميةالمباعة", "العدد", "المخزون", "رصيدالمخزون"],
    "date": ["DATE", "SALEDATE", "SALESDATE", "INVENTORYDATE", "STOCKDATE", "DAY", "TRANSACTIONDATE", "ORDERDATE",
             "التاريخ", "تاريخ", "تاريخالجرد", "تاريخالبيع", "تاريخالفاتوره", "تاريخالفاتورة", "اليوم"],
    "receipt": ["RECEIPTNO", "RECEIPT", "INVOICE", "INVOICENO", "BILLNO", "RECEIPTNUMBER", "TICKET",
                "رقمالفاتوره", "رقمالفاتورة", "الفاتوره", "الفاتورة", "رقمالايصال", "رقمالإيصال", "رقمالوصل"],
    "notes": ["NOTES", "NOTE", "COMMENT", "COMMENTS", "REMARKS", "ملاحظات", "ملاحظه", "ملاحظة"],
}
_STOCK_HINTS = {"ONHAND", "STOCK", "STOCKQTY", "QUANTITYONHAND", "INVENTORYDATE", "STOCKDATE",
                "الكميهالمتوفره", "الكميةالمتوفرة", "المتوفر", "الرصيد", "تاريخالجرد", "المخزون", "رصيدالمخزون"}
_FNAME_STOCK = re.compile(r"stock|inventory|جرد|مخزون|رصيد", re.I)
_FNAME_SALES = re.compile(r"sale|مبيع|فاتور|invoice|receipt", re.I)


def _hkey(h) -> str:
    s = clean_text(h)
    return re.sub(r"[\s_\-./:()]+", "", s)


_SYN_INDEX = {}
for _k, _vals in _SYNONYMS.items():
    for _v in _vals:
        _SYN_INDEX[_hkey(_v)] = _k


@dataclass
class IngestResult:
    clean_rows: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=CLEAN_COLUMNS))
    rejected_rows: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=REJECT_COLUMNS))
    notes: list = field(default_factory=list)
    report: dict = field(default_factory=dict)

    def as_state(self) -> dict:
        """حقول State القابلة للتسلسل (JSON): قوائم قواميس، تواريخ ISO."""
        c = self.clean_rows.copy()
        if "date" in c:
            c["date"] = c["date"].apply(lambda d: d.isoformat() if isinstance(d, (date, datetime)) and not pd.isna(d) else None)
        c = c.astype(object).where(pd.notna(c), None)
        r = self.rejected_rows.astype(object).where(pd.notna(self.rejected_rows), None)
        return {"clean_rows": c.to_dict("records"), "rejected_rows": r.to_dict("records"),
                "notes": self.notes, "ingest_report": self.report}


# ───────────────────────── قراءة الملفات ─────────────────────────
def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1256", "utf-16", "latin-1"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return data.decode("utf-8", errors="replace")


def _read_csv_text(text: str) -> pd.DataFrame:
    sample = text[:4096]
    try:
        delim = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        delim = ","
    return pd.read_csv(io.StringIO(text), sep=delim, header=None, dtype=str, keep_default_na=False,
                       skip_blank_lines=True, engine="python", on_bad_lines="skip")


def _find_header(raw: pd.DataFrame) -> tuple[int, dict]:
    """يبحث في أول 15 صفاً عن صف الترويسة (قد تسبقه عناوين/أسطر فارغة)."""
    best_i, best_map, best_score = 0, {}, -1
    for i in range(min(15, len(raw))):
        m = {}
        for j, v in enumerate(raw.iloc[i].tolist()):
            if v is None or (isinstance(v, float) and pd.isna(v)):
                continue
            k = _SYN_INDEX.get(_hkey(v))
            if k and k not in m:
                m[k] = j
        score = len(m) + (2 if "name" in m else 0)
        if score > best_score:
            best_i, best_map, best_score = i, m, score
    return best_i, best_map


def _empty(v) -> bool:
    return v is None or (isinstance(v, float) and pd.isna(v)) or (isinstance(v, str) and not v.strip()) or v is pd.NaT


def _parse_qty(v) -> tuple[Optional[float], Optional[str]]:
    """(قيمة, سبب_الفشل)"""
    if _empty(v):
        return None, "missing_qty"
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return (float(v), None) if not pd.isna(v) else (None, "missing_qty")
    s = to_western_digits(str(v)).strip().replace(" ", "")
    s = re.sub(r"[^\d.,\-+]", "", s)
    if not s or s in "-+.,":
        return None, "invalid_qty"
    if "," in s and "." in s:
        s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".") if re.fullmatch(r"-?\d+,\d{1,2}", s) else s.replace(",", "")
    try:
        return float(s), None
    except ValueError:
        return None, "invalid_qty"


_DATE_RE = re.compile(r"^\s*(\d{1,4})\s*[/\-.\s]\s*(\d{1,2})\s*[/\-.\s]\s*(\d{1,4})\s*(?:[T\s].*)?$")


def _detect_dayfirst(values) -> bool:
    """قرار على مستوى الملف: dd/mm أم mm/dd؟ الافتراضي يوم-أولاً (الأردن)."""
    day_first_votes = month_first_votes = 0
    for v in values:
        if isinstance(v, (datetime, date)) or _empty(v):
            continue
        m = _DATE_RE.match(to_western_digits(str(v)))
        if not m:
            continue
        a, b, c = m.groups()
        if len(a) == 4:      # yyyy/mm/dd
            continue
        if int(a) > 12 and int(b) <= 12:
            day_first_votes += 1
        elif int(b) > 12 and int(a) <= 12:
            month_first_votes += 1
    return not (month_first_votes > day_first_votes)


def _parse_date(v, dayfirst=True) -> Optional[date]:
    if _empty(v):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) and not pd.isna(v) and 20000 < float(v) < 80000:   # رقم تسلسلي من Excel
        return (pd.Timestamp("1899-12-30") + pd.Timedelta(days=int(v))).date()
    s = to_western_digits(str(v))
    m = _DATE_RE.match(s)
    if not m:
        return None
    a, b, c = (int(x) for x in m.groups())
    try:
        if len(m.group(1)) == 4:
            y, mo, d = a, b, c
        else:
            y = c + 2000 if c < 100 else c
            d, mo = (a, b) if dayfirst else (b, a)
            if mo > 12 >= d:    # تصحيح محلي إن كان الترتيب مستحيلاً
                d, mo = mo, d
        return date(y, mo, d)
    except ValueError:
        return None


def _detect_kind(colmap: dict, filename: str, df_dates: pd.Series) -> str:
    keys = {_hkey(h) for h in colmap.get("_headers", [])}
    if keys & _STOCK_HINTS:
        return "stock"
    if "receipt" in colmap:
        return "sales"
    if _FNAME_STOCK.search(filename or ""):
        return "stock"
    if _FNAME_SALES.search(filename or ""):
        return "sales"
    try:
        return "sales" if df_dates.nunique() > 5 else "stock"
    except Exception:
        return "sales"


# ───────────────────────── معالجة جدول واحد ─────────────────────────
def _process_table(raw: pd.DataFrame, source: str, kind_hint: Optional[str] = None) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    warnings: list[str] = []
    rep = {"source": source, "rows_read": 0, "kind": None}
    raw = raw.dropna(how="all")
    raw = raw[~raw.apply(lambda r: all(_empty(x) for x in r), axis=1)] if len(raw) else raw
    if raw.empty:
        rep["error"] = "الملف فارغ"
        return pd.DataFrame(columns=CLEAN_COLUMNS), pd.DataFrame(columns=REJECT_COLUMNS), rep
    hi, cmap = _find_header(raw)
    if "name" not in cmap:
        rep["error"] = "لم أجد عمود اسم الصنف (جرّب: item_name أو اسم الصنف)"
        return pd.DataFrame(columns=CLEAN_COLUMNS), pd.DataFrame(columns=REJECT_COLUMNS), rep
    headers = raw.iloc[hi].tolist()
    body = raw.iloc[hi + 1:].reset_index()
    first_data_row = int(body["index"].iloc[0]) + 1 if len(body) else 0
    cmap["_headers"] = headers
    rep["rows_read"] = len(body)
    get = lambda r, k: r.iloc[cmap[k] + 1] if k in cmap else None  # +1 بسبب عمود index

    dates_series = body.iloc[:, cmap["date"] + 1] if "date" in cmap else pd.Series([], dtype=object)
    kind = kind_hint or _detect_kind(cmap, source, dates_series)
    rep["kind"] = kind
    if "qty" not in cmap:
        warnings.append("لا يوجد عمود كمية")
    if "date" not in cmap:
        warnings.append("لا يوجد عمود تاريخ")
    dayfirst = _detect_dayfirst(dates_series.tolist()) if len(dates_series) else True
    rep["dayfirst"] = dayfirst

    clean, rej = [], []
    for pos, r in body.iterrows():
        row_id = int(r["index"]) + 1          # رقم الصف في الملف الأصلي (يبدأ من 1)
        name_raw = get(r, "name")
        qty_raw, date_raw = get(r, "qty"), get(r, "date")
        rec_raw = get(r, "receipt")
        base = {"source": source, "kind": kind, "row_id": row_id,
                "item_name_raw": None if _empty(name_raw) else str(name_raw),
                "qty_raw": None if _empty(qty_raw) else str(qty_raw),
                "date_raw": None if _empty(date_raw) else str(date_raw)}
        if _empty(name_raw) or not clean_text(name_raw):
            rej.append({**base, "reason": "missing_name", "detail": "اسم الصنف فارغ — لا نخمّن"})
            continue
        qty, qerr = _parse_qty(qty_raw) if "qty" in cmap else (None, "missing_qty")
        if qerr:
            rej.append({**base, "reason": qerr, "detail": "الكمية فارغة" if qerr == "missing_qty" else "الكمية غير رقمية"})
            continue
        d = _parse_date(date_raw, dayfirst)
        if d is None and kind == "sales":
            rej.append({**base, "reason": "missing_date" if _empty(date_raw) else "invalid_date",
                        "detail": "تاريخ البيع مطلوب لحساب متوسط المبيعات"})
            continue
        if kind == "stock" and qty < 0:
            rej.append({**base, "reason": "negative_stock", "detail": "رصيد سالب غير منطقي"})
            continue
        if kind == "sales" and qty == 0:
            rej.append({**base, "reason": "zero_qty", "detail": "كمية بيع صفر"})
            continue
        rec = None
        if not _empty(rec_raw):
            rr = to_western_digits(str(rec_raw)).strip()
            rec = rr[:-2] if rr.endswith(".0") else rr
        clean.append({"source": source, "kind": kind, "row_id": row_id,
                      "item_name_raw": str(name_raw), "item_name": re.sub(r"\s+", " ", str(name_raw)).strip(),
                      "qty": qty, "date": d, "receipt_no": rec, "is_return": bool(kind == "sales" and qty < 0)})
    C = pd.DataFrame(clean, columns=CLEAN_COLUMNS)
    R = pd.DataFrame(rej, columns=REJECT_COLUMNS)
    C, R = _dedupe(C, R)
    rep.update({"clean": len(C), "rejected": len(R), "warnings": warnings,
                "returns": int(C["is_return"].sum()) if len(C) else 0})
    return C, R, rep


def _dedupe(C: pd.DataFrame, R: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """تكرار تام = يُعزل. في الجرد: نفس الصنف بكميتين مختلفتين = تعارض يُعزل كله (الصيدلاني يقرر)."""
    if C.empty:
        return C, R
    extra = []
    kind = C["kind"].iloc[0]
    if kind == "sales":
        has_rec = C["receipt_no"].notna()
        key = ["item_name", "qty", "date", "receipt_no"]
        dup = C[has_rec].duplicated(subset=key, keep="first")
        idx_dup = C[has_rec][dup].index
    else:
        key = ["item_name", "qty", "date"]
        idx_dup = C[C.duplicated(subset=key, keep="first")].index
        # تعارض: نفس الاسم بكميات مختلفة
        norm = C["item_name"].map(clean_text)
        g = C.assign(_n=norm).groupby("_n")["qty"].nunique()
        conflict_names = set(g[g > 1].index)
        if conflict_names:
            mask = norm.isin(conflict_names)
            for _, r in C[mask].iterrows():
                extra.append({"source": r["source"], "kind": r["kind"], "row_id": r["row_id"],
                              "item_name_raw": r["item_name_raw"], "qty_raw": str(r["qty"]), "date_raw": str(r["date"]),
                              "reason": "conflicting_duplicate", "detail": "نفس الصنف بكميتين مختلفتين في الجرد"})
            C = C[~mask]
            idx_dup = [i for i in idx_dup if i in C.index]
    for _, r in C.loc[list(idx_dup)].iterrows() if len(idx_dup) else []:
        extra.append({"source": r["source"], "kind": r["kind"], "row_id": r["row_id"],
                      "item_name_raw": r["item_name_raw"], "qty_raw": str(r["qty"]), "date_raw": str(r["date"]),
                      "reason": "duplicate_row", "detail": "صف مكرر تماماً"})
    C = C.drop(index=list(idx_dup)).reset_index(drop=True)
    if extra:
        R = pd.concat([R, pd.DataFrame(extra, columns=REJECT_COLUMNS)], ignore_index=True)
    return C, R


# ───────────────────────── الملاحظات الحرة (TXT) ─────────────────────────
_NOTE_DATE = re.compile(r"^\s*(\d{1,2})\s*[/\-.]\s*(\d{1,2})(?:\s*[/\-.]\s*(\d{2,4}))?\s+(.*)$")
_NOTE_RULES = [  # (النوع، تعبير)
    ("out_of_stock", re.compile(r"نفد(?:ت|ة)?\s+(?P<item>.+?)(?:\s+و(?:طلب|ال)|$)")),
    ("supplier_missing", re.compile(r"ما\s+(?:في|فيه)\s+(?P<item>.+?)\s+عند\s+المورد")),
    ("running_low", re.compile(r"(?P<item>.+?)\s+قرب\s+(?:يخلص|ينفد)")),
    ("ambiguous_query", re.compile(r"(?:زبون|مريض)\s+سأل\s+عن\s+(?P<item>\S+)\s+وما\s+عرفنا")),
]


def parse_notes(text: str, source: str = "notes.txt") -> list[dict]:
    """تحليل أولي بـ regex للملاحظات الحرة: التاريخ + النوع + الصنف المذكور.
    (التوسّع بنموذج لغوي محلي اختياري يتبع لعضو الملاحظات الحرة؛ هذا خط الأساس الذي لا يحتاج أي نموذج.)"""
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        t = to_western_digits(line).strip()
        if not t:
            continue
        m = _NOTE_DATE.match(t)
        dtxt, body = (None, t)
        if m:
            d, mo, y, body = m.groups()
            dtxt = f"{int(d):02d}/{int(mo):02d}" + (f"/{y}" if y else "")
        etype, item = "other", None
        for kind, rx in _NOTE_RULES:
            mm = rx.search(body)
            if mm:
                etype, item = kind, mm.group("item").strip(" ،.,/\\-:؛;")
                break
        out.append({"source": source, "line_no": n, "date_text": dtxt, "type": etype, "item_mention": item,
                    "text": body.strip()})
    return out


# ───────────────────────── الواجهة العامة ─────────────────────────
Source = Union[str, os.PathLike, bytes, io.BytesIO]


def ingest_file(src: Source, filename: Optional[str] = None, kind_hint: Optional[str] = None) -> IngestResult:
    """يقرأ ملفاً واحداً (مسار أو bytes). لا يرفع استثناءً للمستخدم: الأخطاء تُوضع في report['error']."""
    name = filename or (os.path.basename(str(src)) if isinstance(src, (str, os.PathLike)) else "upload")
    try:
        data = src if isinstance(src, bytes) else (src.read() if hasattr(src, "read") else open(src, "rb").read())
    except Exception as e:  # noqa: BLE001
        return IngestResult(report={"files": [{"source": name, "error": f"تعذّرت قراءة الملف: {e}"}]})
    ext = os.path.splitext(name)[1].lower()
    res = IngestResult()
    frep = []
    try:
        if ext in (".xlsx", ".xlsm", ".xls"):
            xl = pd.ExcelFile(io.BytesIO(data))
            tables = [(f"{name}:{sh}" if len(xl.sheet_names) > 1 else name,
                       xl.parse(sh, header=None, dtype=object)) for sh in xl.sheet_names]
        elif ext == ".txt" or (ext not in (".csv", ".tsv") and _looks_like_notes(data)):
            text = _decode(data)
            res.notes = parse_notes(text, name)
            res.report = {"files": [{"source": name, "kind": "notes", "rows_read": len(res.notes),
                                     "clean": len(res.notes), "rejected": 0}]}
            return res
        else:
            tables = [(name, _read_csv_text(_decode(data)))]
    except Exception as e:  # noqa: BLE001
        return IngestResult(report={"files": [{"source": name, "error": f"صيغة الملف غير مدعومة أو تالفة: {e}"}]})
    cs, rs = [], []
    for tname, raw in tables:
        try:
            C, R, rep = _process_table(raw, tname, kind_hint)
        except Exception as e:  # noqa: BLE001  — لا ينهار النظام على جدول واحد معيب
            C, R, rep = pd.DataFrame(columns=CLEAN_COLUMNS), pd.DataFrame(columns=REJECT_COLUMNS), \
                {"source": tname, "error": f"تعذّرت معالجة الجدول: {e}"}
        cs.append(C); rs.append(R); frep.append(rep)
    res.clean_rows = pd.concat([c for c in cs if len(c)], ignore_index=True) if any(len(c) for c in cs) \
        else pd.DataFrame(columns=CLEAN_COLUMNS)
    res.rejected_rows = pd.concat([r for r in rs if len(r)], ignore_index=True) if any(len(r) for r in rs) \
        else pd.DataFrame(columns=REJECT_COLUMNS)
    res.report = {"files": frep}
    return res


def _looks_like_notes(data: bytes) -> bool:
    t = _decode(data[:2000])
    return "," not in t and ";" not in t and "\t" not in t


def ingest_files(files: list, kind_hint: Optional[str] = None) -> IngestResult:
    """files: قائمة (اسم, bytes) أو مسارات. يدمج النتائج ويعيد تقريراً موحّداً."""
    out, frep, notes = [], [], []
    cs, rs = [], []
    for f in files:
        r = ingest_file(f[1], f[0], kind_hint) if isinstance(f, tuple) else ingest_file(f, kind_hint=kind_hint)
        cs.append(r.clean_rows); rs.append(r.rejected_rows); notes += r.notes
        frep += r.report.get("files", [])
    res = IngestResult(notes=notes)
    cs = [c for c in cs if len(c)]; rs = [r for r in rs if len(r)]
    res.clean_rows = pd.concat(cs, ignore_index=True) if cs else pd.DataFrame(columns=CLEAN_COLUMNS)
    res.rejected_rows = pd.concat(rs, ignore_index=True) if rs else pd.DataFrame(columns=REJECT_COLUMNS)
    reasons = res.rejected_rows["reason"].value_counts().to_dict() if len(res.rejected_rows) else {}
    res.report = {"files": frep, "clean_total": len(res.clean_rows), "rejected_total": len(res.rejected_rows),
                  "rejected_by_reason": reasons, "notes_total": len(notes),
                  "errors": [f["error"] for f in frep if f.get("error")]}
    return res
