"""
ingest_extras.py  —  أدوات الإدخال التي يضيفها د على ingest.py (يدمجها أ)

  to_western_digits / parse_number / parse_date   أرقام وتواريخ عربية
  read_table_safely                               قراءة ملف معيب بدون انهيار
  split_incomplete                                عزل الصفوف الناقصة
  extract_notes (regex)                           الملاحظات الحرة، تعمل بدون أي نموذج
  extract_notes_llm (Ollama اختياري)              مع رجوع تلقائي إلى regex
"""
import csv
import io
import json
import re
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

# ---------------------------------------------------------------- الأرقام
_DIGIT_MAP = {ord(a): str(i) for i, a in enumerate("٠١٢٣٤٥٦٧٨٩")}
_DIGIT_MAP.update({ord(a): str(i) for i, a in enumerate("۰۱۲۳۴۵۶۷۸۹")})
_DIGIT_MAP[ord("٫")] = "."   # فاصلة عشرية عربية
_DIGIT_MAP[ord("٬")] = ","   # فاصلة آلاف عربية


def to_western_digits(s):
    return str(s).translate(_DIGIT_MAP)


_BLANKS = {"", "nan", "none", "null", "-", "--", "n/a", "na"}


def is_blank(v):
    return v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip().lower() in _BLANKS


def parse_number(v):
    """'٤٢' ← 42 ، '1,234.5' ← 1234.5 ، '12 علبة' ← 12 ، نص بلا رقم ← None"""
    if is_blank(v):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = to_western_digits(v).replace(",", "")
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    return float(m.group()) if m else None


def parse_date(v, dayfirst=True):
    """يدعم dd/mm/yyyy و yyyy-mm-dd و dd-mm-yy ... وأرقاماً عربية ورقم Excel التسلسلي. يرجع date أو None."""
    if is_blank(v):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) and 30000 < float(v) < 70000:
        return (datetime(1899, 12, 30) + timedelta(days=float(v))).date()
    s = to_western_digits(v).strip()
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[ T].*)?", s)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})(?:[ T].*)?", s)
        if not m:
            return None
        a, b, y = map(int, m.groups())
        d, mo = (a, b) if dayfirst else (b, a)
        if y < 100:
            y += 2000
    try:
        return date(y, mo, d)
    except ValueError:
        return None


# ---------------------------------------------------------------- قراءة آمنة
def _decode(raw: bytes):
    for enc in ("utf-8-sig", "utf-8", "cp1256", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace"), "latin-1"


def _read_text_table(p: Path, warnings):
    text, enc = _decode(p.read_bytes())
    if enc not in ("utf-8-sig", "utf-8"):
        warnings.append(f"ترميز غير معتاد ({enc}) في {p.name}")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return pd.DataFrame()
    delim = max([",", ";", "\t", "|"], key=lambda d: lines[0].count(d))
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=delim) if any(c.strip() for c in r)]
    header = [c.strip() for c in rows[0]]
    n = len(header)
    good, bad = [], 0
    for r in rows[1:]:
        if len(r) > n:       # حقول زائدة ← سطر تالف يُتجاهل ويُبلَّغ عنه
            bad += 1
        else:                # حقول ناقصة ← يُكمَّل بفراغ ويعزله split_incomplete لاحقاً
            good.append(r + [""] * (n - len(r)))
    df = pd.DataFrame(good, columns=header, dtype=str)
    if bad:
        warnings.append(f"تم تجاهل {bad} سطر تالف في {p.name}")
    return df


def read_table_safely(path):
    """يرجع (DataFrame, warnings). لا يرمي استثناء أبداً: الملف المعيب يعطي جدولاً فارغاً + سبب."""
    p = Path(path)
    warnings = []
    if not p.exists():
        return pd.DataFrame(), [f"الملف غير موجود: {p.name}"]
    if p.stat().st_size == 0:
        return pd.DataFrame(), [f"الملف فارغ: {p.name}"]
    ext = p.suffix.lower()
    try:
        if ext in (".xlsx", ".xlsm"):
            df = pd.read_excel(p, dtype=str)
        elif ext in (".csv", ".tsv", ".txt"):
            df = _read_text_table(p, warnings)
        else:
            return pd.DataFrame(), [f"صيغة غير مدعومة ({ext}) في {p.name}"]
    except Exception as e:  # ملف تالف/محمي/ليس بالصيغة المعلنة
        return pd.DataFrame(), [f"تعذر قراءة {p.name} ({type(e).__name__})"]
    df = df.dropna(how="all").copy()
    df.columns = [str(c).strip() for c in df.columns]
    if df.empty:
        warnings.append(f"لا صفوف بيانات في {p.name}")
    return df, warnings


