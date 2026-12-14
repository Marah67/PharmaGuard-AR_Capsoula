# -*- coding: utf-8 -*-
"""الشريحة S2 — التوحيد (normalize).

يحوّل الاسم التجاري (عربي أو إنجليزي، مع أخطاء إملائية أو بدون تركيز) إلى:
    مادة فعالة + تركيز + شكل صيدلاني + درجة ثقة  (+ مرشحين عند الغموض)

المبادئ (من خطة الفريق):
  * لا تخمين: الاسم الغامض أو الناقص يُرفع للصيدلاني (needs_pharmacist=True) مع قائمة مرشحين.
  * كل نتيجة مبنية على قراءة فعلية لقاعدة الأدوية المصرية المفتوحة (data/egyptian_drugs_clean.csv)،
    ولا توجد نتائج مكتوبة في الكود.

الواجهة العامة:
    normalize_name(raw)            ← قاموس نتيجة واحد
    normalize_many(names)          ← قائمة نتائج (مع مرحلة سياق اختيارية)
    DrugIndex / get_index()        ← فهرس قاعدة الأدوية (يُبنى مرة واحدة)
"""
from __future__ import annotations

import os
import re
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from functools import lru_cache
from typing import Iterable, Optional

import pandas as pd
from rapidfuzz import fuzz, process

from .arabic import clean_text, has_arabic

DEFAULT_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "data", "egyptian_drugs_clean.csv")

# عتبات الثقة
AUTO_ACCEPT = 0.85      # فوقها يُقبل الاسم دون مراجعة
MIN_MATCH = 0.60        # دونها = غير مطابق
FUZZY_CUTOFF_LONG = 88  # أسماء 6 أحرف فأكثر
FUZZY_CUTOFF_SHORT = 90 # أسماء 5 أحرف
PREFIX_MAX_LEN = 4      # اختصار قصير (EGY/DEX/CEF) ← بحث بالبادئة ويُرفع للصيدلاني

# ───────────────────────── التعابير النمطية ─────────────────────────
_AR_UNITS = [
    (r"(?<![\u0600-\u06FF])(?:ملغم|ملجم|ملغرام|ملجرام|ملغ|مجم|مغ)(?![\u0600-\u06FF])", " MG "),
    (r"(?<![\u0600-\u06FF])(?:ميكروغرام|مكغ|مكجم)(?![\u0600-\u06FF])", " MCG "),
    (r"(?<![\u0600-\u06FF])(?:جرام|غرام|جم|غم)(?![\u0600-\u06FF])", " GM "),
    (r"(?<![\u0600-\u06FF])(?:مل|ملل)(?![\u0600-\u06FF])", " ML "),
]
_AR_FORMS = [
    (r"(?<![\u0600-\u06FF])(?:اقراص|قرص|حبوب|حبه)(?![\u0600-\u06FF])", " TABLET "),
    (r"(?<![\u0600-\u06FF])(?:كبسولات|كبسوله|كبسول)(?![\u0600-\u06FF])", " CAPSULE "),
    (r"(?<![\u0600-\u06FF])(?:شراب|معلق|محلول|اكسير)(?![\u0600-\u06FF])", " SYRUP "),
    (r"(?<![\u0600-\u06FF])(?:حقن|حقنه|امبول|امبولات|فيال)(?![\u0600-\u06FF])", " AMP "),
    (r"(?<![\u0600-\u06FF])(?:كريم|مرهم|جل|لوشن)(?![\u0600-\u06FF])", " CREAM "),
    (r"(?<![\u0600-\u06FF])(?:نقط|قطره|قطرات)(?![\u0600-\u06FF])", " DROPS "),
]

