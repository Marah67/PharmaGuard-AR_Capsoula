import re
import pandas as pd

from pathlib import Path
_ROOT = Path(__file__).resolve().parent
_PACKAGE_DATA = _ROOT / "PharmaGuard-AR-data-package"
D = str(_PACKAGE_DATA if _PACKAGE_DATA.exists() else _ROOT / "data")

_AR = str.maketrans({'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ى': 'ي', 'ة': 'ه', 'ؤ': 'و', 'ئ': 'ي'})
_DIAC = re.compile(r'[\u064B-\u0652\u0640]')


def norm_name(s) -> str:
    """تطبيع الاسم (إنجليزي أو عربي) لمقارنة آمنة."""
    if s is None or (isinstance(s, float) and pd.isna(s)):
        return ''
    s = _DIAC.sub('', str(s)).translate(_AR).lower()
    s = re.sub(r'[^\w\s/%]', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


_S = re.compile(
    r'(\d+(?:\.\d+)?)\s*(MCG|MG|G|IU|I\.U\.|%)(?![A-Z])'
    r'(?:\s*/\s*(\d*(?:\.\d+)?)\s*(ML|G|DOSE))?', re.I)


def parse_strength(text):
    """يرجع مفتاح نصي موحّد للتركيز (مثلاً '125000|mass|5ml') أو None إذا غير موجود."""
    m = _S.search(str(text).upper())
    if not m:
        return None
    v, unit, per_n, per_u = float(m.group(1)), m.group(2).upper(), m.group(3), m.group(4)
    if unit == 'MCG':
        v, base = v, 'mass'
    elif unit == 'MG':
        v, base = v * 1000, 'mass'
    elif unit == 'G':
        v, base = v * 1_000_000, 'mass'
    elif unit == '%':
        base = 'pct'
    else:
        base = 'iu'
    per = f'{per_n or 1}{per_u.lower()}' if per_u else ''
    return f'{v:g}|{base}|{per}'


def canon_form(name, form_guess, route):
    t = f'{form_guess if pd.notna(form_guess) else ""} {name}'.upper()
    if re.search(r'\bCAPS?\b|\bCAPSULES?\b', t):
        return 'CAPSULE'
    if re.search(r'\bTABS?\b|\bTABLETS?\b', t):
        return 'TABLET'
    r = str(route).upper()
    if r.startswith('ORAL') and r.endswith('LIQUID'):
        return 'LIQUID'
    return str(form_guess).upper() if pd.notna(form_guess) else None


def load_catalog() -> pd.DataFrame:
    df = pd.read_csv(str(Path(D) / 'egyptian_drugs_clean.csv'))
    df['drug_id'] = range(len(df))  # معرّف داخلي خاص فينا
    df['name_key'] = df['commercial_name_en'].map(norm_name)
    df['name_ar_key'] = df['commercial_name_ar'].map(norm_name)
    df['ing_key'] = df['ingredients'].fillna('').map(
        lambda s: ' + '.join(sorted(x.strip().upper() for x in s.split('+') if x.strip())))
    df['strength_key'] = df['commercial_name_en'].map(parse_strength)
    df['form_key'] = [canon_form(n, f, r) for n, f, r in
                      zip(df['commercial_name_en'], df['form_guess'], df['route'])]
    # موثوق للمطابقة التلقائية: مادة واحدة + تركيز + شكل معروفين
    df['reliable'] = ((df['n_ing'] == 1) & (df['ing_key'] != '')
                      & df['strength_key'].notna() & df['form_key'].notna())
    return df