"""Tests for src/output_schema.py (spec section 1). Test names start with the
rule they pin down."""

import json

import pytest

from output_schema import output_json_schema, parse_model_output

GOOD = {
    "answer": "JPMorgan Chase reported net interest income of $27,036 million.",
    "value": 27036,
    "unit": "USD_mn",
    "insufficient_evidence": False,
    "citations": [{"doc_id": "JPM-8K-2026Q3-EX992", "quote": "Net interest income 27,036"}],
}


def parse(obj):
    return parse_model_output(json.dumps(obj))


def without(key):
    return {k: v for k, v in GOOD.items() if k != key}


# --- O1: the contract ------------------------------------------------------------

def test_O1_valid_answer_parses():
    r = parse(GOOD)
    assert not r.parse_failure
    assert r.answer.value == 27036
    assert r.answer.citations[0].doc_id == "JPM-8K-2026Q3-EX992"


def test_O1a_text_answer_needs_no_value_or_unit():
    r = parse({**without("value"), "unit": None, "answer": "Asset & Wealth Management"})
    assert not r.parse_failure
    assert r.answer.value is None and r.answer.unit is None


def test_O1a_abstention_parses():
    r = parse({"answer": "The documents do not report this.", "value": None, "unit": None,
               "insufficient_evidence": True, "citations": []})
    assert not r.parse_failure and r.answer.insufficient_evidence


def test_O1a_blank_unit_becomes_none():
    assert parse({**GOOD, "unit": "  "}).answer.unit is None


def test_O1b_unknown_unit_is_not_a_parse_failure():
    # N1 scores this wrong_value; citations and abstention still get scored.
    r = parse({**GOOD, "unit": "furlongs"})
    assert not r.parse_failure and r.answer.unit == "furlongs"


def test_O1c_negative_and_decimal_values_parse():
    assert parse({**GOOD, "value": -3.8, "unit": "bps"}).answer.value == -3.8


@pytest.mark.parametrize("bad", ["27,036", "27036", True, None])
def test_O1c_value_must_be_a_json_number_or_null(bad):
    r = parse({**GOOD, "value": bad})
    assert r.parse_failure == (bad is not None)


def test_O1c_nan_is_rejected():
    r = parse_model_output('{"answer": "x", "value": NaN, "unit": "pct", '
                           '"insufficient_evidence": false, "citations": []}')
    assert r.parse_failure


def test_O1c_insufficient_evidence_must_be_a_real_bool():
    assert parse({**GOOD, "insufficient_evidence": "false"}).parse_failure
    assert parse({**GOOD, "insufficient_evidence": 0}).parse_failure


def test_O1d_extra_fields_are_ignored():
    r = parse({**GOOD, "reasoning": "I added the two lines.", "confidence": 0.9})
    assert not r.parse_failure


def test_O1e_whole_response_in_a_code_fence_is_accepted():
    raw = "```json\n" + json.dumps(GOOD, indent=2) + "\n```"
    assert not parse_model_output(raw).parse_failure


def test_O1e_text_around_the_json_is_a_parse_failure():
    raw = "Here is my answer:\n" + json.dumps(GOOD)
    assert parse_model_output(raw).parse_failure


# --- O2: parse failures ------------------------------------------------------------

@pytest.mark.parametrize("field", ["answer", "insufficient_evidence", "citations"])
def test_O2_missing_required_field_is_parse_failure(field):
    r = parse(without(field))
    assert r.parse_failure and field in r.error


@pytest.mark.parametrize("raw", ["", "   ", None, "{not json", "[1, 2]", '"just a string"'])
def test_O2_unusable_output_is_parse_failure_not_an_exception(raw):
    r = parse_model_output(raw)
    assert r.parse_failure and r.answer is None and r.error


def test_O2_citation_missing_quote_is_parse_failure():
    r = parse({**GOOD, "citations": [{"doc_id": "JPM-8K-2026Q3-EX992"}]})
    assert r.parse_failure and "quote" in r.error


def test_O2_citations_must_be_a_list():
    assert parse({**GOOD, "citations": "JPM-8K-2026Q3-EX992"}).parse_failure


# --- P2: pure function ----------------------------------------------------------------

def test_P2_same_input_same_result():
    raw = json.dumps(GOOD)
    assert parse_model_output(raw) == parse_model_output(raw)


def test_schema_export_lists_required_fields():
    required = set(output_json_schema()["required"])
    assert required == {"answer", "insufficient_evidence", "citations"}
