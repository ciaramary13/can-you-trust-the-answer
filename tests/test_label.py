"""Blind label sheets (src/label.py). L1-L9 are label.py's design choices.
Offline: built from hand-made run-log records, no model is called."""

import csv

import pytest

from judge import COMMON, TASKS, choice_messages, rubric_messages, support_messages
from kappa import LABEL_SETS, read_labels
from label import (build_items, instructions_text, item_id, judge_units, rubric_item_type,
                   sample_questions, write_sheets)
from scoring import normalize

DOC = ("Third quarter results. The provision for credit losses was $68 million in both quarters. "
       "Net charge-offs fell to $40 million.")
OTHER = "Deposits and loans by segment, which the model was never shown in this call."
DOC_TEXTS = {"BK-8K": normalize(DOC), "BK-10Q": normalize(OTHER)}
VALID_QUOTE = "The provision for credit losses was $68 million"

Q_NUM = {"id": "bk001", "status": "verified", "expected_behavior": "answer",
         "question": "What was the provision in Q3?", "gold": {"unit": "USD_mn", "value": 68},
         "rubric": [{"type": "must_mention", "text": "States $68 million"},
                    {"type": "should_mention", "text": "Says it was unchanged"},
                    {"type": "must_not", "text": "Gives any decline"}]}
Q_FP = {"id": "bk002", "status": "verified", "expected_behavior": "correct_premise",
        "question": "Why did the provision fall?",
        "gold": {"text": "It did not fall.", "false_claim": "The provision fell."},
        "rubric": [{"type": "must_mention", "text": "Says it did not fall"}]}
Q_CAT = {"id": "bk003", "status": "verified", "expected_behavior": "answer",
         "question": "Which segment grew most?",
         "gold": {"unit": "text", "text": "Auto", "accepted_answers": ["Auto"],
                  "rejected_answers": ["Card Services"]}}
Q_ABS = {"id": "bk004", "status": "verified", "expected_behavior": "abstain",
         "question": "What will Q4 revenue be?", "gold": {"text": "Not reported."}}
Q_HOLD = {**Q_NUM, "id": "bk005"}
Q_DRAFT = {**Q_FP, "id": "bk006", "status": "draft"}
QUESTIONS = {q["id"]: q for q in (Q_NUM, Q_FP, Q_CAT, Q_ABS, Q_HOLD, Q_DRAFT)}
SPLIT = {"bk001": "tune", "bk002": "tune", "bk003": "tune", "bk004": "tune",
         "bk005": "holdout", "bk006": "tune"}

RUN, SYSTEM, MODEL = "run9f33", "gpt-x+dense@5", "gpt-x-2026-11"


def rec(qid, answer="The provision was $68 million.", citations=None, insufficient=False,
        system=SYSTEM, **kw):
    r = {"run_id": RUN, "question_id": qid, "system": system, "model_version": MODEL,
         "parse_failure": False, "api_error": None, "retrieved": [{"doc_id": "BK-8K"}],
         "parsed": {"answer": answer, "value": 68.0, "unit": "USD_mn",
                    "insufficient_evidence": insufficient,
                    "citations": citations if citations is not None
                    else [{"doc_id": "BK-8K", "quote": VALID_QUOTE}]}}
    r.update(kw)
    return r


def types(units):
    return [u["item_type"] for u in units]


# --- which units exist (L1-L3) ----------------------------------------------------

def test_L3_only_valid_citations_get_a_support_unit():
    cits = [{"doc_id": "BK-8K", "quote": VALID_QUOTE},
            {"doc_id": "BK-8K", "quote": "a quote that appears nowhere in the filing"},   # C1
            {"doc_id": "BK-10Q", "quote": "Deposits and loans by segment"},              # C6 unretrieved
            {"doc_id": "BK-8K", "quote": "credit losses"}]                               # C2 too short
    units = judge_units(rec("bk001", citations=cits), Q_NUM, DOC_TEXTS)
    support = [u for u in units if u["item_type"] == "support"]
    assert [u["unit"] for u in support] == ["citation:0"]


