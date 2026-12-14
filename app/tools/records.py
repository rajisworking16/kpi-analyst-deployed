"""Shared types for every tool: the context it runs in, its output record, its error.

A tool call returns a QueryRecord. The record keeps the exact SQL that ran, the bound
parameters, and the result values. The writer cites a record as [q:<query_id>], for
example [q:3fa9c2d1], and the citation checker (app/citations) matches every number
in a draft against the cited record's `result`. So every number a tool computes,
derived ones included (percent change, contribution, share), must be a named field
in `result` (rule A).
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any

import duckdb
from pydantic import BaseModel

from app.catalogue import Catalogue

ROUND_DIGITS = 6


class ToolError(ValueError):
    """Bad arguments or no data. The message is safe to show the user."""


@dataclass(frozen=True)
class ToolContext:
    """What a tool needs to run: a read-only DuckDB connection and the catalogue.

    `con` is None only for list_metrics, which reads the catalogue alone.
    """

    con: duckdb.DuckDBPyConnection | None
    catalogue: Catalogue

    @property
    def db(self) -> duckdb.DuckDBPyConnection:
        if self.con is None:
            raise ToolError("this tool needs a database connection")
        return self.con


class QueryRecord(BaseModel):
    query_id: str
    tool: str
    args: dict[str, Any]
    sql: list[str]
    params: dict[str, Any]
    result: dict[str, Any]


def make_query_id(tool: str, args: dict[str, Any]) -> str:
    """Deterministic id from the tool name and its arguments, e.g. '3fa9c2d1'.

    Same call, same id, so recorded eval outputs replay with stable citations.
    """
    payload = json.dumps({"tool": tool, "args": args}, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()[:8]


def rnd(x: float | None) -> float | None:
    """Round a result value for storage. None (undefined) stays None."""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return None
    return round(float(x), ROUND_DIGITS)
