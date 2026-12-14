"""The approval state machine. Pure rules, no storage.

    pending --approve--> approved
    pending --reject---> rejected

Nothing else moves. approved and rejected are final. Approve has two more conditions:
  * the answer passed the citation check (an answer with an unsupported number or an
    invalid citation can only be rejected)
  * the reviewer is not the person who asked (four eyes)
Only the reviewer role may approve or reject.
"""

from __future__ import annotations

from enum import StrEnum


class Status(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class Role(StrEnum):
    ANALYST = "analyst"  # asks questions, sees drafts
    REVIEWER = "reviewer"  # approves or rejects drafts
    STAKEHOLDER = "stakeholder"  # sees approved answers only


class ApprovalError(ValueError):
    """The requested transition is not allowed. The message says why."""


class PermissionDenied(ApprovalError):
    """The actor's role may not do this."""


def next_status(
    current: Status, action: str, *, role: Role, actor: str, asked_by: str,
    citation_passed: bool,
) -> Status:
    """The status after `action`, or raise ApprovalError / PermissionDenied."""
    if role != Role.REVIEWER:
        raise PermissionDenied(f"role {role} may not {action} answers")
    if current != Status.PENDING:
        raise ApprovalError(f"answer is already {current}")
    if action == "reject":
        return Status.REJECTED
    if action != "approve":
        raise ApprovalError(f"unknown action {action!r}")
    if not citation_passed:
        raise ApprovalError("answer failed the citation check, so it can only be rejected")
    if actor == asked_by:
        raise ApprovalError("a reviewer cannot approve their own question")
    return Status.APPROVED