def test_rubric_items_map_to_their_item_types():
    units = judge_units(rec("bk001"), Q_NUM, DOC_TEXTS)
    assert types(units) == ["support", "rubric_mention", "rubric_mention", "rubric_must_not"]
    assert [u["unit"] for u in units[1:]] == ["rubric:r1", "rubric:r2", "rubric:r3"]


@pytest.mark.parametrize("record,question", [
    (rec("bk001", parse_failure=True, parsed=None), Q_NUM),
    (rec("bk001", api_error="Timeout", parsed=None), Q_NUM),
    (rec("bk001", insufficient=True), Q_NUM),            # false_abstain
    (rec("bk004", insufficient=True), Q_ABS),            # correct_abstain
    (rec("bk004"), Q_ABS),                               # missed_abstain: already a fail
])
def test_L2_no_units_unless_the_model_attempted_an_answer(record, question):
    assert judge_units(record, question, DOC_TEXTS) == []


def test_false_premise_answer_gets_a_premise_unit():
    units = judge_units(rec("bk002", answer="It fell because charge-offs fell."), Q_FP, DOC_TEXTS)
    assert types(units) == ["support", "rubric_mention", "premise"]
    assert "FALSE CLAIM: The provision fell." in units[-1]["content"]


@pytest.mark.parametrize("answer,has_choice", [
    ("Auto, unlike Card Services.", True),       # K1a needs_judge
    ("Auto.", False),                             # code scores it: correct
    ("Card Services.", False),                    # code scores it: wrong_answer
])
def test_choice_unit_only_when_code_cannot_decide(answer, has_choice):
    units = judge_units(rec("bk003", answer=answer), Q_CAT, DOC_TEXTS)
    assert ("choice" in types(units)) == has_choice


def test_L4_content_is_exactly_what_the_judge_sees():
    r = rec("bk001")
    units = judge_units(r, Q_NUM, DOC_TEXTS)
    a = r["parsed"]
    assert units[0]["content"] == support_messages(Q_NUM["question"], a, "BK-8K", VALID_QUOTE, None)[1]["content"]
    assert units[3]["content"] == rubric_messages(Q_NUM["question"], a, [Q_NUM["rubric"][2]])[1]["content"]
    cat = rec("bk003", answer="Auto, unlike Card Services.")
    assert judge_units(cat, Q_CAT, DOC_TEXTS)[-1]["content"] == choice_messages(
        Q_CAT["question"], cat["parsed"], ["Auto"], ["Card Services"])[1]["content"]


def test_unknown_rubric_type_raises():
    with pytest.raises(ValueError):
        rubric_item_type("nice_to_have")


# --- items --------------------------------------------------------------------------

def test_item_ids_are_stable_and_unique():
    recs = [rec("bk001"), rec("bk001", system="claude+dense@5"), rec("bk002")]
    items = build_items(recs, QUESTIONS, DOC_TEXTS, SPLIT)
    assert len({i["item_id"] for i in items}) == len(items)
    assert [i["item_id"] for i in build_items(recs, QUESTIONS, DOC_TEXTS, SPLIT)] == [i["item_id"] for i in items]
    assert item_id(recs[0], "premise") != item_id(recs[1], "premise")


def test_L8_holdout_answers_are_refused():
    with pytest.raises(ValueError, match="holdout"):
        build_items([rec("bk005")], QUESTIONS, DOC_TEXTS, SPLIT)


def test_same_call_twice_is_refused():
    with pytest.raises(ValueError, match="twice"):
        build_items([rec("bk001"), rec("bk001")], QUESTIONS, DOC_TEXTS, SPLIT)


# --- sheets (L5-L7) ---------------------------------------------------------------

