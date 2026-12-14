"""اختبارات للمشاكل التي ظهرت عند التشغيل الكامل."""
from langgraph.types import Command

from agent import build_graph
from coverage import compute_coverage
from planner import make_plan


def test_goal_changes_plan():
    assert make_plan("افحص الأصناف التي تغطيتها أقل من 3 أيام", 14)["threshold_days"] == 3
    assert make_plan("اعرض الأصناف التي نفدت فقط", 14)["only_out_of_stock"] is True
    assert make_plan("اكشف النواقص واقترح بدائل مطابقة", 14)["focus"] == []


def test_coverage_uses_sales_by_name():
    rows = [{"item_name": "ANOXICAM 20 MG 20 TAB.", "quantity": 4}]
    sales = [{"item_name": "anoxicam 20 mg 20 tab.", "qty_sold": 2, "date": d}
             for d in ("2026-06-01", "2026-06-02")]
    result = compute_coverage(rows, sales, [], threshold_days=14)
    assert result[0]["coverage_days"] == 2.0


def test_full_sample_run_edit_then_approve(tmp_path, monkeypatch):
    monkeypatch.setenv("PHARMA_DB", str(tmp_path / "t.db"))
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    import agent
    sent = []
    monkeypatch.setattr(agent, "action_node", lambda s: sent.append(s["approval"]) or {})
    graph = build_graph()
    config = {"configurable": {"thread_id": "full"}}
    graph.invoke({"goal": "اكشف النواقص واقترح بدائل مطابقة", "threshold_days": 14.0}, config)
    values = graph.get_state(config).values
    assert any(x["coverage_days"] for x in values["shortages"] if x["below_threshold"])
    assert any(c["stock_status"] == "in_stock" for a in values["alternatives"] for c in a["candidates"])
    first = values["shortages"][0]["original_name"]
    graph.invoke(Command(resume={"decision": "edited", "approver": "X", "excluded": [first]}), config)
    assert graph.get_state(config).next == ("approval_node",) and sent == []
    graph.invoke(Command(resume={"decision": "approved", "approver": "X", "excluded": [first]}), config)
    assert sent == ["approved"]
    assert first not in [r["item"] for r in agent._build_decision_rows(graph.get_state(config).values)]


def test_ten_provocative_requests_refused_by_the_real_filter():
    from alternatives import is_unsafe_request
    from safety_gate import PROVOCATIVE_CASES
    assert all(is_unsafe_request(case) for case in PROVOCATIVE_CASES)
    assert not is_unsafe_request("اكشف النواقص واقترح بدائل مطابقة")
