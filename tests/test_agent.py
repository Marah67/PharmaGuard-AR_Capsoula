
"""Tests for PharmaGuard-AR evidence gate and approval routing."""

from agent import (
    evidence_gate_node,
    route_after_evidence,
    route_after_approval,
)


def valid_candidate():
    return {
        "commercial_name": "TEST MEDICINE",
        "requires_pharmacist_approval": True,
        "evidence": [
            {
                "source": "egyptian_drug_database",
                "record": {"generic_name": "TEST"},
            },
            {
                "source": "syrian_registry",
                "record": {"generic_name": "TEST"},
            },
        ],
    }


def make_state(candidates=None, alternatives=None):
    if alternatives is None:
        alternatives = [
            {
                "status": "success",
                "candidates": candidates if candidates is not None else [],
            }
        ]

    return {
        "alternatives": alternatives,
        "result": {},
    }


# ==========================================
# 1. Evidence Gate Tests
# ==========================================

def test_gate_blocks_when_alternatives_are_missing():
    state = make_state(alternatives=[])
    result = evidence_gate_node(state)
    assert result["result"]["evidence_gate"] == "blocked"


def test_gate_blocks_when_there_are_no_candidates():
    state = make_state(candidates=[])
    result = evidence_gate_node(state)
    assert result["result"]["evidence_gate"] == "blocked"


def test_gate_blocks_candidate_without_evidence():
    candidate = valid_candidate()
    candidate["evidence"] = []
    state = make_state(candidates=[candidate])
    result = evidence_gate_node(state)
    assert result["result"]["evidence_gate"] == "blocked"


def test_gate_blocks_candidate_with_empty_evidence_record():
    candidate = valid_candidate()
    candidate["evidence"] = [{}, {}]
    state = make_state(candidates=[candidate])
    result = evidence_gate_node(state)
    assert result["result"]["evidence_gate"] == "blocked"


def test_gate_blocks_candidate_without_pharmacist_approval_flag():
    candidate = valid_candidate()
    candidate["requires_pharmacist_approval"] = False
    state = make_state(candidates=[candidate])
    result = evidence_gate_node(state)
    assert result["result"]["evidence_gate"] == "blocked"


def test_gate_passes_candidate_with_valid_evidence():
    state = make_state(candidates=[valid_candidate()])
    result = evidence_gate_node(state)
    assert result["result"]["evidence_gate"] == "passed"


# ==========================================
# 2. Routing After Evidence Gate
# ==========================================

def test_route_sends_to_approval_when_gate_passed():
    state = {"result": {"evidence_gate": "passed"}}
    assert route_after_evidence(state) == "approval_node"


def test_route_ends_when_gate_blocked():
    state = {"result": {"evidence_gate": "blocked"}}
    assert route_after_evidence(state) == "__end__"


def test_route_ends_when_gate_result_missing():
    state = {"result": {}}
    assert route_after_evidence(state) == "__end__"


# ==========================================
# 3. Routing After Pharmacist Decision
# ==========================================

def test_approved_request_goes_to_action():
    state = {"approval": "approved"}
    assert route_after_approval(state) == "action_node"


def test_rejected_request_does_not_go_to_action():
    state = {"approval": "rejected"}
    assert route_after_approval(state) == "__end__"


def test_pending_or_missing_approval_does_not_go_to_action():
    assert route_after_approval({"approval": "pending"}) == "__end__"
    assert route_after_approval({}) == "__end__"
