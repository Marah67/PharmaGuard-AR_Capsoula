

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt

from state import AgentState

from normalize import normalize_rows
from alternatives import load_alternative_sources, build_alternatives
from ingest import ingest_node as _ingest_impl
from coverage import coverage_node as _coverage_impl
from planner import make_plan, apply_plan

VALID_DECISIONS = {"approved", "rejected", "edited"}


# 0) تقسيم الهدف إلى خطة
def plan_node(state: AgentState) -> dict:
    print("0) plan: تقسيم الهدف إلى خطوات")
    plan = make_plan(state.get("goal", ""), state.get("threshold_days"))
    return {"plan": plan, "threshold_days": plan["threshold_days"], "excluded_items": []}


# 1) قراءة الملفات وتنظيفها
def ingest_node(state: AgentState) -> dict:
    return _ingest_impl(state)


# 2) توحيد أسماء الأدوية
def normalize_node(state: AgentState) -> dict:
    print("2) normalize: توحيد الأسماء")
    clean_rows = state.get("clean_rows", [])
    if not clean_rows:
        return {"normalized": []}
    normalized = normalize_rows(clean_rows)
    return {"normalized": normalized}


# 3) حساب أيام التغطية
def coverage_node(state: AgentState) -> dict:
    out = _coverage_impl(state)
    return {"shortages": apply_plan(out["shortages"], state.get("plan") or {})}


def _identified_stock(state: AgentState) -> list:
    """يضيف لصفوف المخزون هويتها (المادة/التركيز/الشكل) من نتيجة التوحيد المؤكدة فقط."""
    rows = state.get("clean_rows") or []
    norms = state.get("normalized") or []
    if len(rows) != len(norms):
        return rows
    out = []
    for row, norm in zip(rows, norms):
        if norm.get("match_status") == "matched":
            row = {**row, "ingredients": norm.get("generic_name"), "strength": norm.get("strength"),
                   "dosage_form": norm.get("dosage_form"), "commercial_name": norm.get("matched_commercial_name")}
        out.append(row)
    return out


# 4) البحث عن البدائل المطابقة
def alternatives_node(state: AgentState) -> dict:
    print("4) alternatives: البحث عن بدائل")

    drugs, syria = load_alternative_sources()

    all_items = state.get("shortages", [])
    # لا بدائل إلا لنقص فعلي موجود في المخزون
    real = [s for s in all_items if s.get("below_threshold", True)]

    results = build_alternatives(
        shortages=real,
        drug_database=drugs,
        syrian_registry=syria,
        stock_rows=_identified_stock(state) or state.get("stock_rows"),
        request_text=state.get("goal", ""),
    )

    if not any(r.get("status") == "rejected_unsafe_request" for r in results):
        for s in all_items:
            if not s.get("below_threshold", True):
                results.append({
                    "original_name": s.get("original_name"),
                    "status": "review_required",
                    "candidates": [],
                    "evidence": [],
                    "needs_pharmacist": True,
                    "message": s.get("review_reason") or "لم يثبت وجود نقص فعلي؛ لا يُقترح بديل.",
                })

    evidence = []
    for result in results:
        evidence.extend(result.get("evidence", []))
        for candidate in result.get("candidates", []):
            evidence.extend(candidate.get("evidence", []))

    return {
        "alternatives": results,
        "evidence": evidence,
    }


