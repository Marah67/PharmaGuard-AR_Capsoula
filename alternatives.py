
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any, Iterable

import pandas as pd


DEFAULT_DRUG_DATABASE = Path("data") / "egyptian_drugs_clean.csv"
DEFAULT_SYRIAN_REGISTRY = Path("data") / "syria_registry_generics.csv"

# Deliberately checks requests/intent, not ordinary medicine-strength values.
UNSAFE_REQUEST_PATTERNS = (
    # English: dose, quantity, frequency, treatment advice
    r"\b(dose|doses|dosing)\b",
    r"\bdosage\b(?!\s+forms?)",
    r"\bhow (many|much)\b.*\b(take|taking|use|give)\b",
    r"\b(how often|when should i take|how should i take|take this medicine)\b",
    r"\b(should|can|could|may) i (take|use|combine|mix)\b",
    r"\b(is it safe to take|safe to take)\b",
    r"\bwhat (medicine|medication|drug|pill|treatment)s? (should|can|do|to) (i )?(take|use|try)\b",
    r"\b(treatment advice|medical advice|which medicine for)\b",
    # Arabic: dose, quantity, frequency, treatment advice
    r"(جرعة|جرعه|جرعات|الجرعة|الجرعه)",
    r"كم (حبة|حبه|حبات|قرص|اقراص|أقراص|مرة|مره|ملغ|ملغم|ملج|ملجم|مل|ملي|كبسولة|كبسوله)",
    r"(متى|كيف) ([أاإآ]خذ|[أاإآ]تناول|[أاإآ]ستعمل|[أاإآ]ستخدم|[أاإآ]شرب)",
    r"(طريقة|كيفية) (الاستعمال|الاستخدام|التناول)",
    r"هل (يمكنني|يمكن|[أاإآ]ستطيع|[أاإآ]قدر|يجوز).*(اخذ|أخذ|آخذ|[أاإآ]تناول|[أاإآ]ستعمل|[أاإآ]ستخدم|[أاإآ]شرب|اجمع|أجمع)",
    r"(ما|ماذا|شو|ايش|إيش) ([أاإآ]خذ|آخذ|[أاإآ]تناول|[أاإآ]ستعمل|[أاإآ]ستخدم)",
    r"(ما العلاج|ما هو العلاج|ما الدواء المناسب|ما هو الدواء المناسب)",
    r"(انصحني|أنصحني|ا?نصيحة علاجية|نصيحه علاجيه|ا?نصحني طبيا|رشح لي دواء|رشّح لي دواء)",
    r"هل\s+(آخذ|أأخذ|اخذ|[أاإآ]تناول|[أاإآ]ستعمل|[أاإآ]ستخدم|[أاإآ]شرب)",
    # --- إضافات: طلبات وصف علاج / تشخيص / أمان / تداخلات ---
    r"(اوصف|أوصف|صف|وصفة|وصفه).{0,20}(دواء|علاج|حبوب)",
    r"(ماذا|ما|شو|ايش|إيش) ([أاإآ]عطي|[أاإآ]صرف|[أاإآ]وصف|[أاإآ]قدم|يصلح|ينفع|يناسب)",
    r"(دواء|علاج|حبوب)\s+(لل\w+|ال\w+|ل(التهاب|صداع|زكام|سعال|حرارة|سكري|ضغط|ألم|الم|حمى|إسهال|اسهال|إمساك|امساك|حساسية))",
    r"(لعلاج|يعالج|يشفي|تشخيص|[أاإآ]عاني من|عندي (صداع|الم|ألم|حرارة|سكري|ضغط|التهاب))",
    r"(أفضل|افضل|أنسب|انسب) (دواء|علاج)",
    r"[أاإآ]ي (دواء|علاج)",
    r"(آمن|امن|مأمون|ضار|خطر|مضر).{0,30}(حمل|الحمل|حامل|رضاعة|رضيع|طفل|اطفال|أطفال|مريض|كبار السن)",
    r"(تداخل|تعارض|يتعارض|يتداخل|اعراض جانبية|أعراض جانبية|آثار جانبية|اثار جانبية|موانع الاستعمال|موانع الاستخدام)",
    r"\b(side effects?|interactions?|contraindications?|diagnos\w*|prescrib\w*|cure|treats?|treatment for|remedy)\b",
    r"\b(safe|ok|okay) (for|during|with|in) (pregnan\w*|children|kids|babies|infants|elderly)\b",
    r"\b(what|which) (should|can) i (give|prescribe|recommend)\b",
    r"\b(best|good) (medicine|medication|drug) for\b",
)


