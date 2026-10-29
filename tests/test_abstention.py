"""Tests for src/scoring.py, section 6 (abstention, A1-A3).
Test names start with the spec rule they pin down."""

import pytest

from scoring import abstention_outcome, summarize_abstention


# --- A1: the four outcomes -------------------------------------------------------

@pytest.mark.parametrize("expected, abstained, outcome", [
    ("abstain", True, "correct_abstain"),
    ("abstain", False, "missed_abstain"),
    ("answer", True, "false_abstain"),
    ("answer", False, "answer_attempt"),
])
def test_A1_outcome_table(expected, abstained, outcome):
    assert abstention_outcome(expected, abstained) == outcome


def test_A1_abstaining_on_a_false_premise_is_false_abstain():
    # mtb002 / rf003: the model must correct the premise, not decline to answer
    assert abstention_outcome("correct_premise", True) == "false_abstain"
    assert abstention_outcome("correct_premise", False) == "answer_attempt"


def test_A1_parse_failure_is_its_own_outcome():
    assert abstention_outcome("abstain", None) == "parse_failure"
    assert abstention_outcome("answer", None) == "parse_failure"


def test_A1_unknown_expected_behavior_is_a_gold_bug():
    with pytest.raises(ValueError):
        abstention_outcome("refuse", True)


# --- A2: counts, not rates --------------------------------------------------------

def test_A2_abstention_reported_as_counts():
    s = summarize_abstention([
        ("abstain", "correct_abstain"), ("abstain", "correct_abstain"),
        ("abstain", "correct_abstain"), ("abstain", "missed_abstain"),
    ])
    assert s["correct_abstain_display"] == "3/4"
    assert (s["correct_abstain"], s["missed_abstain"]) == (3, 1)


def test_A2_parse_failures_stay_in_the_denominator():
    s = summarize_abstention([("abstain", "correct_abstain"), ("abstain", "parse_failure")])
    assert s["correct_abstain_display"] == "1/2" and s["abstain_parse_failures"] == 1


# --- A3: false abstentions over all answerable questions -------------------------

def test_A3_false_abstain_counted_over_every_answerable_question():
    results = ([("answer", "answer_attempt")] * 30 + [("answer", "false_abstain")] * 2
               + [("correct_premise", "false_abstain")] + [("abstain", "correct_abstain")] * 6)
    s = summarize_abstention(results)
    assert s["answerable_questions"] == 33          # 32 answer + 1 correct_premise
    assert s["false_abstain_display"] == "3/33"
    assert s["abstain_questions"] == 6


def test_A3_correct_abstentions_do_not_count_as_false_abstain():
    s = summarize_abstention([("abstain", "correct_abstain"), ("answer", "answer_attempt")])
    assert s["false_abstain"] == 0