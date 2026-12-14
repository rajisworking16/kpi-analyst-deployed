"""HTTP routes. Three audiences, three groups:

  ask          any role           POST /api/ask           question -> pending answer
               any role           GET  /api/my/questions  the caller's own questions
  review       reviewer           GET  /api/review/queue, POST .../approve | .../reject
  stakeholder  any role           GET  /api/answers/approved[/{id}]  approved ONLY

A stakeholder may ask, but never sees an unapproved draft: /api/ask and
/api/my/questions show them the status, and the answer text and sources only once a
reviewer has approved it. A refusal is the exception: its text is fixed wording with
no numbers and no data (app/writer/writer.py::refusal_text), so it is shown at once.
The stakeholder routes read only approved answers: a pending or rejected id is a 404,
the same as an id that does not exist, so they can't even confirm it exists.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import AppState, User, current_user, get_state, require
from app.approvals import ApprovalError, PermissionDenied, Role, Status
from app.db.connect import connect_read_only
from app.llm import LLMUnavailable, RemoteLLMRefused
from app.pipeline import answer_question
from app.tools import ToolContext, list_metrics
from app.tools.validate import MONTH_PATTERN

router = APIRouter(prefix="/api")
UserDep = Annotated[User, Depends(current_user)]
StateDep = Annotated[AppState, Depends(get_state)]


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    month: str | None = Field(default=None, pattern=MONTH_PATTERN.pattern)


class DecisionBody(BaseModel):
    note: str = Field(default="", max_length=1000)


def _stakeholder_view(row: dict[str, Any]) -> dict[str, Any]:
    """What a stakeholder sees: the approved text and the queries it cites."""
    p = row["payload"]
    return {
        "id": row["id"], "question": row["question"], "answer": p["draft"],
        "month": p["month"], "approved_by": row["decided_by"],
        "approved_at": row["decided_at"],
        "sources": [{"query_id": r["query_id"], "tool": r["tool"], "args": r["args"],
                     "sql": r["sql"], "result": r["result"]} for r in p["records"]],
    }


def _asker_view(row: dict[str, Any]) -> dict[str, Any]:
    """What a stakeholder sees of their own question: never an unapproved draft."""
    p = row["payload"]
    refused = p.get("refusal") is not None
    view: dict[str, Any] = {"id": row["id"], "question": row["question"],
                            "status": row["status"], "refused": refused,
                            "asked_at": row["created_at"], "answer": None, "sources": []}
    if row["status"] == Status.APPROVED:
        view.update({k: v for k, v in _stakeholder_view(row).items() if k != "id"})
    elif refused:
        view["answer"] = p["draft"]
    return view


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/metrics")
def metrics(state: StateDep) -> dict[str, Any]:
    return list_metrics(ToolContext(con=None, catalogue=state.catalogue)).result


@router.post("/ask")
def ask(body: AskBody, user: UserDep,
        state: StateDep) -> dict[str, Any]:
    try:
        con = connect_read_only(state.settings.duckdb_path)
    except FileNotFoundError as e:
        raise HTTPException(503, str(e)) from e
    try:
        llm = state.llm_factory()
        answer = answer_question(body.question, ToolContext(con, state.catalogue), llm,
                                 month=body.month)
    except (LLMUnavailable, RemoteLLMRefused) as e:
        raise HTTPException(503, str(e)) from e
    finally:
        con.close()
    payload = answer.to_dict()
    answer_id = state.store.submit(payload, user.name, user.role)
    if user.role == Role.STAKEHOLDER:
        return _asker_view(state.store.get(answer_id))
    return {"id": answer_id, "status": Status.PENDING.value, "answer": payload}


@router.get("/my/questions")
def my_questions(user: UserDep, state: StateDep) -> list[dict[str, Any]]:
    return [_asker_view(r) for r in state.store.list_answers(asked_by=user.name)]


@router.get("/review/queue")
def review_queue(user: UserDep,
                 state: StateDep) -> list[dict[str, Any]]:
    require(user, Role.REVIEWER)
    return state.store.list_answers(Status.PENDING)


@router.get("/review/answers/{answer_id}")
def review_answer(answer_id: int, user: UserDep,
                  state: StateDep) -> dict[str, Any]:
    require(user, Role.REVIEWER, Role.ANALYST)
    try:
        return {**state.store.get(answer_id), "audit": state.store.audit_rows(answer_id)}
    except KeyError as e:
        raise HTTPException(404, "no such answer") from e


def _decide(answer_id: int, action: str, body: DecisionBody, user: User,
            state: AppState) -> dict[str, Any]:
    try:
        return state.store.decide(answer_id, action, user.name, user.role, body.note)
    except KeyError as e:
        raise HTTPException(404, "no such answer") from e
    except PermissionDenied as e:
        raise HTTPException(403, str(e)) from e
    except ApprovalError as e:
        raise HTTPException(409, str(e)) from e


@router.post("/review/answers/{answer_id}/approve")
def approve(answer_id: int, user: UserDep, state: StateDep,
            body: DecisionBody | None = None) -> dict[str, Any]:
    return _decide(answer_id, "approve", body or DecisionBody(), user, state)


@router.post("/review/answers/{answer_id}/reject")
def reject(answer_id: int, user: UserDep, state: StateDep,
           body: DecisionBody | None = None) -> dict[str, Any]:
    return _decide(answer_id, "reject", body or DecisionBody(), user, state)


@router.get("/answers/approved")
def approved_answers(state: StateDep) -> list[dict[str, Any]]:
    return [_stakeholder_view(r) for r in state.store.list_answers(Status.APPROVED)]


@router.get("/answers/approved/{answer_id}")
def approved_answer(answer_id: int, state: StateDep) -> dict[str, Any]:
    try:
        row = state.store.get(answer_id)
    except KeyError as e:
        raise HTTPException(404, "no such approved answer") from e
    if row["status"] != Status.APPROVED:
        raise HTTPException(404, "no such approved answer")
    return _stakeholder_view(row)
