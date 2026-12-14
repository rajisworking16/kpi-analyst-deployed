"""Shared state and request dependencies for the API.

Identity is two request headers, X-User and X-Role. This is a stand-in for real
authentication (listed in README Limitations): it lets the UI's role switch and the
tests exercise every permission, but it trusts the caller.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Header, HTTPException, Request

from app.approvals import ApprovalStore, Role
from app.catalogue import Catalogue
from app.config import Settings
from app.llm.client import LLM


@dataclass
class AppState:
    settings: Settings
    catalogue: Catalogue
    store: ApprovalStore
    llm_factory: Callable[[], LLM]


@dataclass(frozen=True)
class User:
    name: str
    role: Role


def get_state(request: Request) -> AppState:
    return request.app.state.kpi


def current_user(
    x_user: Annotated[str, Header(max_length=64)] = "anonymous",
    x_role: Annotated[str, Header()] = "stakeholder",
) -> User:
    try:
        role = Role(x_role.strip().lower())
    except ValueError as e:
        raise HTTPException(400, f"X-Role must be one of {[r.value for r in Role]}") from e
    return User(x_user.strip() or "anonymous", role)


def require(user: User, *roles: Role) -> None:
    if user.role not in roles:
        allowed = ", ".join(r.value for r in roles)
        raise HTTPException(403, f"role {user.role.value} may not do this (needs {allowed})")