_NUM = r"\d+(?:\.\d+)?"
_UNIT = r"(?:MCG|UG|MG|GM|G|IU|%|ML)"
_STRENGTH_RE = re.compile(rf"({_NUM})\s*(?:/\s*({_NUM})\s*)?({_UNIT})(?![A-Z])")
_COMBO_RE = re.compile(rf"({_NUM})\s*/\s*({_NUM})\s*({_UNIT})(?![A-Z])")
_FORM_TOKEN = re.compile(r"^(?:FC|SG|EC|SR|XR|MR|CR|ODT)?(?:TABS?|TABLETS?|CAPS?|CAPSULES?)$")
_QUALIFIERS = {"FC", "SG", "EC", "SR", "XR", "MR", "CR", "ODT"}
_OTHER_FORM_WORDS = {"SYRUP", "SUSP", "SUSPENSION", "ELIXIR", "SOL", "SOLUTION", "AMP", "AMPS", "AMPOULE",
                     "VIAL", "VIALS", "INJ", "INJECTION", "CREAM", "GEL", "OINT", "OINTMENT", "LOTION",
                     "DROPS", "DROP", "SPRAY", "SUPP", "SUPPOSITORIES", "SACHET", "SACHETS", "INHALER",
                     "SHAMPOO", "FOAM", "POWDER", "GRANULES", "SOLUTION"}
_UNIT_WORDS = {"MG", "MCG", "UG", "GM", "G", "ML", "IU", "L", "%"}
_NUMUNIT_TOKEN = re.compile(rf"^{_NUM}(?:/{_NUM})?(?:MCG|UG|MG|GM|G|IU|%|ML)?$")

_FORM_RULES = [  # الترتيب مهم: الأقراص والكبسولات أولاً (INH. CAPS ← كبسولة)
    (re.compile(r"\bTAB|TABLET"), "TABLET"),
    (re.compile(r"\bCAP|CAPSULE"), "CAPSULE"),
    (re.compile(r"\bSYR|\bSUSP|\bELIXIR|\bSOL\b|\bSOLUTION|\bLIQ"), "LIQUID"),
    (re.compile(r"\bAMP|\bVIAL|\bINJ"), "INJECTION"),
    (re.compile(r"\bCREAM|\bGEL\b|\bOINT|\bLOTION|\bFOAM|\bSHAMPOO"), "TOPICAL"),
    (re.compile(r"\bDROP"), "DROPS"),
    (re.compile(r"\bSPRAY"), "SPRAY"),
    (re.compile(r"\bSUPP"), "SUPPOSITORY"),
    (re.compile(r"\bSACHET"), "SACHET"),
    (re.compile(r"\bINHAL"), "INHALER"),
]

_PUNCT_ONLY = re.compile(r"^[\W_]+$")
_GLUED = re.compile(rf"(?<=[A-Z\u0600-\u06FF])(?=\d+(?:\.\d+)?\s*(?:MCG|UG|MG|GM|G|IU|ML|%))")


# ───────────────────────── تحليل الاسم ─────────────────────────
def _form_group(text: str) -> Optional[str]:
    t = clean_text(text)
    if not t:
        return None
    for rx, grp in _FORM_RULES:
        if rx.search(t):
            return grp
    return None


def _unit_value(val: float, unit: str):
    """يحوّل التركيز إلى (قيمة مقيسة، صنف الوحدة) لتسهيل المقارنة: كتلة بالمليغرام، وحدات دولية، نسبة."""
    unit = unit.upper()
    if unit in ("MG",):
        return (round(val, 6), "MASS")
    if unit in ("GM", "G"):
        return (round(val * 1000, 6), "MASS")
    if unit in ("MCG", "UG"):
        return (round(val / 1000, 6), "MASS")
    if unit == "IU":
        return (round(val, 6), "IU")
    if unit == "%":
        return (round(val, 6), "PCT")
    return None


def _apply_ar_words(s: str) -> str:
    for rx, rep in _AR_UNITS + _AR_FORMS:
        s = re.sub(rx, rep, s)
    return s


