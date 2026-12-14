"""Writer rendering and refusal text. Deterministic; no model runs."""

from __future__ import annotations

import json

from app.catalogue import load_catalogue
from app.citations import check_draft, extract_numbers
from app.planner import Refusal
from app.writer import refusal_text
from app.writer.render import render_draft


def js(*sentences) -> str:
    return json.dumps({"sentences": [{"text": t, "cite": c} for t, c in sentences]})


def test_marker_goes_inside_each_sentence():
    raw = js(("Revenue was R$ 10.50.", ["3fa9c2d1"]), ("Orders were 42!", ["0a1b2c3d"]))
    assert render_draft(raw) == "Revenue was R$ 10.50 [q:3fa9c2d1]. Orders were 42 [q:0a1b2c3d]!"


def test_sentence_without_punctuation_gets_a_full_stop():
    assert render_draft(js(("Revenue was 10.5", ["3fa9c2d1"]))) == "Revenue was 10.5 [q:3fa9c2d1]."


def test_cite_formats_are_normalised():
    raw = js(("A 10.5.", ["q:3fa9c2d1", "[q:0a1b2c3d]", "3fa9c2d1"]))
    assert render_draft(raw) == "A 10.5 [q:3fa9c2d1] [q:0a1b2c3d]."


def test_uncited_sentence_stays_uncited():
    assert render_draft(js(("Spread across many segments.", []))) == "Spread across many segments."


def test_invalid_json_falls_back_to_raw_text():
    assert render_draft("Revenue was 10.5.") == "Revenue was 10.5."
    assert render_draft('{"other": 1}') == '{"other": 1}'


def test_refusal_texts_have_no_numbers_and_pass_the_checker():
    cat = load_catalogue()
    for category in ["out_of_catalogue", "unsafe", "unclear", "parse_error", "tool_error"]:
        text = refusal_text(Refusal(category=category, reason="needs 42 columns"), cat)
        assert extract_numbers(text) == [] and check_draft(text, {}).passed