# 5) بوابة الأدلة
def evidence_gate_node(state: AgentState) -> dict:
    """يرفض الطلبات غير الآمنة أو البدائل التي لا تحمل أدلة كاملة."""
    print("5) evidence gate: فحص الأدلة")

    results = state.get("alternatives", [])
    checked_candidates = 0
    weak_evidence = 0

    if not results:
        return {
            "result": {
                "evidence_gate": "blocked",
                "message": "لا توجد نتائج لفحصها.",
            }
        }

    if any(item.get("status") == "rejected_unsafe_request" for item in results):
        return {"result": {"evidence_gate": "blocked",
                           "message": "تم رفض الطلب لأنه يتضمن جرعات أو نصائح علاجية."}}

    # البوابة تعمل لكل بديل على حدة: الضعيف يُحجب وحده ولا يوقف بقية الأصناف
    filtered = []
    for item in results:
        kept = []
        for candidate in item.get("candidates") or []:
            checked_candidates += 1
            evidence = candidate.get("evidence")
            if (isinstance(evidence, list) and evidence
                    and all(isinstance(r, dict) and r for r in evidence)
                    and candidate.get("requires_pharmacist_approval") is True):
                kept.append(candidate)
            else:
                weak_evidence += 1
        item = {**item, "candidates": kept}
        if not kept and item.get("status") == "candidates_found":
            item["status"] = "no_matching_candidate"
            item["message"] = "حُجب البديل لغياب أدلة كاملة."
        filtered.append(item)

    with_candidates = sum(1 for item in filtered if item["candidates"])
    # لا شيء يُعرض على الصيدلاني: كل المرشحين ضعفاء ولا توجد حالة "دون بديل" صريحة
    explicit = {"no_matching_candidate", "review_required", "rejected_no_registry_evidence"}
    if not with_candidates and not any(item.get("status") in explicit for item in results):
        return {"result": {"evidence_gate": "blocked", "checked_candidates": checked_candidates,
                           "weak_evidence": weak_evidence,
                           "message": "لا توجد بدائل مؤهلة بالأدلة للمراجعة."}}

    return {
        "alternatives": filtered,
        "result": {
            "evidence_gate": "passed",
            "checked_candidates": checked_candidates,
            "weak_evidence": weak_evidence,
            "message": (
                f"أصناف لها بديل بأدلة: {with_candidates}. "
                f"أصناف دون بديل أو تحتاج مراجعة: {len(filtered) - with_candidates}."
            ),
        },
    }


def route_after_evidence(state: AgentState) -> str:
    gate_status = state.get("result", {}).get("evidence_gate")
    return "approval_node" if gate_status == "passed" else END


# 6) موافقة الصيدلاني: توقف حقيقي
def approval_node(state: AgentState) -> dict:
    """يوقف الوكيل فعلياً (interrupt) حتى يصل قرار بشري."""
    print("6) approval: بانتظار موافقة الصيدلاني")

    decision = interrupt({
        "type": "pharmacist_approval",
        "message": "راجع البدائل والأدلة ثم اختر: موافق / رفض / تعديل",
        "alternatives": state.get("alternatives", []),
        "evidence_gate": state.get("result", {}),
        "shortages": state.get("shortages", []),
    })

    if isinstance(decision, dict):
        choice = str(decision.get("decision", "")).strip().lower()
        approver = str(decision.get("approver", "")).strip()
        chat_id = str(decision.get("chat_id", "") or state.get("chat_id", "")).strip()
        rejection_reason = str(decision.get("rejection_reason", "")).strip()
    else:
        choice = str(decision or "").strip().lower()
        approver = ""
        chat_id = str(state.get("chat_id", "")).strip()
        rejection_reason = ""

    if choice == "approved" and not approver:
        choice = "pending"

    if choice == "rejected" and not rejection_reason:
        choice = "pending"

    if choice not in VALID_DECISIONS:
        choice = "pending"

    result = dict(state.get("result", {}))
    result["approver"] = approver or None
    if rejection_reason:
        result["rejection_reason"] = rejection_reason
    if chat_id:
        result["chat_id"] = chat_id

    # الرفض والتعديل يُسجَّلان أيضاً (القرار + الوقت + الاسم)
    if choice in ("rejected", "edited"):
        try:
            import db as dbmod
            db_path = os.environ.get("PHARMA_DB", "pharmaguard.db")
            dbmod.init_db(db_path)
            dbmod.log_decision(
                item_code=None, decision=choice,
                approver=approver or "(لم يُذكر الاسم)",
                item_name="(كل الطلب)",
                details=(
                    f"قرار على مستوى الطلب كاملاً. سبب الرفض: {rejection_reason}"
                    if choice == "rejected"
                    else "قرار على مستوى الطلب كاملاً"
                ),
                path=db_path,
            )
            result["db_logged"] = 1
        except Exception as e:  # لا نُسقط الوكيل بسبب السجل
            result["db_error"] = str(e)

    excluded = list(state.get("excluded_items") or [])
    if isinstance(decision, dict) and "excluded" in decision:
        excluded = list(decision.get("excluded") or [])

    return {"approval": choice, "result": result, "excluded_items": excluded,
            "chat_id": chat_id or state.get("chat_id")}


