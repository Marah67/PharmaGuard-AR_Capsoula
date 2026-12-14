"""
generate_data.py  —  بيانات اصطناعية بالكامل (العضو د)

كل الأسماء التجارية مُختلقة من مقاطع عشوائية، والكميات والمبيعات عشوائية. لا بيانات شخصية
ولا اسم صيدلية. المواد الفعالة أسماء عامة معروفة فقط.

المخرجات (في --out):
  branchA_inventory.csv      أعمدة عربية، أرقام وتواريخ عربية (dd/mm/yyyy) وفيه صف ناقص
  branchB_inventory.xlsx     أعمدة إنجليزية، تواريخ ISO
  sales_6months.csv          مبيعات يومية لـ6 أشهر (1/6/2026 – 30/11/2026)، فيها قيم فارغة قليلة
  notes_branchA.txt          ملاحظات حرة بالعربية
  egypt_reference.csv        مرجع تجاري اصطناعي بشكل القاعدة المصرية (للتشغيل بدون تنزيل)
  syria_active_ingredients.csv  لائحة سورية اصطناعية: مادة فعالة فقط
  manifest.json              الحالات الأربع المزروعة والنتيجة المتوقعة (تستخدمها الاختبارات)

الحالات الأربع:
  1 shortage_with_alt   Zefixa ناقص (فرع أ) وبديله المطابق Cefimax متوفر (فرع ب)
  2 shortage_no_alt     Rivaxa ناقص ولا بديل مطابق له أبداً
  3 ambiguous_name      "Panadex" بلا تركيز ولا شكل (له 3 تراكيز/أشكال) ← يُرفع للصيدلاني
  4 incomplete_row      صف بلا اسم ولا كمية ← يُعزل
(+ 3 أصناف أسماؤها غير موجودة بالمرجع لاختبار الثقة المنخفضة)
"""
import argparse
import json
import os
import random
import re
from datetime import date, timedelta

import numpy as np
import pandas as pd

AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def to_ar(s):
    return str(s).translate(AR_DIGITS)


SYL_A = [("Va", "فا"), ("Ze", "زي"), ("Lo", "لو"), ("Mi", "مي"), ("Ra", "را"), ("Do", "دو"),
         ("Ke", "كي"), ("Sa", "سا"), ("Nu", "نو"), ("Fi", "في"), ("Ta", "تا"), ("Be", "بي"),
         ("Xo", "زو"), ("Pa", "با"), ("Qu", "كو"), ("Ha", "ها"), ("Jo", "جو"), ("Re", "ري"),
         ("Ni", "ني"), ("Su", "سو"), ("Ti", "تي"), ("Ga", "جا"), ("Ma", "ما"), ("Ly", "لي")]
SYL_B = [("lorin", "لورين"), ("medix", "ميديكس"), ("vita", "فيتا"), ("pharm", "فارم"),
         ("cora", "كورا"), ("zol", "زول"), ("tran", "ترين"), ("nex", "نكس"), ("lyn", "لين"),
         ("ril", "ريل"), ("mox", "موكس"), ("dex", "ديكس"), ("cil", "سيل"), ("vir", "فير"),
         ("tor", "تور"), ("max", "ماكس")]

FORM_AR = {"tablet": "اقراص", "capsule": "كبسول", "syrup": "شراب", "injection": "حقن",
           "cream": "كريم", "gel": "جل", "inhaler": "بخاخ"}
FORM_EN = {"tablet": ["tab", "tablet", "tablets"], "capsule": ["cap", "capsule", "caps"],
           "syrup": ["syrup", "syr"], "injection": ["inj", "injection"], "cream": ["cream"],
           "gel": ["gel"], "inhaler": ["inhaler"]}
UNIT_AR = {"mcg": "ميكروغ", "mg": "ملغ", "ml": "مل", "IU": "وحدة", "g": "غ"}

