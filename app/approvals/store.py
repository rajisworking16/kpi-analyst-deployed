"""Answers awaiting review, their decisions, and the audit log, in SQLite.

Why SQLite: stdlib, one file (data/app.sqlite, gitignored), enough for one team.
Every change writes an audit row in the same transaction, so the log can't miss one.
The MCP server writes its tool-call audit rows to the same table.

Tables
  answers    id, question, asked_by, status, payload (the pipeline Answer as JSON),
             citation_passed, created_at, decided_by, decided_at, decision_note
             (citation_passed is also false when the writer gave up: the fixed
             "couldn't phrase this" text is not an answer, so it can only be rejected)
  audit_log  id, ts, actor, role, action, answer_id, detail (JSON)
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from app.approvals.states import ApprovalError, Role, Status, next_status

SCHEMA = """
CREATE TABLE IF NOT EXISTS answers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question TEXT NOT NULL,
    asked_by TEXT NOT NULL,
    status TEXT NOT NULL,
    payload TEXT NOT NULL,
    citation_passed INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    decided_by TEXT,
    decided_at TEXT,
    decision_note TEXT
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    actor TEXT NOT NULL,
    role TEXT NOT NULL,
    action TEXT NOT NULL,
    answer_id INTEGER,
    detail TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class ApprovalStore:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._tx() as con:
            con.executescript(SCHEMA)

    @contextmanager
    def _tx(self):
        """One connection per operation; commit on success, roll back on error."""
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @staticmethod
    def _audit(con, actor: str, role: str, action: str, answer_id: int | None,
               detail: dict[str, Any]) -> None:
        con.execute(
            "INSERT INTO audit_log (ts, actor, role, action, answer_id, detail) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (_now(), actor, str(role), action, answer_id, json.dumps(detail, default=str)),
        )

    # --- writes -------------------------------------------------------------------

    def submit(self, payload: dict[str, Any], asked_by: str, role: Role) -> int:
        """Store a pipeline answer as pending. Returns its id.

        For a refusal, the audit row keeps the model's own category and reason (and any
        tool errors). Stakeholders only ever see the fixed refusal text; reviewers can
        read why the model refused in the audit log.
        """
        passed = bool(payload["citation"]["passed"]) and not payload.get("writer_failed")
        refusal = payload.get("refusal")
        detail: dict[str, Any] = {"citation_passed": passed, "refused": refusal is not None}
        if refusal is not None:
            detail["refusal_category"] = refusal.get("category")
            detail["refusal_reason"] = refusal.get("reason")
            detail["tool_errors"] = payload.get("tool_errors", [])
        with self._tx() as con:
            cur = con.execute(
                "INSERT INTO answers (question, asked_by, status, payload, citation_passed, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (payload["question"], asked_by, Status.PENDING, json.dumps(payload),
                 int(passed), _now()),
            )
            answer_id = cur.lastrowid
            self._audit(con, asked_by, role, "submit", answer_id, detail)
        return answer_id

    def decide(self, answer_id: int, action: str, actor: str, role: Role,
               note: str = "") -> dict[str, Any]:
        """Approve or reject. Raises ApprovalError / PermissionDenied (and audits it)."""
        with self._tx() as con:
            row = con.execute("SELECT * FROM answers WHERE id = ?", (answer_id,)).fetchone()
            if row is None:
                raise KeyError(answer_id)
            try:
                status = next_status(
                    Status(row["status"]), action, role=role, actor=actor,
                    asked_by=row["asked_by"], citation_passed=bool(row["citation_passed"]))
            except ApprovalError as e:
                self._audit(con, actor, role, f"{action}_denied", answer_id, {"reason": str(e)})
                con.commit()  # keep the denial in the log even though we raise
                raise
            con.execute(
                "UPDATE answers SET status = ?, decided_by = ?, decided_at = ?, "
                "decision_note = ? WHERE id = ?",
                (status, actor, _now(), note, answer_id),
            )
            self._audit(con, actor, role, action, answer_id, {"note": note})
        return self.get(answer_id)

    def audit(self, actor: str, role: str, action: str, detail: dict[str, Any],
              answer_id: int | None = None) -> None:
        """Write a stand-alone audit row (used by the API and the MCP server)."""
        with self._tx() as con:
            self._audit(con, actor, role, action, answer_id, detail)

    # --- reads --------------------------------------------------------------------

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        out = dict(row)
        out["payload"] = json.loads(out["payload"])
        out["citation_passed"] = bool(out["citation_passed"])
        return out

    def get(self, answer_id: int) -> dict[str, Any]:
        with self._tx() as con:
            row = con.execute("SELECT * FROM answers WHERE id = ?", (answer_id,)).fetchone()
        if row is None:
            raise KeyError(answer_id)
        return self._row(row)

    def list_answers(self, status: Status | None = None, asked_by: str | None = None
                     ) -> list[dict[str, Any]]:
        st = None if status is None else str(status)
        with self._tx() as con:  # a fixed query; a None filter matches every row
            rows = con.execute(
                "SELECT * FROM answers WHERE (? IS NULL OR status = ?) "
                "AND (? IS NULL OR asked_by = ?) ORDER BY id DESC",
                (st, st, asked_by, asked_by)).fetchall()
        return [self._row(r) for r in rows]

    def audit_rows(self, answer_id: int | None = None) -> list[dict[str, Any]]:
        sql, params = "SELECT * FROM audit_log", cast(tuple[Any, ...], ())
        if answer_id is not None:
            sql, params = sql + " WHERE answer_id = ?", (answer_id,)
        with self._tx() as con:
            rows = con.execute(sql + " ORDER BY id", params).fetchall()
        return [{**dict(r), "detail": json.loads(r["detail"])} for r in rows]
