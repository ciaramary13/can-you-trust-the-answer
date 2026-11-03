"""Tests for src/scoring.py, section 3 (categorical answers, K1).
Test names start with the spec rule they pin down."""

import pytest

from scoring import score_categorical

# jpm005: the only CCB portfolio whose NCO rate rose Q2 -> Q3 2026
ACCEPTED = ["Auto"]
REJECTED = ["Card Services", "Home Lending", "Banking & Wealth Management"]


def label(answer, accepted=ACCEPTED, rejected=REJECTED):
    return score_categorical(answer, accepted, rejected)["label"]


def test_K1_exact_and_case_insensitive():
    assert label("Auto") == "correct"
    assert label("  AUTO  ") == "correct"


def test_K1_answer_inside_a_sentence():
    assert label("The Auto portfolio's NCO rate rose from 0.35% to 0.41%.") == "correct"


def test_K1_whole_words_only():
    assert label("Rates moved automatically with the cycle.") == "wrong_answer"


def test_K1_naming_a_rejected_answer_fails():
    r = score_categorical("Card Services", ACCEPTED, REJECTED)
    assert r["label"] == "wrong_answer" and r["reason"] == "names no accepted answer"


def test_K1a_accepted_plus_rejected_goes_to_the_judge():
    # An explanation ("unlike ...") and a hedge ("... or ...") look the same to code.
    for answer in ["Auto, unlike Card Services, which fell.", "Auto or Card Services"]:
        r = score_categorical(answer, ACCEPTED, REJECTED)
        assert r["label"] == "needs_judge" and r["rejected_named"] == ["Card Services"]


def test_K1_any_alias_counts():
    acc = ["Asset & Wealth Management", "Asset and Wealth Management", "AWM"]
    assert label("Asset and Wealth Management", acc, []) == "correct"
    assert label("AWM", acc, []) == "correct"


def test_K1_whitespace_is_normalised():
    assert label("Asset   &\nWealth Management", ["Asset & Wealth Management"], []) == "correct"


def test_K1_empty_answer_is_no_answer():
    assert label("") == "no_answer" and label(None) == "no_answer"


def test_K1_gold_without_accepted_answers_is_a_gold_bug():
    with pytest.raises(ValueError):
        score_categorical("Auto", [], [])