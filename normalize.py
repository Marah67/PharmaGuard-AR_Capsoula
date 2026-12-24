

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

try:  # تسريع: ترشيح سريع قبل difflib (rapidfuzz موجود في requirements)
    from rapidfuzz import process as _rf_process, fuzz as _rf_fuzz
except Exception:  # pragma: no cover
    _rf_process = None
    _rf_fuzz = None
from pathlib import Path
from typing import Any, Iterable

import pandas as pd


DEFAULT_DATABASE = Path("data") / "egyptian_drugs_clean.csv"

NAME_FIELDS = (
    "product_name",
    "drug_name",
    "item_name",
    "commercial_name",
    "name",
    "اسم الصنف",
    "اسم الدواء",
)

AUTO_MATCH_THRESHOLD = 0.90
REVIEW_THRESHOLD = 0.72
AMBIGUITY_MARGIN = 0.04
# Candidates below this score are skipped early (speed-up only).
MIN_CANDIDATE_SCORE = 0.60

STRENGTH_PATTERN = re.compile(
    r"(?<![A-Z0-9])(\d+(?:[.,]\d+)?)\s*"
    r"(MCG|ΜG|UG|MG|GM|G|ML|IU|UNIT|UNITS|%)(?![A-Z])",
    re.IGNORECASE,
)