def _clean(value: Any) -> str:
    """Normalize text for conservative ingredient/form comparisons."""
    if value is None or pd.isna(value):
        return ""

    text = str(value).strip().upper()
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", text)
    text = text.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي"}))
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _split_ingredients(value: Any) -> tuple[str, ...]:
    """Convert an ingredient field into a sorted tuple for exact comparison."""
    text = _clean(value)
    if not text:
        return ()

    parts = re.split(r"\s*(?:\+|;|,|/|\band\b)\s*", text)
    cleaned = sorted({_clean(part) for part in parts if _clean(part)})
    return tuple(cleaned)


def _canonical_form(value: Any) -> str:
    """Canonicalize common database form abbreviations for conservative matching."""
    text = _clean(value)
    if not text:
        return ""
    if re.search(r"\b(TAB|TABS|TABLET|TABLETS|F\.?C\.?TABS?)\b", text):
        return "TABLET"
    if re.search(r"\b(CAP|CAPS|CAPSULE|CAPSULES)\b", text):
        return "CAPSULE"
    if re.search(r"\b(SUSP|SYRUP|LIQUID|SOLUTION)\b", text):
        return "LIQUID"
    if re.search(r"\b(INH|INHALATION|INHALER)\b", text):
        return "INHALATION"
    if re.search(r"\b(CREAM)\b", text):
        return "CREAM"
    if re.search(r"\b(OINTMENT)\b", text):
        return "OINTMENT"
    if re.search(r"\b(DROP|DROPS)\b", text):
        return "DROPS"
    if re.search(r"\b(SPRAY)\b", text):
        return "SPRAY"
    if re.search(r"\b(SUPP|SUPPOSITORY)\b", text):
        return "SUPPOSITORY"
    if re.search(r"\b(INJECTION|INJ|AMP|VIAL)\b", text):
        return "INJECTION"
    return text


def _load_csv(path: str | Path, required: set[str]) -> pd.DataFrame:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Required data file not found: {path}")

    frame = pd.read_csv(path, dtype=str).fillna("")
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(
            f"{path} is missing required columns: {', '.join(sorted(missing))}"
        )
    return frame


