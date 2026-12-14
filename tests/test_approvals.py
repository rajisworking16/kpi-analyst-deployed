"""Approval state machine and store, including the audit log."""

from __future__ import annotations

import pytest

from app.approvals import (
    ApprovalError,
    ApprovalStore,
    PermissionDenied,
    Role,
    Status,
    next_status,
)


def payload(passed: bool = True) -> dict:
    return {"question": "What was revenue?", "draft": "x", "refusal": None,
            "citation": {"passed": passed}}


@pytest.fixture()
def store(tmp_path) -> ApprovalStore:
    return ApprovalStore(tmp_path / "app.sqlite")


# --- pure state machine ------------------------------------------------------------

def _next(current=Status.PENDING, action="approve", role=Role.REVIEWER, actor="rev",
          asked_by="ana", passed=True):
    return next_status(current, action, role=role, actor=actor, asked_by=asked_by,
                       citation_passed=passed)


def test_pending_can_be_approved_or_rejected():
    assert _next() == Status.APPROVED
    assert _next(action="reject") == Status.REJECTED


@pytest.mark.parametrize("final", [Status.APPROVED, Status.REJECTED])
def test_final_states_do_not_move(final):
    with pytest.raises(ApprovalError, match="already"):
        _next(current=final)


def test_failed_citation_check_cannot_be_approved_but_can_be_rejected():
    with pytest.raises(ApprovalError, match="citation"):
        _next(passed=False)
    assert _next(action="reject", passed=False) == Status.REJECTED


@pytest.mark.parametrize("role", [Role.ANALYST, Role.STAKEHOLDER])
def test_only_reviewers_decide(role):
    with pytest.raises(PermissionDenied):
        _next(role=role)


def test_reviewer_cannot_approve_own_question():
    with pytest.raises(ApprovalError, match="own"):
        _next(actor="ana", asked_by="ana")


# --- store -------------------------------------------------------------------------

def test_submit_then_approve_writes_audit_rows(store):
    aid = store.submit(payload(), "ana", Role.ANALYST)
    assert store.get(aid)["status"] == Status.PENDING
    out = store.decide(aid, "approve", "rev", Role.REVIEWER, note="looks right")
    assert out["status"] == Status.APPROVED and out["decided_by"] == "rev"
    actions = [(r["actor"], r["action"]) for r in store.audit_rows(aid)]
    assert actions == [("ana", "submit"), ("rev", "approve")]


def test_denied_decision_is_audited_and_changes_nothing(store):
    aid = store.submit(payload(passed=False), "ana", Role.ANALYST)
    with pytest.raises(ApprovalError):
        store.decide(aid, "approve", "rev", Role.REVIEWER)
    assert store.get(aid)["status"] == Status.PENDING
    last = store.audit_rows(aid)[-1]
    assert last["action"] == "approve_denied" and "citation" in last["detail"]["reason"]


def test_list_filters_by_status(store):
    a = store.submit(payload(), "ana", Role.ANALYST)
    b = store.submit(payload(), "ana", Role.ANALYST)
    store.decide(a, "approve", "rev", Role.REVIEWER)
    store.decide(b, "reject", "rev", Role.REVIEWER)
    assert [r["id"] for r in store.list_answers(Status.APPROVED)] == [a]
    assert [r["id"] for r in store.list_answers(Status.REJECTED)] == [b]
    assert len(store.list_answers()) == 2


def test_unknown_answer_raises_key_error(store):
    with pytest.raises(KeyError):
        store.decide(99, "approve", "rev", Role.REVIEWER)


def test_standalone_audit_row(store):
    store.audit("bot", "analyst", "mcp_call", {"tool": "get_metric"})
    assert store.audit_rows()[-1]["detail"] == {"tool": "get_metric"}


def test_refusal_reason_is_kept_in_audit_for_reviewers(store):
    refused = {**payload(), "draft": "I can't answer that from the approved metric catalogue.",
               "refusal": {"category": "out_of_catalogue", "reason": "needs cost data"},
               "tool_errors": []}
    aid = store.submit(refused, "ana", Role.ANALYST)
    detail = store.audit_rows(aid)[0]["detail"]
    assert detail["refused"] is True
    assert detail["refusal_category"] == "out_of_catalogue"
    assert detail["refusal_reason"] == "needs cost data"
    assert "cost data" not in store.get(aid)["payload"]["draft"]  # not in the shown text
