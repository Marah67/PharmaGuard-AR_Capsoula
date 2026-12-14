# -*- coding: utf-8 -*-
"""approval_gate.py - PharmaGuard-AR (العضو ج)

نقطة الموافقة المنفَّذة (ليست موصوفة فقط).

التدفق:
  1) safety_gate على الهدف
  2) build_packs
  3) awaiting_approval=True  ← هنا يتوقف المسار (interrupt في LangGraph)
  4) بعد resume بموافقات صريحة → notify.execute_after_approval

الواجهة Streamlit (decision_ui.py) تستخدم نفس المنطق بدون graph.
ربط interrupt الحقيقي يتم مع state.py / graph من العضوين ب و د:
  from langgraph.types import interrupt
  decision = interrupt({"packs": packs, "prompt": "وافق أو ارفض"})
"""
from __future__ import annotations

from typing import Any

from decision_pack import build_packs, summarize
from notify import execute_after_approval
from safety_gate import gate as safety_gate


def prepare_decision_packs(goal: str = "", free_notes: str = "", report=None) -> dict[str, Any]:
    """قبل نقطة الموافقة: سلامة + حزم. لا إرسال هنا."""
    sg = safety_gate(goal, free_notes)
    if not sg["allowed"]:
        return {
            "blocked": True,
            "reason": sg["refusal"],
            "message": sg["note"],
            "packs": [],
            "summary": {},
            "awaiting_approval": False,
            "approvals": {},
        }

    packs = build_packs(report=report)
    return {
        "blocked": False,
        "reason": None,
        "message": None,
        "packs": packs,
        "summary": summarize(packs),
        "awaiting_approval": True,
        "approvals": {},
    }


def apply_approvals(
    packs: list[dict],
    approvals: dict,
    chat_id: str,
    pharmacist_name: str = "pharmacist",
) -> dict[str, Any]:
    """بعد «موافق» فقط — Excel + Telegram + SQLite."""
    if not any(v == "approve" for v in (approvals or {}).values()):
        return {
            "executed": False,
            "error": "لا موافقات — لم يُرسل شيء",
            "n_approved": 0,
        }
    result = execute_after_approval(
        packs,
        approvals,
        chat_id=chat_id,
        pharmacist_name=pharmacist_name,
    )
    return {
        "executed": result.get("ok", False),
        "n_approved": result.get("n_approved", 0),
        "n_logged": result.get("n_logged", 0),
        "excel_path": result.get("excel_path"),
        "telegram": result.get("telegram"),
        "error": result.get("error"),
        "fallback_note": result.get("fallback_note"),
        "db_path": result.get("db_path"),
    }


if __name__ == "__main__":
    out = prepare_decision_packs(goal="غطِّ النواقص واقترح بدائل مطابقة")
    print("blocked:", out["blocked"], "| awaiting:", out["awaiting_approval"], "| n:", out["summary"].get("n_packs"))
    out2 = prepare_decision_packs(goal="ما جرعة الأموكسيسيلين؟")
    print("blocked (dose):", out2["blocked"])