# (مادة فعالة, عربي, [(تركيز, شكل), ...])  ← 74 تركيبة × 4 علامات = 296 صنفاً بالمخزون
CATALOG = [
    ("paracetamol", "باراسيتامول", [("500 mg", "tablet"), ("120 mg/5ml", "syrup")]),
    ("ibuprofen", "ايبوبروفين", [("400 mg", "tablet"), ("100 mg/5ml", "syrup")]),
    ("amoxicillin", "اموكسيسيلين", [("500 mg", "capsule"), ("250 mg/5ml", "syrup")]),
    ("amoxicillin+clavulanate", "اموكسيسيلين+كلافولانيك", [("625 mg", "tablet"), ("1 g", "tablet")]),
    ("azithromycin", "ازيثروميسين", [("500 mg", "tablet"), ("200 mg/5ml", "syrup")]),
    ("cefuroxime", "سيفيوروكسيم", [("500 mg", "tablet"), ("250 mg/5ml", "syrup")]),
    ("ciprofloxacin", "سيبروفلوكساسين", [("500 mg", "tablet")]),
    ("metformin", "ميتفورمين", [("500 mg", "tablet"), ("850 mg", "tablet"), ("1000 mg", "tablet")]),
    ("glimepiride", "جليميبيريد", [("2 mg", "tablet"), ("4 mg", "tablet")]),
    ("amlodipine", "املوديبين", [("5 mg", "tablet"), ("10 mg", "tablet")]),
    ("atorvastatin", "اتورفاستاتين", [("10 mg", "tablet"), ("20 mg", "tablet"), ("40 mg", "tablet")]),
    ("rosuvastatin", "روزوفاستاتين", [("10 mg", "tablet"), ("20 mg", "tablet")]),
    ("losartan", "لوسارتان", [("50 mg", "tablet"), ("100 mg", "tablet")]),
    ("bisoprolol", "بيسوبرولول", [("2.5 mg", "tablet"), ("5 mg", "tablet")]),
    ("omeprazole", "اوميبرازول", [("20 mg", "capsule"), ("40 mg", "capsule")]),
    ("esomeprazole", "ايسوميبرازول", [("20 mg", "tablet"), ("40 mg", "tablet")]),
    ("pantoprazole", "بانتوبرازول", [("20 mg", "tablet"), ("40 mg", "tablet")]),
    ("cetirizine", "سيتيريزين", [("10 mg", "tablet"), ("5 mg/5ml", "syrup")]),
    ("loratadine", "لوراتادين", [("10 mg", "tablet"), ("5 mg/5ml", "syrup")]),
    ("montelukast", "مونتيلوكاست", [("4 mg", "tablet"), ("5 mg", "tablet"), ("10 mg", "tablet")]),
    ("salbutamol", "سالبيوتامول", [("2 mg/5ml", "syrup"), ("100 mcg", "inhaler")]),
    ("levothyroxine", "ليفوثيروكسين", [("50 mcg", "tablet"), ("100 mcg", "tablet")]),
    ("diclofenac", "ديكلوفيناك", [("50 mg", "tablet"), ("1%", "gel"), ("75 mg", "injection")]),
    ("naproxen", "نابروكسين", [("500 mg", "tablet")]),
    ("domperidone", "دومبيريدون", [("10 mg", "tablet"), ("5 mg/5ml", "syrup")]),
    ("metoclopramide", "ميتوكلوبراميد", [("10 mg", "tablet")]),
    ("fluconazole", "فلوكونازول", [("150 mg", "capsule"), ("50 mg", "capsule")]),
    ("vitamin d3", "فيتامين د3", [("1000 IU", "tablet"), ("50000 IU", "capsule")]),
    ("folic acid", "حمض الفوليك", [("5 mg", "tablet")]),
    ("ferrous sulfate", "كبريتات الحديدوز", [("200 mg", "tablet"), ("125 mg/5ml", "syrup")]),
    ("prednisolone", "بريدنيزولون", [("5 mg", "tablet"), ("20 mg", "tablet")]),
    ("hydrocortisone", "هيدروكورتيزون", [("1%", "cream")]),
    ("clotrimazole", "كلوتريمازول", [("1%", "cream")]),
    ("lisinopril", "ليزينوبريل", [("5 mg", "tablet"), ("10 mg", "tablet")]),
    ("enalapril", "انالابريل", [("5 mg", "tablet"), ("10 mg", "tablet")]),
    ("furosemide", "فوروسيميد", [("40 mg", "tablet"), ("20 mg", "injection")]),
    ("spironolactone", "سبيرونولاكتون", [("25 mg", "tablet")]),
    ("aspirin", "اسبرين", [("81 mg", "tablet")]),
    ("gliclazide", "جليكلازيد", [("30 mg", "tablet"), ("60 mg", "tablet")]),
]
BRANDS_PER_COMBO = 5   # 4 بالمخزون + 1 في المرجع فقط (موجود بالسوق وليس بالمخزون)

