"""Tests for src/split.py. Test names start with the rule they pin down.

The committed split file is checked too: if someone regenerates or hand-edits
it, these tests say so before any tuning happens on a changed holdout."""

from collections import Counter

from split import (choose_holdout, families, family_of, holdout_hash, load_questions,
                   passes_rules, read_split)

QS = load_questions()
SPLIT = read_split()
HOLD = [q for q in QS if SPLIT[q["id"]] == "holdout"]

# Fingerprint of the agreed holdout. Changing the holdout means changing this
# line on purpose, in a PR the whole team (and WCTQ) can see.
FROZEN_FINGERPRINT = "ab3db14b80c7"   # 30 Nov 2026: 25 wave-2 drafts (Niharika); 5 new holdout (bac014, gs008, hban009, key011, wfc014) drawn with random.Random(20261130) among non-false-premise drafts, at most 1 abstention, 5 distinct banks; existing 20 unchanged (was c09345c27f99)
#   # 20 Nov 2026: Ciara's 30 wave-1 drafts; 6 new holdout (bac012, gs006, ms007, rf007, mtb006, schw006), existing 14 unchanged (was ae5f86c50709)


def test_split_file_covers_every_question_once():
    assert set(SPLIT) == {q["id"] for q in QS}
    assert set(SPLIT.values()) == {"tune", "holdout"}


def test_holdout_is_frozen():
    assert holdout_hash([q["id"] for q in HOLD]) == FROZEN_FINGERPRINT


def test_H1_perturbed_question_joins_its_source_family():
    jpm014 = next(q for q in QS if q["id"] == "jpm014")
    assert family_of(jpm014) == "jpm001"


def test_H1_families_are_never_split():
    for name, members in families(QS).items():
        assert len({SPLIT[q["id"]] for q in members}) == 1, name


def test_H2_holdout_is_20_percent():
    assert len(HOLD) == round(0.2 * len(QS))


def test_H3_holdout_has_each_special_case_and_tuning_keeps_some():
    beh = Counter(q["expected_behavior"] for q in HOLD)
    assert beh["correct_premise"] == 1 and 1 <= beh["abstain"] <= 2
    tune = Counter(q["expected_behavior"] for q in QS if SPLIT[q["id"]] == "tune")
    assert tune["correct_premise"] >= 1 and tune["abstain"] >= 1


def test_H3_rejects_a_holdout_without_false_premise():
    no_fp = [q for q in QS if q["expected_behavior"] == "answer"][:7] + \
            [q for q in QS if q["expected_behavior"] == "abstain"][:1]
    assert not passes_rules(no_fp, 8)


def test_H4_holdout_covers_every_bank_and_task_type():
    assert {q["companies"][0]["ticker"] for q in HOLD} == {q["companies"][0]["ticker"] for q in QS}
    assert {q["task_type"] for q in HOLD} == {q["task_type"] for q in QS}


def test_H5_same_seed_same_split():
    a = choose_holdout(QS, seed=1, n_candidates=2_000)
    b = choose_holdout(QS, seed=1, n_candidates=2_000)
    assert [q["id"] for q in a] == [q["id"] for q in b]
