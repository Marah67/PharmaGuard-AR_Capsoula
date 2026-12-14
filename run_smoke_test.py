"""اختبار دخان غير تفاعلي للمسار الكامل."""
import os
from langgraph.types import Command
from agent import build_graph

def main():
    import sys
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    os.environ.setdefault("PHARMA_DB", "pharmaguard_smoke.db")
    app = build_graph()
    config = {"configurable": {"thread_id": "smoke"}}
    app.invoke({
        "goal": "اكشف النواقص واقترح بدائل مطابقة",
        "shortages": [{
            "original_name": "AMLODIPINE 5 MG TABLET",
            "matched_commercial_name": "AMLODIPINE 5 MG TABLET",
            "generic_name": "AMLODIPINE",
            "strength": "5 MG",
            "dosage_form": "TABLET",
            "match_status": "matched",
            "coverage_days": 2.0,
            "quantity": 10.0,
            "confidence": 1.0,
        }],
    }, config)
    st = app.get_state(config)
    assert st.next == ("approval_node",), f"expected pause at approval, got {st.next}"
    vals = st.values
    assert vals.get("result", {}).get("evidence_gate") == "passed"
    assert any((a.get("candidates") or []) for a in (vals.get("alternatives") or [])), "no candidates found"
    app.invoke(Command(resume={"decision": "approved", "approver": "Smoke Tester"}), config)
    final = app.get_state(config).values
    assert final.get("approval") == "approved"
    result = final.get("result") or {}
    assert result.get("excel_path"), "excel not created"
    assert result.get("action") in ("queued_local_no_chat_id", "sent", "queued_local", "partial_excel_db_only")
    print("SMOKE OK")
    print("  shortages:", len(vals.get("shortages") or []))
    print("  candidates items:", sum(1 for a in vals.get("alternatives") or [] if a.get("candidates")))
    print("  excel:", result.get("excel_path"))
    print("  action:", result.get("action"))
    print("  db_logged:", result.get("db_logged"))

if __name__ == "__main__":
    main()