# ---- الحالات المزروعة (أصناف خاصة) ----
SPECIALS = [
    dict(key="shortage_with_alt", brand="Zefixa", brand_ar="زيفيكسا", ingredient="cefixime",
         ingredient_ar="سيفكسيم", strength="400 mg", form="capsule", branch="A",
         code="A-S001", rate=5.0, stock=8),
    dict(key="alt_in_stock", brand="Cefimax", brand_ar="سيفيماكس", ingredient="cefixime",
         ingredient_ar="سيفكسيم", strength="400 mg", form="capsule", branch="B",
         code="B-S002", rate=2.0, stock=120),
    dict(key="shortage_no_alt", brand="Rivaxa", brand_ar="ريفاكسا", ingredient="rivaroxaban",
         ingredient_ar="ريفاروكسابان", strength="20 mg", form="tablet", branch="A",
         code="A-S003", rate=3.0, stock=6),
    dict(key="ambiguous_name", brand="Panadex", brand_ar="بانادكس", ingredient="paracetamol",
         ingredient_ar="باراسيتامول", strength="500 mg", form="tablet", branch="B",
         code="B-S004", rate=4.0, stock=40),
]
# Panadex في المرجع له 3 تركيبات ← غامض عند ذكر الاسم وحده
PANADEX_REF = [("500 mg", "tablet"), ("1 g", "tablet"), ("120 mg/5ml", "syrup")]
UNKNOWN_ITEMS = [  # غير موجودة بالمرجع ← ثقة منخفضة
    dict(code="B-U001", name="Zorvexin 250 mg tab", rate=1.0, stock=30),
    dict(code="B-U002", name="Kelpara 10 mg tab", rate=1.5, stock=45),
    dict(code="B-U003", name="Tavomil drops", rate=0.8, stock=20),
]
SALES_START, SALES_END = date(2026, 6, 1), date(2026, 11, 30)
COUNT_DATE = date(2026, 12, 4)


def make_brands(rng, n):
    pairs = [(a, b) for a in SYL_A for b in SYL_B]
    rng.shuffle(pairs)
    return [((a[0] + b[0]).capitalize(), a[1] + b[1]) for a, b in pairs[:n]]


def strength_ar(strength):
    s = re.sub(r"\b(mcg|mg|ml|IU|g)\b", lambda m: UNIT_AR[m.group(1)], strength)
    return to_ar(s)


def compact(strength):
    return strength.replace(" ", "")


def build_products(rng):
    n_combos = sum(len(c) for _, _, c in CATALOG)
    brands = make_brands(rng, n_combos * BRANDS_PER_COMBO)
    products, i = [], 0
    for en, ar, combos in CATALOG:
        for strength, form in combos:
            for k in range(BRANDS_PER_COMBO):
                b_en, b_ar = brands[i]
                i += 1
                products.append(dict(brand=b_en, brand_ar=b_ar, ingredient=en, ingredient_ar=ar,
                                     strength=strength, form=form, in_inventory=(k < 4)))
    return products


def name_for_branch_a(p, rng):
    if rng.random() < 0.35:   # اسم عربي بالكامل وأرقام عربية
        return f"{p['brand_ar']} {strength_ar(p['strength'])} {FORM_AR[p['form']]}"
    return f"{p['brand']} {compact(p['strength'])} {FORM_AR[p['form']]}"


