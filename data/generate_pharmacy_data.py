# -*- coding: utf-8 -*-
"""Generates SYNTHETIC pharmacy files (no personal data) with intentional defects.
Run:  python generate_pharmacy_data.py  (needs pandas, openpyxl, numpy)
Input : egyptian_drugs_clean.csv (same folder)
Output: pharmacy_sales.csv, pharmacy_stock.xlsx, pharmacy_notes.txt, planted_cases.csv
"""
import re, random, datetime as dt
import numpy as np, pandas as pd
random.seed(7); rng = np.random.default_rng(7)
HERE = __file__.rsplit('/', 1)[0] if '/' in __file__ else '.'

d = pd.read_csv(f'{HERE}/egyptian_drugs_clean.csv')
d = d[(d.has_sci) & (d.n_ing == 1) & d.form_guess.notna() & d.strength_guess.notna()
      & d.commercial_name_ar.notna() & (d.commercial_name_ar.str.strip() != '')].copy()

def formgroup(f):
    f = str(f).upper()
    if 'TAB' in f: return 'TABLET'
    if 'CAP' in f: return 'CAPSULE'
    if f in ('SYRUP', 'SUSP', 'SUSPENSION', 'ELIXIR'): return 'LIQUID'
    return None
d['fg'] = d.form_guess.map(formgroup)
d = d[d.fg.notna()]
d['key'] = d.ingredients + '|' + d.strength_guess + '|' + d.fg
g = d.groupby('key').filter(lambda x: len(x) >= 3)
keys = sorted(g.key.unique()); random.shuffle(keys)
keys = keys[:100]
rows = []
for k in keys:
    sub = g[g.key == k].sample(3, random_state=7)
    for _, r in sub.iterrows():
        rows.append(dict(key=k, name_en=r.commercial_name_en.strip(), name_ar=r.commercial_name_ar.strip(),
                         ingredient=r.ingredients, strength=r.strength_guess, form=r.fg, manufacturer=r.manufacturer))
P = pd.DataFrame(rows).drop_duplicates('name_en').reset_index(drop=True)
P['pid'] = range(1, len(P) + 1)
P['rate'] = np.clip(rng.lognormal(mean=-0.3, sigma=0.8, size=len(P)), 0.15, 6)

# ---- planted scenarios (answer key) ----
keys_all = list(P.key.unique()); random.shuffle(keys_all)
plant = []; stock_days = {}
for pid in P.pid: stock_days[pid] = float(rng.uniform(5, 40))
def grp(k): return list(P[P.key == k].pid)
for k in keys_all[:6]:                      # A: out of stock, alternative IN pharmacy stock
    ids = grp(k); stock_days[ids[0]] = 0
    for o in ids[1:]: stock_days[o] = float(rng.uniform(15, 40))
    plant.append(('A_out_of_stock_alt_in_stock', ids[0], 'should propose in-stock same ingredient/strength/form'))
for k in keys_all[6:10]:                    # B: all out of stock -> alternatives must come from drug DB (needs order)
    for i in grp(k): stock_days[i] = 0
    plant.append(('B_out_of_stock_no_stock_alt', grp(k)[0], 'no in-stock alternative; propose from drug DB, needs order'))
for k in keys_all[10:14]:                   # E: low cover but not zero
    i = grp(k)[0]; stock_days[i] = 2.0
    plant.append(('E_low_cover_under_3_days', i, 'flag as running low'))
P['stock_qty'] = [int(round(stock_days[p] * r)) for p, r in zip(P.pid, P.rate)]
for p in P.pid:
    if stock_days[p] > 0 and P.loc[P.pid == p, 'stock_qty'].iloc[0] == 0:
        P.loc[P.pid == p, 'stock_qty'] = 1

# ---- name variants (messy) ----
def typo(s):
    if len(s) < 6: return s
    i = random.randrange(2, len(s) - 2); return s[:i] + s[i + 1:]
def variant(r):
    x = random.random()
    if x < 0.40: return r.name_en
    if x < 0.65: return r.name_ar
    if x < 0.78: return r.name_en.lower()
    if x < 0.90: return ' '.join(r.name_en.split()[:2])
    if x < 0.96: return typo(r.name_en)
    return r.name_ar + ' ' + r.strength
byid = {r.pid: r for r in P.itertuples()}

# ---- sales (CSV, dd/mm/yyyy) ----
start, end = dt.date(2026, 6, 1), dt.date(2026, 11, 25)
sales = []; rc = 100000
day = start
while day <= end:
    wk = 1.25 if day.weekday() in (3, 4) else 1.0
    for r in P.itertuples():
        q = rng.poisson(r.rate * wk)
        if q > 0:
            rc += random.randint(1, 3)
            sales.append([day.strftime('%d/%m/%Y'), variant(r), int(q), rc])
    day += dt.timedelta(days=1)
