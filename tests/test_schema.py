"""Tests for src/schema.py, plus a data check: every question file must validate."""

import copy
from pathlib import Path

import pytest
from pydantic import ValidationError

from schema import (Question, check_doc_ids, check_unique_ids,
                    load_questions, manifest_doc_ids)

ROOT = Path(__file__).resolve().parents[1]

VALID = {
    "id": "wfc001", "schema_version": "0.3", "status": "draft", "created_by": "ciara",
    "task_type": "extraction", "expected_behavior": "answer", "non_gaap": False,
    "companies": [{"ticker": "WFC", "cik": "0000072971"}],
    "periods": [{"label": "Q3 2026", "period_end": "2026-09-30", "period_type": "quarter"}],
    "question": "What net interest income did Wells Fargo report for Q3 2026, in USD millions?",
    "gold": {"value": 12517, "unit": "USD_mn",
             "tolerance": {"abs": 0.5, "reason": "printed in whole $ millions (N2)"}},
    "evidence": [{"doc_id": "WFC-8K-2026Q3-EX991", "quote": "Net interest income 12,517 12,317 11,950"}],
    "answer_source": ["filing"], "corpus_version": "v0",
}


def make(**changes):
    q = copy.deepcopy(VALID)
    for dotted, value in changes.items():
        target, *path, last = [q, *dotted.split("__")]
        for key in path:
            target = target[key]
        target[last] = value
    return q


def test_valid_question_passes():
    assert Question.model_validate(VALID).id == "wfc001"


def test_misspelled_field_is_rejected():
    with pytest.raises(ValidationError, match="tolerence"):
        Question.model_validate(make(gold__tolerence={"abs": 0.5, "reason": "x"}))


def test_numeric_gold_needs_tolerance():
    with pytest.raises(ValidationError, match="needs a tolerance"):
        Question.model_validate(make(gold__tolerance=None))


def test_gold_value_cannot_be_a_sentence():
    with pytest.raises(ValidationError):
        Question.model_validate(make(gold__value="insufficient_evidence"))


def test_categorical_answer_needs_accepted_answers_or_rubric():
    q = make(gold={"unit": "text", "text": "Auto"})
    with pytest.raises(ValidationError, match="accepted_answers"):
        Question.model_validate(q)
    q["gold"]["accepted_answers"] = ["Auto"]
    Question.model_validate(q)


def test_abstention_needs_reason_and_removed_evidence_needs_perturbation():
    q = make(id="wfc001-x", task_type="abstention", expected_behavior="abstain",
             gold={"unit": None}, evidence=[])
    with pytest.raises(ValidationError, match="abstain_reason"):
        Question.model_validate(q)
    q["gold"]["abstain_reason"] = "removed_evidence"
    with pytest.raises(ValidationError, match="perturbation"):
        Question.model_validate(q)
    q["perturbation"] = {"type": "removed_evidence", "source_id": "wfc001",
                         "removed_doc_ids": ["WFC-8K-2026Q3-EX991"]}
    Question.model_validate(q)


def test_false_premise_needs_false_claim():
    with pytest.raises(ValidationError, match="false_claim"):
        Question.model_validate(make(expected_behavior="correct_premise"))


def test_calculation_needs_formula_and_inputs():
    with pytest.raises(ValidationError, match="formula"):
        Question.model_validate(make(task_type="calculation"))


def test_verifier_must_differ_from_drafter():
    with pytest.raises(ValidationError, match="different person"):
        Question.model_validate(make(status="verified", verified_by="ciara"))
    Question.model_validate(make(status="verified", verified_by="niha"))


def test_cik_must_be_zero_padded():
    with pytest.raises(ValidationError):
        Question.model_validate(make(companies=[{"ticker": "WFC", "cik": "72971"}]))


def test_unknown_doc_id_is_reported():
    q = Question.model_validate(VALID)
    assert check_doc_ids([q], {"WFC-8K-2026Q3-EX991"}) == []
    assert check_doc_ids([q], set()) == ["wfc001: unknown doc_id WFC-8K-2026Q3-EX991"]


def test_duplicate_ids_are_reported():
    q = Question.model_validate(VALID)
    assert check_unique_ids([q, q]) == ["duplicate id wfc001"]


# --- Data check: runs on the real question files ---------------------------------

QUESTION_FILES = sorted((ROOT / "data" / "questions").glob("*.jsonl"))


@pytest.mark.skipif(not QUESTION_FILES, reason="no v0.3 question files yet")
def test_all_question_files_are_valid():
    questions = [q for f in QUESTION_FILES for q in load_questions(f)]
    known = manifest_doc_ids(ROOT / "data" / "manifest.csv")
    problems = check_unique_ids(questions) + check_doc_ids(questions, known)
    assert problems == [], "\n".join(problems)

def test_N2a_relative_tolerance_rejected_on_lookups():
    import json
    from pathlib import Path
    from schema import Question
    path = Path(__file__).resolve().parents[1] / "data" / "questions" / "pilot_v03.jsonl"
    rec = next(json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()
               if json.loads(l)["id"] == "jpm001")
    rec["gold"]["tolerance"]["rel"] = 0.001
    with pytest.raises(Exception, match="N2a"):
        Question.model_validate(rec)