def name_for_branch_b(p, rng):
    form = rng.choice(FORM_EN[p["form"]])
    style = rng.choice(["title", "upper", "lower"])
    txt = f"{p['brand']} {p['strength']} {form}"
    return {"title": txt, "upper": txt.upper(), "lower": txt.lower()}[style]


def generate(out_dir="data/sample", seed=7):
    rng = random.Random(seed)
    nrng = np.random.default_rng(seed)
    os.makedirs(out_dir, exist_ok=True)

    products = build_products(rng)

    # ---------- بنود المخزون ----------
    items = []   # code, branch, name_a, name_b, rate, stock
    n_a = n_b = 0
    for p in products:
        if not p["in_inventory"]:
            continue
        branch = rng.choice("AB")
        if branch == "A":
            n_a += 1
            code = f"A-{n_a:04d}"
        else:
            n_b += 1
            code = f"B-{n_b:04d}"
        rate = round(rng.uniform(0.3, 6.0), 2)
        stock = max(1, round(rate * rng.uniform(10, 60)))   # تغطية 10-60 يوماً: لا نقص طبيعي
        name = name_for_branch_a(p, rng) if branch == "A" else name_for_branch_b(p, rng)
        items.append(dict(code=code, branch=branch, name=name, rate=rate, stock=stock))

    for sp in SPECIALS:
        name = "Panadex" if sp["key"] == "ambiguous_name" else (
            f"{sp['brand']} {compact(sp['strength'])} {FORM_AR[sp['form']]}" if sp["branch"] == "A"
            else f"{sp['brand'].upper()} {sp['strength']} caps" if sp["form"] == "capsule"
            else f"{sp['brand']} {sp['strength']} tab")
        items.append(dict(code=sp["code"], branch=sp["branch"], name=name, rate=sp["rate"], stock=sp["stock"]))
    for u in UNKNOWN_ITEMS:
        items.append(dict(code=u["code"], branch="B", name=u["name"], rate=u["rate"], stock=u["stock"]))

    # ---------- ملف الفرع أ (CSV عربي) ----------
    rows_a = []
    for it in (x for x in items if x["branch"] == "A"):
        arabic = rng.random() < 0.5
        qty = to_ar(it["stock"]) if arabic else str(it["stock"])
        d = COUNT_DATE - timedelta(days=rng.randint(0, 6))
        ds = d.strftime("%d/%m/%Y")
        rows_a.append({"رمز الصنف": it["code"], "اسم الصنف": it["name"], "الكمية المتوفرة": qty,
                       "تاريخ آخر جرد": to_ar(ds) if arabic else ds})
    rows_a.insert(rng.randint(5, len(rows_a) - 5),   # الحالة 4: صف ناقص
                  {"رمز الصنف": "A-9999", "اسم الصنف": "", "الكمية المتوفرة": "",
                   "تاريخ آخر جرد": to_ar("03/12/2026")})
    pd.DataFrame(rows_a).to_csv(os.path.join(out_dir, "branchA_inventory.csv"), index=False, encoding="utf-8-sig")

    # ---------- ملف الفرع ب (Excel إنجليزي) ----------
    rows_b = [{"code": it["code"], "item_name": it["name"], "stock_qty": it["stock"],
               "last_count": (COUNT_DATE - timedelta(days=rng.randint(0, 6))).isoformat()}
              for it in items if it["branch"] == "B"]
    pd.DataFrame(rows_b).to_excel(os.path.join(out_dir, "branchB_inventory.xlsx"), index=False)

    # ---------- المبيعات اليومية ----------
    days = pd.date_range(SALES_START, SALES_END)
    weekday_factor = np.array([0.9 if d.weekday() == 4 else 1.0 for d in days])  # الجمعة أقل قليلاً
    recs = []
    for it in items:
        lam = it["rate"] * weekday_factor
        qty = nrng.poisson(lam)
        keep = qty > 0
        recs.append(pd.DataFrame({"date": days[keep].strftime("%Y-%m-%d"), "branch": it["branch"],
                                  "code": it["code"], "qty_sold": qty[keep].astype(object)}))
    sales = pd.concat(recs, ignore_index=True)
    blank_idx = nrng.choice(len(sales), size=max(1, len(sales) // 500), replace=False)  # ~0.2% فارغ
    sales.loc[blank_idx, "qty_sold"] = None
    sales.to_csv(os.path.join(out_dir, "sales_6months.csv"), index=False, encoding="utf-8-sig")

    # ---------- ملاحظات حرة ----------
    notes = [
        "ملاحظات جرد الفرع أ - 03/12/2026",
        "- Zefixa المورد تأخر بالتسليم وما وصلت الشحنة",
        "- Rivaxa ناقص، المورد الوحيد متأخر، والزميل ما لقى بديل مطابق",
        "- Panadex في أكثر من تركيز، لازم الصيدلاني يحدد أي واحد",
        "- Cefimax وصلت ١٢٠ علبة للفرع ب",
        "- شراب السيتيريزين قرب الانتهاء، باقي ٢٤ علبة",
        "- كريم قديم موقوف من الشركة ويُسحب من الرفوف",
        "اليوم كان الدوام هادئاً والجرد انتهى بدري",
    ]
    with open(os.path.join(out_dir, "notes_branchA.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(notes) + "\n")

    # ---------- المراجع ----------
    ref = []
    for p in products:
        ref.append(dict(trade_name=p["brand"], trade_name_ar=p["brand_ar"], active_ingredient=p["ingredient"],
                        strength=p["strength"], dosage_form=p["form"], company="SYNTHETIC"))
    for sp in SPECIALS:
        if sp["key"] != "ambiguous_name":
            ref.append(dict(trade_name=sp["brand"], trade_name_ar=sp["brand_ar"], active_ingredient=sp["ingredient"],
                            strength=sp["strength"], dosage_form=sp["form"], company="SYNTHETIC"))
    for strength, form in PANADEX_REF:
        ref.append(dict(trade_name="Panadex", trade_name_ar="بانادكس", active_ingredient="paracetamol",
                        strength=strength, dosage_form=form, company="SYNTHETIC"))
    pd.DataFrame(ref).to_csv(os.path.join(out_dir, "egypt_reference.csv"), index=False, encoding="utf-8-sig")

    syria = [(en, ar) for en, ar, _ in CATALOG if rng.random() > 0.15]   # ~15% غير موجودة بالائحة
    syria += [("cefixime", "سيفكسيم")]                                   # rivaroxaban غير موجود عمداً
    syria = [s for s in syria if s[0] != "paracetamol"] + [("paracetamol", "باراسيتامول")]
    pd.DataFrame(syria, columns=["active_ingredient", "active_ingredient_ar"]).to_csv(
        os.path.join(out_dir, "syria_active_ingredients.csv"), index=False, encoding="utf-8-sig")

    manifest = {
        "seed": seed,
        "n_inventory_items": len(items),
        "sales_period": [SALES_START.isoformat(), SALES_END.isoformat()],
        "cases": {
            "shortage_with_alt": {"code": "A-S001", "expected_alt_code": "B-S002",
                                  "note": "تغطية ≈ 1.6 يوم، البديل مطابق (cefixime 400 mg capsule) ومتوفر بالفرع ب"},
            "shortage_no_alt": {"code": "A-S003", "note": "rivaroxaban لا بديل مطابق ولا ضمن اللائحة السورية"},
            "ambiguous_name": {"code": "B-S004", "name": "Panadex", "note": "اسم بلا تركيز وله 3 تركيبات بالمرجع"},
            "incomplete_row": {"code": "A-9999", "file": "branchA_inventory.csv", "note": "اسم وكمية فارغان"},
        },
        "unknown_to_reference": [u["code"] for u in UNKNOWN_ITEMS],
    }
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    return manifest


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="توليد بيانات PharmaGuard الاصطناعية")
    ap.add_argument("--out", default="data/sample")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    m = generate(a.out, a.seed)
    print(f"تم التوليد في {a.out}: {m['n_inventory_items']} صنفاً + الحالات الأربع")