S = pd.DataFrame(sales, columns=['date', 'item_name', 'qty', 'receipt_no'])
n_clean = len(S)
miss = S.sample(frac=0.015, random_state=1).index; S.loc[miss, 'qty'] = np.nan
miss2 = S.sample(frac=0.01, random_state=2).index; S.loc[miss2, 'receipt_no'] = np.nan
ret = S.sample(frac=0.005, random_state=3).index; S.loc[ret, 'qty'] = -S.loc[ret, 'qty']      # returns
dups = S.sample(frac=0.01, random_state=4); S = pd.concat([S, dups]).sample(frac=1, random_state=5).reset_index(drop=True)
S['_d'] = pd.to_datetime(S.date, format='%d/%m/%Y'); S = S.sort_values(['_d', 'receipt_no']).drop(columns='_d')
S.to_csv(f'{HERE}/pharmacy_sales.csv', index=False, encoding='utf-8-sig')

# ---- stock (Excel, different column names, Arabic-Indic digits as text) ----
ar = str.maketrans('0123456789', '٠١٢٣٤٥٦٧٨٩')
inv_date = dt.date(2026, 11, 25).strftime('%Y/%m/%d').translate(ar)
st = []
for r in P.itertuples():
    st.append([variant(r), str(r.stock_qty).translate(ar) if random.random() < 0.5 else r.stock_qty, inv_date, ''])
T = pd.DataFrame(st, columns=['اسم الصنف', 'الكمية المتوفرة', 'تاريخ الجرد', 'ملاحظات'])
T.loc[T.sample(frac=0.02, random_state=6).index, 'الكمية المتوفرة'] = np.nan
inc = T.sample(3, random_state=8).index; T.loc[inc, 'اسم الصنف'] = np.nan                      # incomplete rows
for i in inc: plant.append(('D_incomplete_row_missing_name', None, 'isolate row, do not guess'))
T = pd.concat([T, T.sample(3, random_state=9)]).reset_index(drop=True)                         # duplicates
T.to_excel(f'{HERE}/pharmacy_stock.xlsx', index=False)

# ---- notes (free text) ----
first = P.name_en.str.replace(r'[^A-Za-z]', '', regex=True).str.upper().str[:3]   # 3-letter abbreviations
amb = [t for t, c in first.value_counts().items() if len(t) == 3 and P[first == t].ingredient.nunique() >= 2][:3]
lines = []
for typ, pid, _ in plant:
    if pid is None: continue
    r = byid[pid]; dd = f'{random.randint(15, 28)}/11'.translate(ar)
    if typ.startswith('A'): lines.append(f'{dd} نفد {r.name_ar} وطلب المريض بديل')
    elif typ.startswith('B'): lines.append(f'{dd} ما في {r.name_ar} عند المورد، مريض مزمن رجع بدونه')
    elif typ.startswith('E'): lines.append(f'{dd} {r.name_en} قرب يخلص')
for t in amb:
    lines.append(f'{random.randint(15, 28)}/11'.translate(ar) + f' زبون سأل عن {t} وما عرفنا أي واحد بالضبط')
    plant.append(('C_ambiguous_name', None, f'"{t}" is the start of several different drugs -> ask the pharmacist, do not guess'))
filler = ['المورد تأخر بالتوصيل', 'جرد الرف الثاني ناقص', 'تغيير سعر عدة أصناف', 'مريض يسأل عن بدائل أرخص', 'ناقص رف الشراب']
lines += [f'{random.randint(1, 28)}/{random.randint(9, 11)} {random.choice(filler)}'.translate(ar) for _ in range(15)]
random.shuffle(lines)
open(f'{HERE}/pharmacy_notes.txt', 'w', encoding='utf-8').write('\n'.join(lines) + '\n')

# ---- answer key ----
ak = []
for typ, pid, exp in plant:
    r = byid.get(pid)
    ak.append([typ, r.name_en if r else '', r.ingredient if r else '', r.strength if r else '', r.form if r else '', exp])
pd.DataFrame(ak, columns=['case', 'product', 'ingredient', 'strength', 'form', 'expected_behavior']).to_csv(
    f'{HERE}/planted_cases.csv', index=False, encoding='utf-8-sig')
print('products', len(P), '| sales rows', len(S), '(clean', n_clean, ') | stock rows', len(T),
      '| notes lines', len(lines), '| planted cases', len(ak))