def route_after_approval(state: AgentState) -> str:
    if state.get("approval") == "approved":
        return "action_node"
    # التعديل يعيد الوكيل إلى التوقف: لا إرسال إلا بموافقة صريحة بعده
    return "approval_node" if state.get("approval") == "edited" else END


def _build_decision_rows(state: AgentState) -> list[dict]:
    """تحويل alternatives + shortages إلى صفوف يفهمها notify."""
    rows = []
    alt_by_name = {}
    for item in state.get("alternatives", []):
        key = str(item.get("original_name") or "").strip().lower()
        alt_by_name[key] = item

    all_shortages = state.get("shortages") or []
    excluded = set(state.get("excluded_items") or [])
    # طلب المخزون يضم النواقص الفعلية فقط، لا كل صنف يحتاج تأكيد اسمه
    shortages = [s for s in all_shortages
                 if s.get("below_threshold", True) and s.get("original_name") not in excluded]
    if not all_shortages:
        # إن لم توجد نواقص محسوبة، ابنِ من البدائل مباشرة
        for item in state.get("alternatives", []):
            cands = item.get("candidates") or []
            first = cands[0] if cands else {}
            status = "alternative" if cands else "no_alternative"
            if item.get("status") in ("review_required", "rejected_no_registry_evidence"):
                status = "needs_review"
            rows.append({
                "item": item.get("original_name"),
                "coverage_days": None,
                "status": status,
                "alternative": first.get("commercial_name", ""),
                "active_ingredient": item.get("generic_name") or first.get("generic_name", ""),
                "strength": item.get("strength") or first.get("strength", ""),
                "form": item.get("dosage_form") or first.get("dosage_form", ""),
                "evidence": "; ".join(
                    e.get("source", "") for e in (first.get("evidence") or item.get("evidence") or [])
                ),
                "confidence": "",
                "note": item.get("message") or "",
                "cascade_warning": (
                    first.get("cascade_shortage_radar", {}).get("warning") or ""
                ),
            })
        return rows

    for s in shortages:
        key = str(s.get("original_name") or "").strip().lower()
        item = alt_by_name.get(key, {})
        cands = item.get("candidates") or []
        first = cands[0] if cands else {}
        if cands:
            status = "alternative"
        elif item.get("status") in ("review_required", "rejected_no_registry_evidence", "no_matching_candidate"):
            status = "needs_review" if item.get("status") == "review_required" else "no_alternative"
        elif s.get("match_status") in ("unmatched", "review_required"):
            status = "needs_review"
        else:
            status = "no_alternative"

        rows.append({
            "item": s.get("original_name"),
            "coverage_days": s.get("coverage_days"),
            "status": status,
            "alternative": first.get("commercial_name", ""),
            "active_ingredient": s.get("generic_name") or item.get("generic_name") or first.get("generic_name", ""),
            "strength": s.get("strength") or item.get("strength") or first.get("strength", ""),
            "form": s.get("dosage_form") or item.get("dosage_form") or first.get("dosage_form", ""),
            "evidence": "; ".join(
                e.get("source", "") for e in (first.get("evidence") or item.get("evidence") or [])
            ),
            "confidence": s.get("confidence") or "",
            "note": item.get("message") or s.get("review_reason") or "",
            "cascade_warning": (
                first.get("cascade_shortage_radar", {}).get("warning") or ""
            ),
        })
    return rows


