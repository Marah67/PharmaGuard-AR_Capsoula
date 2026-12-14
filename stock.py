import difflib
import pandas as pd
from catalog import norm_name, parse_strength, _S, D
from pathlib import Path

AR2EN = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')


def to_qty(v):
    return pd.to_numeric(str(v).translate(AR2EN).strip(), errors='coerce')


def _indexes(cat):
    exact = {}
    for col in ('name_key', 'name_ar_key'):
        for k, i in zip(cat[col], cat.drug_id):
            if k:
                exact.setdefault(k, set()).add(int(i))
    p2 = {}
    for k, i in zip(cat.name_key, cat.drug_id):
        if len(k) >= 2:
            p2.setdefault(k[:2], []).append((k, int(i)))
    return exact, p2


def _match(cat, exact, p2, raw):
    k = norm_name(raw)
    if not k:
        return 'missing_name', []
    ids = exact.get(k, set())
    if len(ids) == 1:
        return 'exact', list(ids)
    if len(ids) > 1:
        return 'ambiguous', sorted(ids)

    # استعلامات المسابقة التي تتكون من بادئة قصيرة (EGY / DEX / CEF):
    # لا نجرّب مطابقة غامضة كنطاق واحد؛ نطلب مراجعة الصيدلاني.
    if len(k) <= 4:
        prefix_matches = cat[
            cat.name_key.str.startswith(k) | cat.name_ar_key.str.startswith(k)
        ]
        if len(prefix_matches) > 1:
            return 'ambiguous', prefix_matches.drug_id.astype(int).tolist()
        if len(prefix_matches) == 1:
            return 'inferred', [int(prefix_matches.iloc[0].drug_id)]

    # اسم مقطوع / اسم عربي + تركيز: بادئة + مطابقة التركيز
    s_key = parse_strength(raw)
    base = norm_name(_S.sub(' ', str(raw)))
    if len(base) >= 4:
        m = cat[cat.name_key.str.startswith(base) | cat.name_ar_key.str.startswith(base)]
        if s_key:
            m = m[m.strength_key == s_key]
        if len(m) == 1:
            return 'inferred', [int(m.iloc[0].drug_id)]
        if len(m) > 1:
            return 'ambiguous', m.drug_id.astype(int).tolist()

    # خطأ إملائي: تقريبي بحد صارم
    scored = sorted(((difflib.SequenceMatcher(None, k, c).ratio(), i)
                     for c, i in p2.get(k[:2], [])), reverse=True)[:3]
    if scored:
        good = [i for r, i in scored if r >= 0.93 and r >= scored[0][0] - 0.02]
        if len(good) == 1:
            return 'inferred', good
        if len(good) > 1:
            return 'ambiguous', good
    return 'none', []


def load_stock(cat) -> pd.DataFrame:
    package_stock = Path(D) / 'pharmacy_stock.xlsx'
    data_stock = Path(__file__).resolve().parent / 'data' / 'pharmacy_stock.xlsx'
    sample_stock = Path(__file__).resolve().parent / 'samples' / 'pharmacy_stock.xlsx'
    stock_path = package_stock if package_stock.exists() else (
        data_stock if data_stock.exists() else sample_stock
    )
    if not stock_path.exists():
        return pd.DataFrame(columns=['raw_name', 'qty', 'level', 'ids'])
    raw = pd.read_excel(stock_path).drop_duplicates()  # يشيل المكررات
    exact, p2 = _indexes(cat)
    rows = []
    for _, r in raw.iterrows():
        level, ids = _match(cat, exact, p2, r['اسم الصنف'])
        rows.append({'raw_name': r['اسم الصنف'], 'qty': to_qty(r['الكمية المتوفرة']),
                     'level': level, 'ids': ids})
    return pd.DataFrame(rows)


def stock_evidence(stock):
    """confirmed: {drug_id: qty} مطابقة تامة | possible: {drug_id: [(اسم المخزون, السبب)]}"""
    confirmed, possible = {}, {}
    for r in stock.itertuples():
        if r.level == 'exact':
            i = r.ids[0]
            if pd.notna(r.qty):
                confirmed[i] = confirmed.get(i, 0) + r.qty
            else:
                possible.setdefault(i, []).append((r.raw_name, 'الكمية غير معروفة'))
        elif r.level in ('inferred', 'ambiguous'):
            if pd.isna(r.qty) or r.qty > 0:
                for i in r.ids:
                    possible.setdefault(i, []).append((r.raw_name, r.level))
    return confirmed, possible