def split_name(text: str) -> tuple[str, str]:
    """(brand, rest): الاسم التجاري = الكلمات الأولى قبل أول رقم/وحدة/شكل صيدلاني."""
    s = clean_text(text)
    s = _apply_ar_words(s)
    s = s.replace("-", " ").replace("_", " ")
    s = _GLUED.sub(" ", s)            # EPICOTIL20MG ← EPICOTIL 20MG ، H5MG ← H 5MG
    toks = s.split()
    brand, i = [], 0
    for i, tok in enumerate(toks):
        t = re.sub(r"[.,]", "", tok)
        if not t or _PUNCT_ONLY.match(t):
            continue
        parts = [p for p in t.split("/") if p]
        unit_like = bool(brand) and (t in _UNIT_WORDS or (parts and all(p in _UNIT_WORDS for p in parts)))
        if (any(ch.isdigit() for ch in t) or _FORM_TOKEN.match(t) or t in _OTHER_FORM_WORDS
                or unit_like or (t in _QUALIFIERS and brand)):
            rest = " ".join(toks[i:])
            return " ".join(brand), rest
        brand.append(t)
    return " ".join(brand), ""


@dataclass
class Spec:
    strengths: list = field(default_factory=list)   # [(قيمة_مقيسة, صنف)]
    strength_text: Optional[str] = None
    form: Optional[str] = None
    pack: Optional[int] = None
    bare_numbers: list = field(default_factory=list)  # أرقام بلا وحدة (قد تكون تركيزاً أو عدد عبوة)


def parse_spec(rest: str) -> Spec:
    """يستخرج التركيز والشكل وعدد العبوة من ذيل الاسم بـ regex."""
    sp = Spec()
    s = clean_text(_apply_ar_words(clean_text(rest))).replace(",", ".")
    taken = []
    for m in _STRENGTH_RE.finditer(s):
        unit = m.group(3)
        if unit == "ML":      # حجم لا تركيز
            taken.append(m.span())
            continue
        nums = [m.group(1)] + ([m.group(2)] if m.group(2) else [])
        for n in nums:
            uv = _unit_value(float(n), unit)
            if uv:
                sp.strengths.append(uv)
        if sp.strength_text is None:
            sp.strength_text = f"{m.group(1)} {unit}"
        taken.append(m.span())
    for m in _COMBO_RE.finditer(s):  # 90/400MG ← الرقمان تركيزان محتملان
        taken.append(m.span())
        uv = _unit_value(float(m.group(1)), m.group(3))
        if uv and uv not in sp.strengths:
            sp.strengths.append(uv)
    sp.form = _form_group(s)
    m = re.search(r"(\d+)\s*(?:FC|SG|EC|SR|XR|MR|CR|ODT|F\.C|S\.G|[. ])*\s*(?:TAB|CAP|AMP|VIAL|SACHET|SUPP)", s)
    if m and int(m.group(1)) > 0:
        sp.pack = int(m.group(1))
    # أرقام بلا وحدة
    masked = list(s)
    for a, b in taken:
        for k in range(a, b):
            masked[k] = " "
    for m in re.finditer(rf"(?<![\d.]){_NUM}(?![\d.])", "".join(masked)):
        v = float(m.group(0))
        if v > 0:
            sp.bare_numbers.append(v)
    return sp