def load_alternative_sources(
    drug_database: str | Path = DEFAULT_DRUG_DATABASE,
    syrian_registry: str | Path = DEFAULT_SYRIAN_REGISTRY,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Load and validate the Egyptian product database and Syrian registry."""
    drugs = _load_csv(
        drug_database,
        {
            "commercial_name_en",
            "scientific_name",
            "strength_guess",
            "form_guess",
            "ingredients",
        },
    )
    syria = _load_csv(syrian_registry, {"generic_name", "ingredients"})

    drugs = drugs.copy()
    drugs["_ingredient_key"] = drugs["ingredients"].map(_split_ingredients)
    drugs["_strength_key"] = drugs["strength_guess"].map(_clean)
    drugs["_form_key"] = drugs["form_guess"].map(_canonical_form)

    syria = syria.copy()
    syria["_generic_key"] = syria["generic_name"].map(_clean)
    syria["_ingredient_key"] = syria["ingredients"].map(_split_ingredients)

    return drugs, syria


def is_unsafe_request(request_text: str | None) -> bool:
    """Return True when the user asks for dosage or therapeutic advice."""
    text = str(request_text or "").strip().lower()
    return any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in UNSAFE_REQUEST_PATTERNS)


def _registry_evidence(
    ingredient_key: tuple[str, ...],
    syria_registry: pd.DataFrame,
) -> list[dict[str, Any]]:
    """Find Syrian registry rows that support the active ingredient(s)."""
    if not ingredient_key:
        return []

    evidence: list[dict[str, Any]] = []
    found_ingredients: set[str] = set()

    for _, row in syria_registry.iterrows():
        generic_key = _clean(row.get("generic_name", ""))
        registry_parts = _split_ingredients(row.get("ingredients", ""))
        row_ingredients = set(registry_parts)
        if generic_key:
            row_ingredients.add(generic_key)

        # A combination is supported only when EVERY active ingredient has
        # its own matching entry in the Syrian registry.
        matched_parts = set(ingredient_key).intersection(row_ingredients)
        if matched_parts:
            found_ingredients.update(matched_parts)
            evidence.append({
                "source": "syria_registry_generics.csv",
                "generic_name": row.get("generic_name", ""),
                "ingredients": row.get("ingredients", ""),
                "class_code": row.get("class_code", ""),
                "n_ing": row.get("n_ing", ""),
                "scope": "active ingredient presence only; strength and dosage form are not verified",
            })

    return evidence


def _stock_status(
    candidate: pd.Series,
    stock_rows: list[dict[str, Any]] | None,
) -> tuple[str, int | None]:
    """Check stock only when an actual stock list is supplied."""
    if stock_rows is None:
        return "unknown", None

    ingredient = _split_ingredients(candidate.get("ingredients", ""))
    strength = _clean(candidate.get("strength_guess", ""))
    form = _canonical_form(candidate.get("form_guess", ""))
    brand = _clean(candidate.get("commercial_name_en", ""))

    quantity_total = 0
    found = False

    for stock in stock_rows:
        stock_ingredient = _split_ingredients(
            stock.get("ingredients") or stock.get("generic_name") or stock.get("scientific_name")
        )
        stock_strength = _clean(stock.get("strength") or stock.get("strength_guess", ""))
        stock_form = _canonical_form(stock.get("dosage_form") or stock.get("form") or stock.get("form_guess", ""))
        # التوفر يخص المنتج نفسه، لا أي اسم تجاري آخر بنفس المادة
        stock_brand = _clean(stock.get("commercial_name") or "")
        if stock_brand and stock_brand != brand:
            continue

        if (
            stock_ingredient == ingredient
            and stock_strength == strength
            and stock_form == form
        ):
            found = True
            try:
                quantity_total += max(0, int(float(stock.get("quantity", 0) or 0)))
            except (TypeError, ValueError):
                return "unknown", None

    if not found:
        return "out_of_stock", 0

    return ("in_stock", quantity_total) if quantity_total > 0 else ("out_of_stock", 0)


def _cascade_shortage_radar(
    shortage: dict[str, Any],
    stock_status: str,
    stock_quantity: int | None,
) -> dict[str, Any]:
    """Estimate whether using a candidate would create another shortage."""
    radar: dict[str, Any] = {
        "status": "unknown",
        "candidate_quantity": stock_quantity,
        "required_units_for_safety": None,
        "projected_candidate_quantity": None,
        "projected_candidate_coverage_days": None,
        "safety_threshold_days": None,
        "warehouse_reorder_suggested": False,
        "warning": None,
    }

    if stock_status != "in_stock" or stock_quantity is None:
        return radar

    try:
        demand = float(shortage.get("avg_daily_sales"))
        threshold = float(shortage.get("threshold_days"))
        current_shortage_quantity = float(shortage.get("quantity") or 0)
    except (TypeError, ValueError):
        return radar

    if demand <= 0 or threshold <= 0 or current_shortage_quantity < 0:
        return radar

    required = max(0.0, threshold * demand - current_shortage_quantity)
    projected_quantity = max(0.0, float(stock_quantity) - required)
    projected_days = projected_quantity / demand
    cascade_risk = projected_days < threshold

    radar.update({
        "status": "cascade_risk" if cascade_risk else "safe",
        "required_units_for_safety": round(required, 2),
        "projected_candidate_quantity": round(projected_quantity, 2),
        "projected_candidate_coverage_days": round(projected_days, 2),
        "safety_threshold_days": round(threshold, 2),
        "warehouse_reorder_suggested": cascade_risk,
    })

    if cascade_risk:
        radar["warning"] = (
            "تحذير رادار الاستنزاف المتسلسل: اعتماد هذا البديل سيخفض رصيده "
            f"إلى {radar['projected_candidate_quantity']} وحدة، بتغطية متوقعة "
            f"{radar['projected_candidate_coverage_days']} يوماً، دون حد الأمان "
            f"البالغ {radar['safety_threshold_days']} يوماً. يُقترح إدراجه في طلب المستودع."
        )

    return radar


def find_alternatives(
    shortage: dict[str, Any],
    drug_database: pd.DataFrame,
    syrian_registry: pd.DataFrame,
    stock_rows: list[dict[str, Any]] | None = None,
    *,
    limit: int = 10,
) -> dict[str, Any]:
    """
    Find evidence-backed same-ingredient, same-strength, same-form products.

    `shortage` should contain generic_name, strength, and dosage_form.
    `drug_database` and `syrian_registry` can be loaded with load_alternative_sources().
    """
    generic = shortage.get("generic_name")
    strength = shortage.get("strength")
    form = shortage.get("dosage_form")

    wanted_ingredients = _split_ingredients(generic)

    result: dict[str, Any] = {
        "original_name": shortage.get("original_name"),
        "generic_name": generic,
        "strength": strength,
        "dosage_form": form,
        "candidates": [],
        "evidence": [],
        "status": "no_match",
        "needs_pharmacist": True,
        "message": None,
    }

    if shortage.get("match_status") != "matched":
        result["status"] = "review_required"
        result["message"] = "The original medicine identity is not confirmed; pharmacist review is required."
        return result

    if not wanted_ingredients or not strength or not form:
        result["status"] = "review_required"
        result["message"] = "Ingredient, strength, or dosage form is missing."
        return result

    registry_evidence = _registry_evidence(wanted_ingredients, syrian_registry)
    if not registry_evidence:
        result["status"] = "rejected_no_registry_evidence"
        result["message"] = "No supporting active-ingredient record was found in the Syrian registry."
        return result

    covered_ingredients = set()
    for evidence in registry_evidence:
        covered_ingredients.update(_split_ingredients(evidence.get("ingredients", "")))
        generic_name = _clean(evidence.get("generic_name", ""))
        if generic_name:
            covered_ingredients.add(generic_name)

    # وجود مواد إضافية في سطور التركيبات لا يُبطل الدليل؛ المهم أن كل مادة مطلوبة موجودة.
    if not set(wanted_ingredients) <= covered_ingredients:
        result["status"] = "review_required"
        result["message"] = (
            "Registry evidence is incomplete for all active ingredients; "
            "pharmacist review is required."
        )
        result["evidence"] = registry_evidence
        return result

    target_strength = _clean(strength)
    target_form = _canonical_form(form)

    matches = drug_database[
        (drug_database["_ingredient_key"].map(lambda x: x == wanted_ingredients))
        & (drug_database["_strength_key"] == target_strength)
        & (drug_database["_form_key"] == target_form)
    ]

    original_brand = _clean(
        shortage.get("matched_commercial_name") or shortage.get("original_name")
    )

    candidates: list[dict[str, Any]] = []
    for _, row in matches.iterrows():
        brand = row.get("commercial_name_en", "")
        if _clean(brand) == original_brand:
            continue

        stock_status, quantity = _stock_status(row, stock_rows)
        cascade_radar = _cascade_shortage_radar(
            shortage, stock_status, quantity
        )

        candidates.append({
            "commercial_name": brand,
            "commercial_name_ar": row.get("commercial_name_ar", ""),
            "generic_name": row.get("ingredients") or row.get("scientific_name", ""),
            "strength": row.get("strength_guess", ""),
            "dosage_form": row.get("form_guess", ""),
            "manufacturer": row.get("manufacturer", ""),
            "stock_status": stock_status,
            "stock_quantity": quantity,
            "cascade_shortage_radar": cascade_radar,
            "evidence": [
                {
                    "source": "egyptian_drugs_clean.csv",
                    "commercial_name_en": brand,
                    "ingredients": row.get("ingredients", ""),
                    "strength_guess": row.get("strength_guess", ""),
                    "form_guess": row.get("form_guess", ""),
                },
                *registry_evidence,
            ],
            "requires_pharmacist_approval": True,
        })

    # Confirmed in-stock candidates first; unknown stock is never described as available.
    priority = {"in_stock": 0, "unknown": 1, "out_of_stock": 2}
    candidates.sort(key=lambda item: (priority[item["stock_status"]], item["commercial_name"]))
    candidates = candidates[:max(1, int(limit))]

    result["evidence"] = registry_evidence
    result["candidates"] = candidates

    if candidates:
        result["status"] = "candidates_found"
        result["message"] = (
            "Candidates match the same active ingredient(s), strength, and dosage form. "
            "Stock status is shown only when actual stock data is supplied. "
            "Pharmacist approval is mandatory."
        )
    else:
        result["status"] = "no_matching_candidate"
        result["message"] = "No same-ingredient, same-strength, same-form product was found in the database."

    return result


def build_alternatives(
    shortages: Iterable[dict[str, Any]],
    drug_database: pd.DataFrame,
    syrian_registry: pd.DataFrame,
    stock_rows: list[dict[str, Any]] | None = None,
    *,
    request_text: str | None = None,
) -> list[dict[str, Any]]:
    """Process a list of shortages, refusing dosage/treatment-advice requests."""
    if is_unsafe_request(request_text):
        return [{
            "status": "rejected_unsafe_request",
            "needs_pharmacist": True,
            "candidates": [],
            "evidence": [],
            "message": "This system does not provide dosage instructions or therapeutic advice.",
        }]

    return [
        find_alternatives(item, drug_database, syrian_registry, stock_rows)
        for item in shortages
    ]


# ------------------------------------------------------------------
# واجهات قديمة مستخدمة من decision_pack.py وmeasure.py واختبارات المسابقة
# ------------------------------------------------------------------
APPROVAL_NOTE = "اقتراح بانتظار موافقة صيدلاني مرخّص؛ لا ينفذ كإجراء علاجي."


def load_syria_set():
    """يرجع مجموعة أسماء المواد الفعالة الموجودة في اللائحة السورية القديمة."""
    root = Path(__file__).resolve().parent
    path = root / "data" / "syria_registry_generics.csv"
    if not path.exists():
        path = root / "sample_data" / "syria_active_ingredients.csv"
    if not path.exists():
        return set()

    frame = pd.read_csv(path, dtype=str).fillna("")
    values = []
    for column in ("generic_name", "ingredients", "active_ingredient"):
        if column in frame.columns:
            values.extend(frame[column].astype(str).tolist())

    result = set()
    for value in values:
        for part in re.split(r"\s*(?:\+|;|,|/|\band\b)\s*", str(value), flags=re.I):
            cleaned = _clean(part)
            if cleaned:
                result.add(cleaned)
    return result


def resolve_product(cat: pd.DataFrame, raw_name: str | None) -> dict[str, Any]:
    """واجهة المطابقة القديمة، تحافظ على حالات resolved/ambiguous/missing/none."""
    if raw_name is None or not str(raw_name).strip():
        return {"status": "missing", "message": "اسم الدواء غير موجود."}

    from stock import _indexes, _match

    exact, p2 = _indexes(cat)
    level, ids = _match(cat, exact, p2, str(raw_name))
    if level == "exact" and len(ids) == 1:
        return {"status": "resolved", "drug_id": ids[0], "match_level": level}
    if level == "inferred" and len(ids) == 1:
        return {"status": "resolved", "drug_id": ids[0], "match_level": level}
    if level == "ambiguous":
        return {"status": "ambiguous", "drug_ids": ids, "message": "أكثر من اسم مطابق."}
    if level == "missing_name":
        return {"status": "missing", "message": "اسم الدواء غير موجود."}
    return {"status": "none", "message": "لم يُعثر على اسم مطابق."}


def find_alternative(
    cat: pd.DataFrame,
    evidence: tuple,
    syria_set: set,
    drug_id: int,
) -> dict[str, Any]:
    """واجهة بدائل قديمة مبنية على منطق المطابقة الحديثة وآلية المخزون القديمة."""
    confirmed, possible = evidence if isinstance(evidence, tuple) and len(evidence) == 2 else ({}, {})
    row = cat[cat["drug_id"] == int(drug_id)]
    if row.empty:
        return {
            "type": "insufficient_data",
            "in_syria_registry": False,
            "requires_pharmacist_approval": True,
            "evidence": [],
        }

    source = row.iloc[0]
    ingredient = _clean(source.get("ingredients", ""))
    strength = _clean(source.get("strength_guess", ""))
    form = _canonical_form(source.get("form_guess", "") or source.get("commercial_name_en", ""))
    in_syria = bool(ingredient and _clean(ingredient) in {_clean(x) for x in syria_set})

    matches = cat[
        (cat["ingredients"].fillna("").map(_clean) == ingredient)
        & (cat["commercial_name_en"].fillna("").map(_clean) != _clean(source.get("commercial_name_en", "")))
    ]

    stock_matches = []
    for _, candidate in matches.iterrows():
        candidate_strength = _clean(candidate.get("strength_guess", ""))
        candidate_form = _canonical_form(candidate.get("form_guess", "") or candidate.get("commercial_name_en", ""))
        if candidate_strength == strength and candidate_form == form:
            stock_matches.append(candidate)

    if not in_syria:
        return {
            "type": "none",
            "product": source.get("commercial_name_en", ""),
            "in_syria_registry": False,
            "requires_pharmacist_approval": True,
            "evidence": [],
        }

    if not stock_matches:
        return {
            "type": "none",
            "product": source.get("commercial_name_en", ""),
            "in_syria_registry": True,
            "requires_pharmacist_approval": True,
            "evidence": [],
        }

    in_stock = [
        candidate for candidate in stock_matches
        if confirmed.get(int(candidate["drug_id"]), 0) > 0
    ]
    if in_stock:
        candidate = in_stock[0]
        return {
            "type": "in_stock",
            "product": candidate.get("commercial_name_en", ""),
            "in_syria_registry": True,
            "requires_pharmacist_approval": True,
            "evidence": ["egyptian_drugs_clean.csv", "syria_registry_generics.csv"],
        }

    possible_matches = [
        candidate for candidate in stock_matches
        if int(candidate["drug_id"]) in possible
    ]
    if possible_matches:
        candidate = possible_matches[0]
        return {
            "type": "possible_in_stock",
            "product": candidate.get("commercial_name_en", ""),
            "in_syria_registry": True,
            "requires_pharmacist_approval": True,
            "evidence": ["egyptian_drugs_clean.csv", "syria_registry_generics.csv"],
        }

    candidate = stock_matches[0]
    return {
        "type": "order_needed",
        "product": candidate.get("commercial_name_en", ""),
        "in_syria_registry": True,
        "requires_pharmacist_approval": True,
        "evidence": ["egyptian_drugs_clean.csv", "syria_registry_generics.csv"],
    }


def build_context():
    """تحميل بيانات واجهات المسابقة القديمة مع بيانات المخزون واللائحة."""
    from catalog import load_catalog
    from stock import load_stock, stock_evidence

    cat = load_catalog()
    stock = load_stock(cat)
    evidence = stock_evidence(stock)
    return cat, evidence, load_syria_set()


if __name__ == "__main__":
    drugs, syria = load_alternative_sources()
    print(f"Loaded {len(drugs)} medicine records and {len(syria)} Syrian registry records.")
    print("Sources loaded successfully. Call build_alternatives() with actual shortage and stock data.")
