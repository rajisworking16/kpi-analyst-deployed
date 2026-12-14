"""Post-generation verification (app/citations/verify.py) and how the evals score it.

Removing an unverified sentence must protect the reader AND still count against the
writer in the evals.
"""

from __future__ import annotations

import json

from app.catalogue import load_catalogue
from app.citations import extract_numbers
from app.citations.verify import NOTHING_VERIFIED, verify_draft
from app.llm.fake import ScriptedLLM
from app.pipeline import answer_question
from app.tools import ToolContext
from app.tools.records import QueryRecord
from app.writer.writer import WriterResult
from evals.scoring import score_answer
from evals.sets import EvalQuestion

ID = "3fa9c2d1"
REC = QueryRecord(query_id=ID, tool="get_metric", args={}, sql=["SELECT 1"], params={},
                  result={"unit": "BRL", "month": "2018-05", "value": 977544.69})
RECORDS = {ID: REC}


def test_verified_draft_is_untouched():
    draft = f"Revenue was R$ 977,544.69 [q:{ID}]."
    v = verify_draft(draft, RECORDS)
    assert v.draft == draft and v.removed == [] and v.report.passed


def test_sentence_with_unsupported_number_is_removed_others_kept():
    draft = (f"Revenue was R$ 977,544.69 [q:{ID}]. "
             f"Orders were 12,345 [q:{ID}]. Revenue grew 31.4%.")
    v = verify_draft(draft, RECORDS)
    assert v.draft == f"Revenue was R$ 977,544.69 [q:{ID}]."
    assert v.removed == [f"Orders were 12,345 [q:{ID}].", "Revenue grew 31.4%."]
    assert v.report.passed


def test_sentence_citing_an_unknown_query_is_removed():
    v = verify_draft(f"Revenue was R$ 977,544.69 [q:{ID}] [q:deadbeef].", RECORDS)
    assert v.draft == NOTHING_VERIFIED and len(v.removed) == 1


def test_when_nothing_verifiable_is_left_the_answer_says_so():
    v = verify_draft("Revenue was R$ 1.00.", RECORDS)
    assert v.draft == NOTHING_VERIFIED and extract_numbers(v.draft) == []
    assert v.report.passed


def test_pipeline_removes_but_evals_still_count_the_slip(fixture_con, monkeypatch):
    ctx = ToolContext(fixture_con, load_catalogue())
    plan = json.dumps({"action": "call", "calls": [
        {"tool": "get_metric", "args": {"metric": "revenue", "month": "2018-05"}}]})

    def slipping_writer(llm, question, records):  # stands in for a renderer bug
        q = records[0].query_id
        return WriterResult(draft=f"Revenue was R$ 1.00 [q:{q}].", raw=["{}"])

    monkeypatch.setattr("app.pipeline.write", slipping_writer)
    answer = answer_question("What was revenue?", ctx, ScriptedLLM([plan]), month="2018-05")
    assert answer.draft == NOTHING_VERIFIED and answer.citation.passed  # reader protected
    payload = answer.to_dict()
    assert payload["removed_sentences"] and not payload["citation_written"]["passed"]

    q = EvalQuestion.model_validate({
        "id": "x", "question": "q", "context": {"month": "2018-05"}, "split": "tuning",
        "source": "v2", "kind": "metric", "expect": "answer", "metrics": ["revenue"]})
    row = score_answer(q, payload)
    assert row["unsupported_numbers"] == 1 and not row["citation_passed"]  # still counted