# ───────────────────────── فهرس قاعدة الأدوية ─────────────────────────
class DrugIndex:
    """فهرس لقاعدة الأدوية المصرية: الاسم التجاري (EN/AR) ← صفوف، مع مواصفات كل صف."""

    def __init__(self, df: pd.DataFrame):
        d = df.reset_index(drop=True).copy()
        self.df = d
        n = len(d)
        self.name_en = d["commercial_name_en"].fillna("").astype(str).tolist()
        self.name_ar = d["commercial_name_ar"].fillna("").astype(str).tolist()
        self.ingredient = [None if pd.isna(x) or not str(x).strip() else clean_text(x) for x in d["ingredients"]]
        self.brand_en, self.brand_ar = [], []
        self.strength, self.form, self.pack = [], [], []
        self.full_en: dict[str, list[int]] = defaultdict(list)
        self.full_ar: dict[str, list[int]] = defaultdict(list)
        self.en_brand_rows: dict[str, list[int]] = defaultdict(list)
        self.ar_brand_rows: dict[str, list[int]] = defaultdict(list)
        for i in range(n):
            be, rest_en = split_name(self.name_en[i])
            ba, _ = split_name(self.name_ar[i]) if self.name_ar[i].strip() else ("", "")
            self.brand_en.append(be)
            self.brand_ar.append(ba)
            sg = d.at[i, "strength_guess"]
            sg_val = None
            if isinstance(sg, str) and sg.strip():
                sp = parse_spec(sg)
                sg_val = sp.strengths[0] if sp.strengths else None
            fm = d.at[i, "form_guess"]
            fg = _form_group(fm) if isinstance(fm, str) else None
            if fg is None:
                fg = parse_spec(rest_en).form
            self.strength.append(sg_val)
            self.form.append(fg)
            self.pack.append(parse_spec(rest_en).pack)
            if be:
                self.en_brand_rows[be].append(i)
            if ba:
                self.ar_brand_rows[ba].append(i)
            self.full_en[self._full_key(self.name_en[i])].append(i)
            if self.name_ar[i].strip():
                self.full_ar[self._full_key(self.name_ar[i])].append(i)
        self.en_brands = list(self.en_brand_rows)
        self.ar_brands = list(self.ar_brand_rows)

    @staticmethod
    def _full_key(s: str) -> str:
        t = _apply_ar_words(clean_text(s)).replace("-", " ")
        return re.sub(r"[^\w%/.]+", " ", t).strip()

    def spec_key(self, i: int) -> tuple:
        return (self.ingredient[i], self.strength[i], self.form[i])

    @classmethod
    def from_csv(cls, path: str = DEFAULT_DB) -> "DrugIndex":
        return cls(pd.read_csv(path, encoding="utf-8-sig"))


_INDEX: Optional[DrugIndex] = None


def get_index(path: Optional[str] = None) -> DrugIndex:
    """يبني الفهرس مرة واحدة ويعيد استخدامه. المسار الافتراضي data/egyptian_drugs_clean.csv"""
    global _INDEX
    if path is not None:
        return DrugIndex.from_csv(path)
    if _INDEX is None:
        _INDEX = DrugIndex.from_csv(DEFAULT_DB)
    return _INDEX


# ───────────────────────── المطابقة ─────────────────────────
_UNIT_LABEL = {"MASS": "MG", "IU": "IU", "PCT": "%"}


def _fmt_spec(ing, st, fm) -> dict:
    strength = None
    if st:
        val, cls = st
        strength = f"{val:g} {_UNIT_LABEL.get(cls, cls)}"
    return {"ingredient": ing, "strength": strength, "form": fm}


def _empty_result(raw, status, reason, **kw) -> dict:
    r = {"raw": raw, "query": "", "lang": None, "status": status, "confidence": 0.0,
         "needs_pharmacist": status != "invalid", "reason": reason,
         "match_name_en": None, "match_name_ar": None, "ingredient": None, "strength": None,
         "form": None, "query_strength": None, "query_form": None, "candidates": []}
    r.update(kw)
    return r


def _retrieve(idx: DrugIndex, brand: str, arabic: bool):
    """يعيد (قائمة (صف, درجة), وضع) حيث وضع ∈ exact|fuzzy|prefix|none"""
    rows_by_brand = idx.ar_brand_rows if arabic else idx.en_brand_rows
    brands = idx.ar_brands if arabic else idx.en_brands
    if brand in rows_by_brand:
        return [(i, 100.0) for i in rows_by_brand[brand]], "exact"
    compact = brand.replace(" ", "")
    if len(compact) <= PREFIX_MAX_LEN:
        hits = [b for b in brands if b.startswith(brand)]
        out = [(i, 60.0) for b in hits for i in rows_by_brand[b]]
        return out, ("prefix" if out else "none")
    # الاسم مبتور (أول كلمتين): يطابق بداية اسم تجاري أطول عند حدّ كلمة
    wp = [b for b in brands if b.startswith(brand + " ")]
    if wp and len(compact) >= 5:
        return [(i, 93.0) for b in wp for i in rows_by_brand[b]], "fuzzy"
    cutoff = FUZZY_CUTOFF_LONG if len(compact) >= 6 else FUZZY_CUTOFF_SHORT
    hits = process.extract(brand, brands, scorer=fuzz.ratio, score_cutoff=cutoff, limit=12)
    if not hits:
        return [], "none"
    best = hits[0][1]
    out = [(i, float(sc)) for b, sc, _ in hits if sc >= best - 3 for i in rows_by_brand[b]]
    return out, "fuzzy"


