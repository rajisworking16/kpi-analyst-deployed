"""Edge-case tests for the citation checker's rounding rule (design rule A)."""

from __future__ import annotations

import pytest

from app.citations import check_draft, extract_numbers
from app.tools.records import QueryRecord


def rec(qid: str, **result) -> QueryRecord:
    return QueryRecord(query_id=qid, tool="get_metric", args={}, sql=[], params={},
                       result=result)


def one(draft: str, **result) -> bool:
    """Is the single number in `draft` supported by a record citing [q:a]?"""
    report = check_draft(draft, {"a": rec("a", **result)})
    assert report.total_numbers == 1, [n.text for n in report.numbers]
    return report.passed


# --- the rounding rule ------------------------------------------------------------

@pytest.mark.parametrize("draft", [
    "Late rate was 12.3% [q:a].",       # ratio stored
    "Late rate was 12.35% [q:a].",      # 0.12347 -> 12.347 -> 12.35 (half up)
    "Late rate was 12% [q:a].",
])
def test_percent_matches_stored_ratio(draft):
    assert one(draft, late_rate=0.12347)


def test_percent_matches_stored_percent():
    assert one("Revenue fell 12.3% [q:a].", pct_change=12.347)


def test_wrong_precision_digit_fails():
    assert not one("Late rate was 12.4% [q:a].", late_rate=0.12347)


def test_more_decimals_than_stored_still_rounds_stored_value():
    assert one("AOV was 150.50 [q:a].", aov=150.5)


def test_half_up_not_bankers_rounding():
    assert one("AOV was 2.5 [q:a].", aov=2.45)  # banker's rounding would give 2.4


def test_thousands_separator_and_currency():
    assert one("Revenue was R$ 1,234,567.89 [q:a].", value=1234567.89)
    assert one("Revenue was BRL 12,345 [q:a].", value=12345.4)


def test_scale_words():
    assert one("Revenue was 1.2k [q:a].", value=1234.5)
    assert one("Revenue was R$ 3.4 million [q:a].", value=3_390_000.0)
    assert not one("Revenue was 1.3k [q:a].", value=1234.5)


def test_negatives_match_either_sign():
    assert one("Revenue changed by -1,500.25 [q:a].", abs_change=-1500.25)
    assert one("Revenue fell by 1,500.25 [q:a].", abs_change=-1500.25)


def test_percentage_points_compare_as_percent():
    assert one("Late rate rose 4.0 pp [q:a].", abs_change=0.04)
    assert one("Late rate rose 4 percentage points [q:a].", abs_change=0.0401)


def test_bare_number_does_not_match_ratio_times_100():
    assert not one("Late rate was 12.3 [q:a].", late_rate=0.123)


def test_values_found_in_nested_segments():
    assert one("health_beauty moved most, 512.4 [q:a].",
               segments=[{"segment": "x", "contribution": -512.4}])


def test_booleans_are_not_values():
    assert not one("It was 1.0 [q:a].", partition=True)


# --- what is not a metric number ---------------------------------------------------

@pytest.mark.parametrize("text", [
    "In 2018 orders rose.",
    "Compared 2018-04 with 2018-05-14.",
    "On May 14 orders rose.",
    "See [q:3fa9c2d1].",
    "Seller 7d13fca15225358621be4086e1eb0964 led.",
    "1. Revenue moved.\n2) Orders moved.",
    "The top 3 segments moved most.",
])
def test_years_dates_ids_and_wording_are_skipped(text):
    assert extract_numbers(text) == []


def test_non_year_four_digit_numbers_are_kept():
    assert [n.text for n in extract_numbers("Orders were 2500 and 1850.")] == ["2500", "1850"]


def test_small_integer_with_percent_is_kept():
    assert [n.text for n in extract_numbers("It rose 3%.")] == ["3%"]


# --- citations ---------------------------------------------------------------------

def test_uncited_number_is_unsupported():
    report = check_draft("Revenue was 1,234.5.", {"a": rec("a", value=1234.5)})
    assert not report.passed
    assert report.citation_coverage == 0.0


def test_number_must_match_the_query_cited_in_its_sentence():
    records = {"a": rec("a", value=100.5), "b": rec("b", value=200.5)}
    report = check_draft("Revenue was 200.5 [q:a]. Orders were 100.5 [q:b].", records)
    assert report.unsupported_numbers == 2


def test_citation_applies_per_sentence():
    records = {"a": rec("a", value=100.5), "b": rec("b", value=200.5)}
    report = check_draft("Revenue was 100.5 [q:a]. Orders were 200.5 [q:b].", records)
    assert report.passed and report.unsupported_rate == 0.0
    assert [n.matched_query for n in report.numbers] == ["a", "b"]


def test_invalid_citation_fails_even_without_numbers():
    report = check_draft("Revenue moved most in SP [q:zzz].", {"a": rec("a", value=1.5)})
    assert report.invalid_citations == ["zzz"] and not report.passed


def test_draft_without_numbers_passes():
    report = check_draft("I can't answer that from the catalogue.", {})
    assert report.passed and report.unsupported_rate is None


def test_report_dict_has_rates():
    d = check_draft("Revenue was 1,234.5 [q:a] and 99.9 [q:a].",
                    {"a": rec("a", value=1234.5)}).to_dict()
    assert d["total_numbers"] == 2 and d["unsupported_rate"] == 0.5