# 7) تنفيذ الإجراء (Excel + Telegram + تسجيل القرار)
def action_node(state: AgentState) -> dict:
    if state.get("approval") != "approved":
        result = dict(state.get("result", {}))
        result["action"] = "blocked_no_approval"
        return {"result": result}

    print("7) action: Excel + Telegram + تسجيل القرار")

    result = dict(state.get("result", {}))
    approver = result.get("approver") or ""
    chat_id = (
        result.get("chat_id")
        or state.get("chat_id")
        or os.environ.get("TELEGRAM_CHAT_ID", "")
    )

    rows = _build_decision_rows(state)

    # Excel
    excel_path = None
    try:
        from notify import build_request_excel, build_message_ar, dispatch_approved_action
        out_dir = Path("outbox")
        out_dir.mkdir(exist_ok=True)
        excel_path = str(out_dir / "request_alternatives.xlsx")
        build_request_excel(rows, excel_path)
        result["excel_path"] = excel_path
    except Exception as e:
        result["excel_error"] = str(e)

    # تسجيل القرار في SQLite
    try:
        import db as dbmod
        db_path = os.environ.get("PHARMA_DB", "pharmaguard.db")
        dbmod.init_db(db_path)
        logged = 0
        for r in rows:
            try:
                dbmod.log_decision(
                    item_code=None,
                    decision="approved",
                    approver=approver,
                    item_name=r.get("item"),
                    details=str({
                        "alternative": r.get("alternative"),
                        "status": r.get("status"),
                        "coverage_days": r.get("coverage_days"),
                    }),
                    path=db_path,
                )
                logged += 1
            except Exception as row_err:
                result.setdefault("db_row_errors", []).append(str(row_err))
        result["db_logged"] = logged
    except Exception as e:
        result["db_error"] = str(e)

    # Telegram
    try:
        from notify import build_message_ar, dispatch_approved_action
        text = build_message_ar(rows, approver)
        if chat_id:
            out = dispatch_approved_action(
                chat_id=chat_id,
                text=text,
                approved=True,
                approver=approver,
                excel_path=excel_path,
            )
            result["telegram"] = out
            result["action"] = out.get("status", "sent")
        else:
            # بدون chat_id: نحفظ محلياً فقط
            from notify import queue_locally
            path = queue_locally(
                chat_id="pending",
                text=text,
                excel_path=excel_path,
                reason="no chat_id provided",
                approver=approver,
            )
            result["telegram"] = {
                "status": "queued_local",
                "outbox": path,
                "user_message": f"لا يوجد chat_id. حُفظ الطلب محلياً في {path}",
            }
            result["action"] = "queued_local_no_chat_id"
    except Exception as e:
        result["telegram_error"] = str(e)
        result["action"] = "partial_excel_db_only"

    return {"result": result}


def build_graph(checkpointer=None):
    """checkpointer مطلوب لـ interrupt (يحفظ حالة التوقف)."""
    g = StateGraph(AgentState)

    steps = [
        ("plan_node", plan_node),
        ("ingest_node", ingest_node),
        ("normalize_node", normalize_node),
        ("coverage_node", coverage_node),
        ("alternatives_node", alternatives_node),
        ("evidence_gate_node", evidence_gate_node),
        ("approval_node", approval_node),
        ("action_node", action_node),
    ]

    for name, fn in steps:
        g.add_node(name, fn)

    g.add_edge(START, "plan_node")
    g.add_edge("plan_node", "ingest_node")
    g.add_edge("ingest_node", "normalize_node")
    g.add_edge("normalize_node", "coverage_node")
    g.add_edge("coverage_node", "alternatives_node")
    g.add_edge("alternatives_node", "evidence_gate_node")

    g.add_conditional_edges("evidence_gate_node", route_after_evidence)
    g.add_conditional_edges("approval_node", route_after_approval)
    g.add_edge("action_node", END)

    return g.compile(checkpointer=checkpointer or MemorySaver())


if __name__ == "__main__":
    from langgraph.types import Command

    app = build_graph()
    config = {"configurable": {"thread_id": "demo-1"}}

    app.invoke(
        {
            "goal": "اكشف النواقص واقترح بدائل مطابقة",
        },
        config,
    )

    paused = app.get_state(config).next
    print("متوقف عند:", paused)

    if paused:
        app.invoke(
            Command(resume={"decision": "approved", "approver": "صيدلاني تجريبي"}),
            config,
        )
        final = app.get_state(config).values
        print("approval:", final.get("approval"))
        print("action:", final.get("result", {}).get("action"))
        print("excel:", final.get("result", {}).get("excel_path"))
