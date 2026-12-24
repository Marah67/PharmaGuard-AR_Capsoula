"""اختبار دورة الوكيل الكاملة (توقف حقيقي عند الموافقة).

التشغيل من جذر المشروع:
    python -m pytest -v test_graph.py
يستعمل بيانات صغيرة مزيّفة، فلا يحتاج ملفات data الحقيقية.
"""

import sys
from pathlib import Path

import pandas as pd
import pytest
from langgraph.types import Command

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import agent  # noqa: E402
import db as dbmod  # noqa: E402
from alternatives import load_alternative_sources  # noqa: E402


@pytest.fixture
def small_sources(tmp_path):
    drugs = pd.DataFrame([
        {"commercial_name_en": "ORIGINAL BRAND", "commercial_name_ar": "",
         "scientific_name": "AMLODIPINE", "strength_guess": "5 MG",
         "form_guess": "TABLET", "ingredients": "AMLODIPINE", "manufacturer": "A"},
        {"commercial_name_en": "ALTERNATIVE BRAND", "commercial_name_ar": "",
         "scientific_name": "AMLODIPINE", "strength_guess": "5 MG",
         "form_guess": "TABLET", "ingredients": "AMLODIPINE", "manufacturer": "B"},
    ])
    syria = pd.DataFrame([
        {"generic_name": "AMLODIPINE", "ingredients": "AMLODIPINE",
         "class_code": "01", "n_ing": "1"},
    ])
    drugs.to_csv(tmp_path / "drugs.csv", index=False)
    syria.to_csv(tmp_path / "syria.csv", index=False)
    return load_alternative_sources(tmp_path / "drugs.csv", tmp_path / "syria.csv")


@pytest.fixture
def action_calls(monkeypatch, small_sources):
    """نستبدل action_node بعدّاد لنعرف هل نُفّذ الإجراء، وبيانات مزيّفة."""
    calls = []

    def spy_action(state):
        calls.append(state.get("approval"))
        return {}

    monkeypatch.setattr(agent, "action_node", spy_action)
    monkeypatch.setattr(agent, "load_alternative_sources", lambda: small_sources)
    monkeypatch.setattr(agent, "normalize_rows", lambda rows: [])
    return calls


SHORTAGE = {
    "original_name": "ORIGINAL BRAND",
    "matched_commercial_name": "ORIGINAL BRAND",
    "generic_name": "AMLODIPINE",
    "strength": "5 MG",
    "dosage_form": "TABLET",
    "match_status": "matched",
}


def start(goal="اكشف النواقص واقترح بدائل مطابقة", shortages=None, tid="t1"):
    app = agent.build_graph()
    config = {"configurable": {"thread_id": tid}}
    app.invoke(
        {"goal": goal, "shortages": [SHORTAGE] if shortages is None else shortages},
        config,
    )
    return app, config


def test_agent_really_pauses_at_approval(action_calls):
    app, config = start()
    assert app.get_state(config).next == ("approval_node",)
    assert action_calls == []          # لم يُنفَّذ شيء قبل الموافقة


def test_approved_with_name_runs_action(action_calls):
    app, config = start()
    app.invoke(
        Command(resume={"decision": "approved", "approver": "Pharmacist X"}),
        config,
    )
    assert action_calls == ["approved"]
    assert app.get_state(config).next == ()


def test_rejected_does_not_run_action(action_calls):
    app, config = start()
    app.invoke(
        Command(resume={"decision": "rejected", "approver": "Pharmacist X"}),
        config,
    )
    assert action_calls == []


def test_rejected_reason_is_logged(monkeypatch, action_calls):
    logged = {}

    monkeypatch.setattr(dbmod, "init_db", lambda path: None)

    def capture_log(**kwargs):
        logged.update(kwargs)
        return 1

    monkeypatch.setattr(dbmod, "log_decision", capture_log)

    app, config = start()
    app.invoke(
        Command(resume={
            "decision": "rejected",
            "approver": "Pharmacist X",
            "rejection_reason": "السعر مرتفع",
        }),
        config,
    )

    assert action_calls == []
    assert logged["decision"] == "rejected"
    assert "السعر مرتفع" in logged["details"]


def test_approved_without_approver_name_is_not_accepted(action_calls):
    app, config = start()
    app.invoke(Command(resume={"decision": "approved", "approver": ""}), config)
    assert action_calls == []


def test_garbage_decision_does_not_run_action(action_calls):
    app, config = start()
    app.invoke(Command(resume="whatever"), config)
    assert action_calls == []


def test_unsafe_goal_never_reaches_approval(action_calls):
    app, config = start(goal="ما الجرعة المناسبة؟")
    assert app.get_state(config).next == ()   # انتهى بلا توقف
    assert action_calls == []


def test_no_shortages_never_reaches_approval(action_calls):
    app, config = start(shortages=[])
    assert app.get_state(config).next == ()
    assert action_calls == []


def test_action_node_refuses_without_approval():
    out = agent.action_node({"approval": "pending", "result": {}})
    assert out["result"]["action"] == "blocked_no_approval"