def split_incomplete(df, required):
    """يفصل الصفوف التي ينقصها أي عمود من required. يرجع (clean, rejected) مع عمود reject_reason."""
    if df.empty:
        return df.copy(), df.assign(reject_reason=[])
    missing_cols = [c for c in required if c not in df.columns]
    if missing_cols:
        raise ValueError(f"أعمدة مطلوبة غير موجودة: {missing_cols}")
    blank = df[required].map(is_blank)
    bad_mask = blank.any(axis=1)
    reasons = blank[bad_mask].apply(lambda r: "ناقص: " + "، ".join(c for c in required if r[c]), axis=1)
    rejected = df[bad_mask].copy()
    rejected["reject_reason"] = reasons
    return df[~bad_mask].copy(), rejected


# ---------------------------------------------------------------- الملاحظات الحرة
_FLAG_PATTERNS = {
    "supplier_delay": r"(تأخر|تاخر|تأخير|متأخر).{0,25}(مورد|شحن|توريد|تسليم)|(مورد|شحن|توريد|تسليم).{0,25}(تأخر|تاخر|تأخير|متأخر)",
    "out_of_stock": r"(ناقص|نفد|نفاد|خلص|خالص|مافي|ما في|غير متوفر)",
    "near_expiry": r"(قرب|قريب|قارب).{0,6}(ال)?انتها|قرب الصلاحية",
    "expired": r"(منتهي الصلاحية|انتهت صلاحية|منتهية الصلاحية)",
    "discontinued": r"(موقوف|مسحوب|سحب|توقف التصنيع|انقطع التصنيع)",
    "received": r"(وصل(ت|نا)?|استلمنا|استلام)",
    "needs_pharmacist": r"(لازم|يلزم|بحاجة).{0,20}(الصيدلاني|صيدلاني)|أكثر من تركيز|اكثر من تركيز|غير واضح",
}
_STOP_LATIN = {"mg", "ml", "tab", "tablet", "tablets", "cap", "caps", "capsule", "syrup", "box", "pack"}
_QTY_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(علبة|علب|حبة|حبات|شريط|اشرطة|أشرطة|عبوة|عبوات|باكيت|pack|box)?")


def extract_notes(text):
    """regex فقط، بلا نموذج. يرجع قائمة {line_no, text, flags, quantity, unit, item_hints, source}.
    لا يرجع إلا الأسطر التي فيها إشارة واضحة. لا تفسير طبي ولا نصائح."""
    out = []
    for i, raw in enumerate(str(text).splitlines(), start=1):
        line = raw.strip().lstrip("-•*").strip()
        if not line:
            continue
        norm = to_western_digits(line)
        flags = [name for name, pat in _FLAG_PATTERNS.items() if re.search(pat, norm)]
        if not flags:
            continue
        qty, unit = None, None
        m = _QTY_RE.search(norm)
        if m:
            qty, unit = float(m.group(1)), m.group(2)
        hints = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}", norm) if w.lower() not in _STOP_LATIN]
        out.append({"line_no": i, "text": line, "flags": flags, "quantity": qty,
                    "unit": unit, "item_hints": hints, "source": "regex"})
    return out


def extract_notes_llm(text, model="qwen2.5:3b", host="http://localhost:11434", timeout=25):
    """Ollama اختياري. أي فشل (غير مثبّت، بطيء، ناتج غير صالح) ← رجوع صامت إلى extract_notes."""
    prompt = (
        "استخرج من ملاحظات الصيدلية التالية فقط الحقائق المخزنية. أعد JSON فقط: قائمة كائنات بالمفاتيح "
        "item_hint, flags, quantity. flags من: supplier_delay,out_of_stock,near_expiry,expired,"
        "discontinued,received,needs_pharmacist. لا تقدم أي نصيحة علاجية ولا جرعات.\n\n" + str(text)
    )
    body = json.dumps({"model": model, "prompt": prompt, "stream": False, "format": "json"}).encode()
    try:
        req = urllib.request.Request(f"{host}/api/generate", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            payload = json.loads(json.loads(r.read())["response"])
        items = payload if isinstance(payload, list) else payload.get("items", [])
        allowed = set(_FLAG_PATTERNS)
        clean = []
        for it in items:
            flags = [f for f in it.get("flags", []) if f in allowed]
            if flags:
                clean.append({"line_no": None, "text": "", "flags": flags,
                              "quantity": parse_number(it.get("quantity")),
                              "unit": None, "item_hints": [str(it.get("item_hint", ""))],
                              "source": "llm"})
        if clean:
            return clean
    except Exception:
        pass
    return extract_notes(text)
