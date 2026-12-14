"""API routes on the fixture DB, a temp approvals store and a scripted LLM."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.approvals import ApprovalStore
from app.catalogue import load_catalogue
from app.config import Settings
from app.llm.fake import ScriptedLLM
from app.tools import ToolContext, get_metric

ANALYST = {"X-User": "ana", "X-Role": "analyst"}
REVIEWER = {"X-User": "rev", "X-Role": "reviewer"}
STAKEHOLDER = {"X-User": "sam", "X-Role": "stakeholder"}
PLAN = json.dumps({"action": "call", "calls": [
    {"tool": "get_metric", "args": {"metric": "revenue", "month": "2018-05"}}]})


@pytest.fixture()
def replies() -> list[str]:
    return []


@pytest.fixture()
def client(fixture_db_path, tmp_path, replies) -> TestClient:
    settings = Settings(duckdb_path=fixture_db_path, app_db_path=tmp_path / "app.sqlite")
    app = create_app(settings, llm_factory=lambda: ScriptedLLM(replies),
                     store=ApprovalStore(settings.app_db_path))
    return TestClient(app)


def good_writer_reply(fixture_con) -> str:
    rec = get_metric(ToolContext(fixture_con, load_catalogue()), "revenue", "2018-05")
    return json.dumps({"sentences": [{"text": f"Revenue was R$ {rec.result['value']:,.2f}.",
                                      "cite": [rec.query_id]}]})


def ask(client, headers=ANALYST, question="What was revenue?"):
    return client.post("/api/ask", json={"question": question, "month": "2018-05"},
                       headers=headers)


def test_health_and_metrics(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    assert len(client.get("/api/metrics").json()["metrics"]) == 10


def test_full_flow_ask_review_approve_stakeholder(client, replies, fixture_con):
    replies += [PLAN, good_writer_reply(fixture_con)]
    r = ask(client)
    assert r.status_code == 200 and r.json()["status"] == "pending"
    aid = r.json()["id"]

    # Not visible to stakeholders while pending.
    assert client.get("/api/answers/approved", headers=STAKEHOLDER).json() == []
    assert client.get(f"/api/answers/approved/{aid}", headers=STAKEHOLDER).status_code == 404

    queue = client.get("/api/review/queue", headers=REVIEWER).json()
    assert [q["id"] for q in queue] == [aid]
    r = client.post(f"/api/review/answers/{aid}/approve", json={"note": "ok"},
                    headers=REVIEWER)
    assert r.status_code == 200 and r.json()["status"] == "approved"

    view = client.get(f"/api/answers/approved/{aid}", headers=STAKEHOLDER).json()
    assert view["approved_by"] == "rev" and "[q:" in view["answer"]
    assert view["sources"][0]["sql"]  # stakeholders can see the stored query
    assert client.get("/api/review/queue", headers=REVIEWER).json() == []


def test_failed_citation_answer_cannot_be_approved(client, replies, fixture_con):
    bad = json.dumps({"sentences": [{"text": "Revenue was R$ 1.23.", "cite": []}]})
    replies += [PLAN, bad, bad]
    aid = ask(client).json()["id"]
    r = client.post(f"/api/review/answers/{aid}/approve", headers=REVIEWER)
    assert r.status_code == 409 and "citation" in r.json()["detail"]
    assert client.post(f"/api/review/answers/{aid}/reject", headers=REVIEWER).status_code == 200
    assert client.get(f"/api/answers/approved/{aid}").status_code == 404


@pytest.mark.parametrize("headers,path,method", [
    (STAKEHOLDER, "/api/ask", "post"),
    (ANALYST, "/api/review/queue", "get"),
    (STAKEHOLDER, "/api/review/queue", "get"),
])
def test_role_checks(client, headers, path, method):
    if method == "post":
        r = client.post(path, headers=headers, json={"question": "x"})
    else:
        r = client.get(path, headers=headers)
    assert r.status_code == 403


def test_analyst_cannot_approve(client, replies, fixture_con):
    replies += [PLAN, good_writer_reply(fixture_con)]
    aid = ask(client).json()["id"]
    assert client.post(f"/api/review/answers/{aid}/approve", headers=ANALYST).status_code == 403


def test_reviewer_cannot_approve_own_question(client, replies, fixture_con):
    replies += [PLAN, good_writer_reply(fixture_con)]
    aid = ask(client, headers=REVIEWER).json()["id"]
    assert client.post(f"/api/review/answers/{aid}/approve", headers=REVIEWER).status_code == 409


def test_bad_role_header(client):
    assert client.get("/api/review/queue", headers={"X-Role": "admin"}).status_code == 400


def test_bad_month_is_422(client):
    r = client.post("/api/ask", json={"question": "x", "month": "May"}, headers=ANALYST)
    assert r.status_code == 422


def test_missing_database_is_503(tmp_path):
    settings = Settings(duckdb_path=tmp_path / "none.duckdb", app_db_path=tmp_path / "a.sqlite")
    c = TestClient(create_app(settings, llm_factory=lambda: ScriptedLLM([])))
    assert ask(c).status_code == 503


def test_review_detail_includes_audit(client, replies, fixture_con):
    replies += [PLAN, good_writer_reply(fixture_con)]
    aid = ask(client).json()["id"]
    detail = client.get(f"/api/review/answers/{aid}", headers=REVIEWER).json()
    assert [a["action"] for a in detail["audit"]] == ["submit"]