def normalize_name(raw, index: Optional[DrugIndex] = None, catalog: Optional[set] = None) -> dict:
    """يطابق اسماً تجارياً واحداً.

    catalog: مجموعة مواصفات (مادة, تركيز, شكل) تأكدنا منها سابقاً في الملفات نفسها؛
             تُستخدم فقط لفضّ غموض التركيز، وتُخفَّض ثقة النتيجة وتُعلَّم "بالسياق".
    """
    idx = index or get_index()
    raw_s = "" if raw is None else str(raw)
    q = clean_text(raw_s)
    if not q or _PUNCT_ONLY.match(q):
        return _empty_result(raw_s, "invalid", "empty_name")
    arabic = has_arabic(q)
    brand, rest = split_name(q)
    sp = parse_spec(rest)
    base = dict(raw=raw_s, query=q, lang="ar" if arabic else "en",
                query_strength=sp.strength_text, query_form=sp.form)
    if not brand:
        return _empty_result(raw_s, "unmatched", "no_brand", **{k: v for k, v in base.items() if k != "raw"})

    # 1) تطابق تام للاسم الكامل
    fk = DrugIndex._full_key(q)
    exact_rows = (idx.full_ar if arabic else idx.full_en).get(fk, [])
    if exact_rows:
        specs = {idx.spec_key(i) for i in exact_rows}
        i0 = exact_rows[0]
        status = "matched"
        res = _build(idx, base, i0, status, 1.0, "exact_full_name", exact_rows)
        if len(specs) > 1:   # نفس الاسم لأكثر من مادة/تركيز
            ings = {idx.ingredient[i] for i in exact_rows}
            if len(ings) == 1 and catalog:
                keep = [i for i in exact_rows if idx.spec_key(i) in catalog]
                if len({idx.spec_key(i) for i in keep}) == 1:
                    return _build(idx, base, keep[0], "matched", 0.80, "resolved_by_pharmacy_context", keep)
            reason = "multiple_ingredients" if len(ings) > 1 else "strength_or_form_missing"
            return _ambiguous(idx, base, exact_rows, reason)
        return res

    # 2) استرجاع بالاسم التجاري
    cands, mode = _retrieve(idx, brand, arabic)
    if not cands:
        return _empty_result(raw_s, "unmatched", "brand_not_found",
                             **{k: v for k, v in base.items() if k != "raw"})
    pool = [i for i, _ in cands]
    score = max(s for _, s in cands)
    reasons = []

    # 3) ترشيح بالشكل ثم بالتركيز (ترشيح ناعم: إن أفرغ الكل يُهمل مع خفض الثقة)
    penalty = 1.0
    if sp.form:
        f = [i for i in pool if idx.form[i] == sp.form]
        if f:
            pool = f
        else:
            penalty *= 0.85; reasons.append("form_not_found")
    strength_mismatch = False
    if sp.strengths:
        f = [i for i in pool if idx.strength[i] in sp.strengths]
        if f:
            pool = f
        else:
            strength_mismatch = True
    elif sp.bare_numbers:
        nums = set(sp.bare_numbers)
        f = [i for i in pool if idx.strength[i] and idx.strength[i][0] in nums]   # عدد العبوة لا يفرّق بين البدائل
        if f:
            pool = f

    ings = {idx.ingredient[i] for i in pool}
    specs = {idx.spec_key(i) for i in pool}

    if mode == "prefix":
        # اختصار قصير: لا نخمّن أبداً
        if len(ings) > 1 or None in ings:
            return _ambiguous(idx, base, pool, "short_abbreviation_multiple_drugs")
        return _build(idx, base, pool[0], "matched_low", 0.55, "short_abbreviation", pool, mode)

    if strength_mismatch:
        return _ambiguous(idx, base, pool, "strength_not_found_for_brand")
    if len(ings) > 1 or (None in ings and len(pool) > 1 and len(specs) > 1):
        return _ambiguous(idx, base, pool, "multiple_ingredients")
    if len(specs) > 1:
        # نفس المادة لكن تراكيز/أشكال مختلفة والاسم لا يحدّد أيّها
        if catalog:
            keep = [i for i in pool if idx.spec_key(i) in catalog]
            if len({idx.spec_key(i) for i in keep}) == 1:
                return _build(idx, base, keep[0], "matched", 0.80, "resolved_by_pharmacy_context", keep, mode)
        return _ambiguous(idx, base, pool, "strength_or_form_missing")

    conf = (score / 100.0) * penalty * (0.97 if mode == "fuzzy" else 1.0)
    if None in ings:
        return _build(idx, base, pool[0], "matched_low", min(conf, 0.7), "ingredient_unknown", pool, mode)
    status = "matched" if conf >= AUTO_ACCEPT else ("matched_low" if conf >= MIN_MATCH else "unmatched")
    return _build(idx, base, pool[0], status, conf, ",".join(reasons) or mode, pool, mode)