FORM_PATTERNS = (
    (r"\b(F\.?\s*C\.?\s*TABS?|FILM[- ]?COATED TABLETS?|TABLETS?|TABS?)\b", "TABLET"),
    (r"\b(CAPSULES?|CAPS?|S\.?\s*G\.?\s*CAPS?)\b", "CAPSULE"),
    (r"\b(SYRUP|SUSP(?:ENSION)?|SUSP\.?)\b", "LIQUID"),
    (r"\b(DROPS?)\b", "DROPS"),
    (r"\b(INJ(?:ECTION)?|AMP(?:OULES?)?|VIALS?)\b", "INJECTION"),
    (r"\b(CREAMS?)\b", "CREAM"),
    (r"\b(OINT(?:MENT)?S?)\b", "OINTMENT"),
    (r"\b(GELS?)\b", "GEL"),
    (r"\b(INH(?:ALATION)?|INHALERS?)\b", "INHALATION"),
    (r"\b(SPRAYS?)\b", "SPRAY"),
    (r"\b(SUPPOSITORIES|SUPP?)\b", "SUPPOSITORY"),
)

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------
def _clean_text(value: Any) -> str:
    """Normalize Arabic/English text for comparison without translating it."""
    if value is None or pd.isna(value):
        return ""

    text = str(value).translate(ARABIC_DIGITS).strip().upper()
    text = unicodedata.normalize("NFKC", text)

    # Remove Arabic diacritics and tatweel.
    text = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", text)

    # Normalize common Arabic letter variants.
    text = text.translate(
        str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي"})
    )

    text = text.replace("ميليغرام", "MG").replace("ملغ", "MG")
    text = text.replace("ميكروغرام", "MCG").replace("ميكروجرام", "MCG")

    text = re.sub(r"[^A-Z0-9\u0600-\u06FF]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _find_name(row: dict[str, Any]) -> str:
    """Find the medicine name in a row coming from ingest.py."""
    for field in NAME_FIELDS:
        value = row.get(field)

        if value is not None and not pd.isna(value) and str(value).strip():
            return str(value).strip()

    # Fallback ONLY when the row has a single text value; otherwise we could
    # pick a wrong column (supplier, code, ...) and match the wrong medicine.
    texts = [
        value.strip()
        for value in row.values()
        if isinstance(value, str) and value.strip()
    ]

    if len(texts) == 1:
        return texts[0]

    return ""


def _extract_strength(text: str) -> str | None:
    text = str(text or "").translate(ARABIC_DIGITS).upper()
    match = STRENGTH_PATTERN.search(text)

    if not match:
        return None

    number = match.group(1).replace(",", ".")
    unit = match.group(2).upper()
    unit = {"UG": "MCG", "ΜG": "MCG", "G": "GM", "UNIT": "UNITS"}.get(
        unit, unit
    )

    return f"{number} {unit}"


def _strength_key(value: Any) -> str | None:
    """Return a comparable normalized strength value."""
    extracted = _extract_strength(str(value or ""))

    if not extracted:
        return None

    number, unit = extracted.split(" ", 1)

    if "." in number:
        number = number.rstrip("0").rstrip(".")

    return f"{number} {unit}"


def _extract_form(text: str) -> str | None:
    text = str(text or "").upper()

    for pattern, form in FORM_PATTERNS:
        if re.search(pattern, text, flags=re.IGNORECASE):
            return form

    return None


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
def _load_database(database: str | Path = DEFAULT_DATABASE) -> pd.DataFrame:
    path = Path(database)

    if not path.exists():
        raise FileNotFoundError(
            f"Drug database not found: {path}. "
            "Place egyptian_drugs_clean.csv inside the project's data folder "
            "or pass database='path/to/file.csv'."
        )

    db = pd.read_csv(path, dtype=str).fillna("")

    required = {
        "commercial_name_en",
        "commercial_name_ar",
        "scientific_name",
        "form_guess",
        "strength_guess",
        "ingredients",
    }

    missing = required.difference(db.columns)

    if missing:
        raise ValueError(
            "The drug database is missing required columns: "
            + ", ".join(sorted(missing))
        )

    db = db.copy()
    db["_name_en_norm"] = db["commercial_name_en"].map(_clean_text)
    db["_name_ar_norm"] = db["commercial_name_ar"].map(_clean_text)

    return db


def _identity(row: pd.Series) -> tuple[str, str, str]:
    """Drug identity = ingredient + strength + dosage form."""
    ingredient = row.get("ingredients") or row.get("scientific_name") or ""

    return (
        _clean_text(ingredient),
        _strength_key(row.get("strength_guess", "")) or "",
        _clean_text(row.get("form_guess", "")),
    )


def _candidate_score(query: str, candidate: str) -> float:
    """Similarity 0..1. Cheap upper-bound checks skip hopeless candidates."""
    if not query or not candidate:
        return 0.0

    if query == candidate:
        return 1.0

    matcher = SequenceMatcher(None, query, candidate)

    if (
        matcher.real_quick_ratio() < MIN_CANDIDATE_SCORE
        or matcher.quick_ratio() < MIN_CANDIDATE_SCORE
    ):
        return 0.0

    return matcher.ratio()


def _search_database(
    query: str, db: pd.DataFrame
) -> tuple[pd.Series | None, float, float]:
    """
    Return best row, best score, and best score for a different drug identity.

    Exact commercial-name matches take priority over approximate matches.
    When an exact match exists, only another exact match with a different
    drug identity makes the result ambiguous.
    """
    # 1) Exact normalized commercial-name match (fast, vectorized).
    exact_mask = (db["_name_en_norm"] == query) | (db["_name_ar_norm"] == query)
    exact_idx = db.index[exact_mask].tolist()

    if exact_idx:
        best_row = db.loc[exact_idx[0]]
        best_identity = _identity(best_row)

        second_score = 0.0

        for idx in exact_idx[1:]:
            if _identity(db.loc[idx]) != best_identity:
                second_score = 1.0
                break

        return best_row, 1.0, second_score

    # 2) No exact match: approximate matching.
    scored: list[tuple[float, Any]] = []

    if _rf_process is not None:
        best: dict[Any, float] = {}
        for col in ("_name_en_norm", "_name_ar_norm"):
            names = db[col].tolist()
            hits = _rf_process.extract(
                query, names, scorer=_rf_fuzz.ratio,
                limit=60, score_cutoff=MIN_CANDIDATE_SCORE * 100 * 0.85,
            )
            for name, _sc, pos in hits:
                s = _candidate_score(query, name)
                if s > 0:
                    idx = db.index[pos]
                    best[idx] = max(best.get(idx, 0.0), s)
        scored = [(s, i) for i, s in best.items()]
    else:
        for idx, name_en, name_ar in zip(
            db.index, db["_name_en_norm"], db["_name_ar_norm"]
        ):
            score = max(
                _candidate_score(query, name_en),
                _candidate_score(query, name_ar),
            )

            if score > 0:
                scored.append((score, idx))

    if not scored:
        return None, 0.0, 0.0

    scored.sort(key=lambda item: item[0], reverse=True)

    best_score, best_idx = scored[0]
    best_row = db.loc[best_idx]
    best_identity = _identity(best_row)

    second_score = 0.0

    for score, idx in scored[1:]:
        if _identity(db.loc[idx]) != best_identity:
            second_score = score
            break

    return best_row, float(best_score), float(second_score)


def _verify_identity(
    query: str, ingredient: str, strength: str, form: str, db: pd.DataFrame
) -> pd.Series | None:
    """Return the database row that proves a manually typed identity, if any."""
    from alternatives import _canonical_form, _split_ingredients

    wanted = _split_ingredients(ingredient)
    strength_key = _strength_key(strength)
    if not query or not wanted or not strength_key:
        return None

    names = db[["_name_en_norm", "_name_ar_norm"]]
    mask = (
        (names["_name_en_norm"] == query)
        | (names["_name_ar_norm"] == query)
        | names["_name_en_norm"].str.startswith(query + " ")
        | names["_name_ar_norm"].str.startswith(query + " ")
    )
    for _, row in db[mask].iterrows():
        if (
            _split_ingredients(row.get("ingredients", "")) == wanted
            and _strength_key(row.get("strength_guess", "")) == strength_key
            and _canonical_form(row.get("form_guess", "")) == _canonical_form(form)
        ):
            return row
    return None


# ---------------------------------------------------------------------------
# Main logic
# ---------------------------------------------------------------------------
def normalize_one(
    row: dict[str, Any],
    db: pd.DataFrame,
    *,
    auto_match_threshold: float = AUTO_MATCH_THRESHOLD,
    review_threshold: float = REVIEW_THRESHOLD,
    ambiguity_margin: float = AMBIGUITY_MARGIN,
) -> dict[str, Any]:
    """Normalize one pharmacy row and return a structured result."""
    original_name = _find_name(row)
    query = _clean_text(original_name)

    result = {
        "original_name": original_name,
        "normalized_name": query,
        "generic_name": None,
        "strength": None,
        "dosage_form": None,
        "confidence": 0.0,
        "match_status": "unmatched",
        "needs_pharmacist": True,
        "matched_commercial_name": None,
        "manufacturer": None,
        "review_reason": "No sufficiently reliable database match.",
        "input_strength": _extract_strength(original_name),
        "database_strength": None,
    }

    if not query:
        result["match_status"] = "invalid"
        result["review_reason"] = "Medicine name is missing."
        return result

    matched, best_score, second_score = _search_database(query, db)
    result["confidence"] = round(best_score, 3)

    manual_ingredient = str(
        row.get("active_ingredient") or row.get("generic_name") or ""
    ).strip()
    manual_strength = str(row.get("strength") or "").strip()
    manual_form = str(row.get("dosage_form") or row.get("dosage_form_manual") or "").strip()
    data_confidence = str(row.get("data_confidence") or "").strip().lower()

    if manual_ingredient and manual_strength and manual_form:
        result.update({
            "generic_name": manual_ingredient,
            "strength": manual_strength,
            "dosage_form": manual_form,
            "matched_commercial_name": original_name,
            "manufacturer": None,
            "database_strength": manual_strength,
        })
        proof = _verify_identity(query, manual_ingredient, manual_strength, manual_form, db)
        if data_confidence == "confirmed" and proof is not None:
            result["matched_commercial_name"] = proof.get("commercial_name_en") or original_name
            result["manufacturer"] = proof.get("manufacturer") or None
            result["match_status"] = "matched"
            result["needs_pharmacist"] = False
            result["confidence"] = 1.0
            result["review_reason"] = None
        else:
            result["match_status"] = "review_required"
            result["needs_pharmacist"] = True
            result["confidence"] = 0.6
            result["review_reason"] = (
                "الاسم أو المادة أو التركيز أو الشكل لا يطابق قاعدة الأدوية؛ يلزم تحقق الصيدلاني."
                if data_confidence == "confirmed"
                else "الإدخال تقديري أو غير معروف؛ يلزم تحقق الصيدلاني."
            )
        return result

    if matched is None or best_score < review_threshold:
        result["review_reason"] = (
            "No sufficiently similar commercial name was found."
        )
        return result

    generic = matched.get("ingredients") or matched.get("scientific_name") or None
    database_strength = matched.get("strength_guess") or None
    input_strength = _extract_strength(original_name)
    strength = database_strength or input_strength
    form = matched.get("form_guess") or _extract_form(original_name)

    result["database_strength"] = database_strength
    result["input_strength"] = input_strength

    # A similar commercial name must not override a conflicting strength
    # explicitly written in the pharmacy input.
    input_strength_key = _strength_key(input_strength)
    database_strength_key = _strength_key(database_strength)

    strength_conflict = (
        input_strength_key is not None
        and database_strength_key is not None
        and input_strength_key != database_strength_key
    )

    result.update(
        {
            "generic_name": generic or None,
            "strength": strength or None,
            "dosage_form": form or None,
            "matched_commercial_name": (
                matched.get("commercial_name_en")
                or matched.get("commercial_name_ar")
                or None
            ),
            "manufacturer": matched.get("manufacturer") or None,
        }
    )

    ambiguous = (best_score - second_score) < ambiguity_margin
    missing_details = not generic or not strength or not form

    if strength_conflict:
        result["match_status"] = "review_required"
        result["needs_pharmacist"] = True
        result["review_reason"] = (
            f"Input strength ({input_strength}) does not match "
            f"database strength ({database_strength})."
        )
        return result

    if best_score >= auto_match_threshold and not ambiguous and not missing_details:
        result["match_status"] = "matched"
        result["needs_pharmacist"] = False
        result["review_reason"] = None
    else:
        result["match_status"] = "review_required"
        result["needs_pharmacist"] = True

        reasons = []

        if best_score < auto_match_threshold:
            reasons.append("Match score is below the automatic-match threshold")

        if ambiguous:
            reasons.append("More than one database candidate is similarly close")

        if missing_details:
            reasons.append("Ingredient, strength, or dosage form is missing")

        result["review_reason"] = "; ".join(reasons) + "."

    return result


def normalize_rows(
    clean_rows: Iterable[dict[str, Any]] | pd.DataFrame,
    database: str | Path = DEFAULT_DATABASE,
) -> list[dict[str, Any]]:
    """
    Normalize all rows produced by ingest.py.

    The function accepts a list of dictionaries or a DataFrame and returns a
    list of dictionaries ready to be stored in AgentState['normalized'].
    """
    db = _load_database(database)

    if isinstance(clean_rows, pd.DataFrame):
        rows = clean_rows.to_dict(orient="records")
    else:
        rows = list(clean_rows)

    return [normalize_one(row, db) for row in rows]


if __name__ == "__main__":
    sample_rows = [
        {"item_name": "ANOXICAM 20 MG 20 TAB."},
        {"item_name": "AVARA 10 MG 30 F.C.TABS."},
        {"item_name": "اسم دواء غير موجود للتجربة"},
    ]

    try:
        output = normalize_rows(sample_rows)

        for item in output:
            print(item)

    except FileNotFoundError as exc:
        print(exc)