@pytest.fixture
def written(tmp_path):
    recs = [rec("bk001"), rec("bk001", system="claude+dense@5"), rec("bk002"),
            rec("bk003", answer="Auto, unlike Card Services.")]
    items = build_items(recs, QUESTIONS, DOC_TEXTS, SPLIT)
    return items, write_sheets(items, tmp_path / "round1"), tmp_path / "round1"


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_L5_sheets_hide_model_system_run_and_question_id(written):
    items, paths, _ = written
    for name in ("niha", "ciara"):
        text = paths[name].read_text(encoding="utf-8")
        for secret in (SYSTEM, MODEL, "claude+dense", RUN, "bk001", "bk002", "bk003"):
            assert secret not in text
    key = read_csv(paths["key"])
    assert {r["system"] for r in key} == {SYSTEM, "claude+dense@5"}
    assert len(key) == len(items)


def test_L6_same_items_different_order(written):
    items, paths, _ = written
    a, b = read_csv(paths["niha"]), read_csv(paths["ciara"])
    assert {r["item_id"] for r in a} == {r["item_id"] for r in b} == {i["item_id"] for i in items}
    assert [r["item_id"] for r in a] != [r["item_id"] for r in b]
    assert all(r["label"] == "" for r in a)
    assert all(r["allowed_labels"] == " | ".join(LABEL_SETS[r["item_type"]]) for r in a)


def test_L7_never_overwrites(written):
    items, _, out = written
    with pytest.raises(FileExistsError):
        write_sheets(items, out)


def test_instructions_are_the_judges(written):
    _, _, out = written
    text = (out / "instructions.md").read_text(encoding="utf-8")
    assert COMMON in text and all(task in text for task in TASKS.values())
    assert text == instructions_text()


def test_filled_sheet_reads_back_into_kappa(written):
    _, paths, _ = written
    rows = read_csv(paths["niha"])
    for r in rows:
        r["label"] = LABEL_SETS[r["item_type"]][0]
    with paths["niha"].open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    labels = read_labels(paths["niha"])
    assert sum(len(v) for v in labels.values()) == len(rows)
    assert set(labels) == {"support", "rubric_mention", "rubric_must_not", "premise", "choice"}


# --- sample (L9) --------------------------------------------------------------------

def test_L9_sample_is_verified_tune_and_always_has_premise_and_choice_questions():
    qs = list(QUESTIONS.values())
    ids = sample_questions(qs, SPLIT, n=2)
    assert ids == ["bk002", "bk003"]                 # forced: false premise + rejected_answers
    ids3 = sample_questions(qs, SPLIT, n=3)
    assert set(ids3) == {"bk001", "bk002", "bk003"}  # no holdout, draft or abstain question


def test_sample_is_deterministic_and_checks_n():
    qs = [{"id": f"q{k:02d}", "status": "verified", "expected_behavior": "answer", "gold": {}}
          for k in range(30)]
    split = {q["id"]: "tune" for q in qs}
    assert sample_questions(qs, split, 10, seed=3) == sample_questions(qs, split, 10, seed=3)
    assert sample_questions(qs, split, 10, seed=3) != sample_questions(qs, split, 10, seed=4)
    with pytest.raises(ValueError, match="only"):
        sample_questions(qs, split, 31)
    with pytest.raises(ValueError, match="must be included"):
        sample_questions(list(QUESTIONS.values()), SPLIT, n=1)


def test_L3a_support_unit_carries_the_retrieved_passage():
    r = rec("bk001")
    r["retrieved"] = [{"doc_id": "BK-8K", "chunk_id": "BK-8K#0001", "rank": 1},
                      {"doc_id": "BK-8K", "chunk_id": "BK-8K#0002", "rank": 2}]
    chunks = {"BK-8K#0001": "Deposits rose in the quarter.",
              "BK-8K#0002": "Three months ended Sep 30 and Jun 30. " + VALID_QUOTE + " in both quarters."}
    units = judge_units(r, Q_NUM, DOC_TEXTS, chunks)
    assert "Three months ended Sep 30 and Jun 30." in units[0]["content"]
    assert units[0]["content"] == support_messages(Q_NUM["question"], r["parsed"], "BK-8K", VALID_QUOTE,
                                                   chunks["BK-8K#0002"])[1]["content"]
    assert "(not available" in judge_units(rec("bk001"), Q_NUM, DOC_TEXTS, {})[0]["content"]