def _build(idx, base, i0, status, conf, reason, pool, mode=None) -> dict:
    spec = _fmt_spec(*idx.spec_key(i0))
    if status == "matched" and spec["strength"] is None:
        # لا مطابقة تلقائية بلا تركيز: البدائل تحتاج مادة + تركيز + شكل، فيُرفع للصيدلاني
        status, conf = "matched_low", min(conf, 0.7)
        reason = f"{reason},no_strength" if reason else "no_strength"
    r = {**base, "status": status, "confidence": round(conf, 3),
         "needs_pharmacist": status != "matched", "reason": reason,
         "match_name_en": idx.name_en[i0], "match_name_ar": idx.name_ar[i0] or None,
         "candidates": _candidates(idx, pool)}
    r.update(spec)
    return r


def _ambiguous(idx, base, pool, reason) -> dict:
    r = {**base, "status": "ambiguous", "confidence": 0.0, "needs_pharmacist": True, "reason": reason,
         "match_name_en": None, "match_name_ar": None, "ingredient": None, "strength": None, "form": None,
         "candidates": _candidates(idx, pool, limit=8)}
    return r


def _candidates(idx, pool, limit=5) -> list:
    seen, out = set(), []
    for i in pool:
        k = idx.spec_key(i)
        if k in seen:
            continue
        seen.add(k)
        out.append({"name_en": idx.name_en[i], "name_ar": idx.name_ar[i] or None, **_fmt_spec(*k)})
        if len(out) >= limit:
            break
    return out


def normalize_many(names: Iterable, index: Optional[DrugIndex] = None) -> list[dict]:
    """يوحّد قائمة أسماء (مع حذف التكرار داخلياً). يعمل بمرحلتين:
    1) مطابقة كل اسم وحده. 2) إعادة محاولة الأسماء الغامضة بالتركيز فقط مستعيناً بما تأكّدنا منه في المخزون
       نفسه (سياق الصيدلية)؛ فإن بقي أكثر من احتمال يبقى الاسم للصيدلاني."""
    idx = index or get_index()
    names = list(names)
    uniq = list(dict.fromkeys("" if n is None else str(n) for n in names))
    first = {u: normalize_name(u, idx) for u in uniq}
    cat = _catalog_from(first)
    for u, r in list(first.items()):
        if r["status"] == "ambiguous" and r["reason"] == "strength_or_form_missing":
            first[u] = normalize_name(u, idx, catalog=cat)
    return [first["" if n is None else str(n)] for n in names]


def _parse_strength_label(label):
    if not label:
        return None
    sp = parse_spec(label)
    return sp.strengths[0] if sp.strengths else None


def _catalog_from(results: dict) -> set:
    cat = set()
    for r in results.values():
        if r["status"] == "matched":
            cat.add((clean_text(r["ingredient"]) if r["ingredient"] else None,
                     _parse_strength_label(r["strength"]), r["form"]))
    return cat


def result_to_state(r: dict) -> dict:
    """نسخة خفيفة قابلة للتسلسل (JSON) لحقل state['normalized']."""
    return {k: r[k] for k in ("raw", "status", "confidence", "needs_pharmacist", "reason", "ingredient",
                              "strength", "form", "match_name_en", "match_name_ar", "candidates")}
