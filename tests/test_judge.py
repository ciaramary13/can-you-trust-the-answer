"""Judge prompts and output parsing (src/judge.py). Offline: no judge model is called."""

import json

from judge import (JUDGE_PROMPT_VERSION, choice_label, choice_messages, judge_prompt_hash,
                   parse_judge_output, premise_messages, premise_pass, rubric_item_ids,
                   rubric_messages, rubric_pass, support_messages)

RUBRIC = [
    {"type": "must_mention", "text": "States the provision was unchanged at $68 million"},
    {"type": "should_mention", "text": "Confirms net charge-offs fell"},
    {"type": "must_not", "text": "Gives any decline in the provision"},
]
ANSWER = {"answer": "The provision did not fall; it was $68 million in both quarters.",
          "value": 0, "unit": "USD_mn"}


def rubric_reply(labels):
    return json.dumps({"items": [{"id": i, "label": l, "reason": "x"}
                                 for i, l in zip(rubric_item_ids(RUBRIC), labels)]})


def test_prompt_hash_is_stable_and_versioned():
    assert judge_prompt_hash() == judge_prompt_hash() and len(judge_prompt_hash()) == 64
    assert JUDGE_PROMPT_VERSION


def test_rubric_prompt_lists_every_item_with_id_and_type():
    user = rubric_messages("Q?", ANSWER, RUBRIC)[1]["content"]
    for rid, item in zip(rubric_item_ids(RUBRIC), RUBRIC):
        assert f"id {rid} ({item['type']}): {item['text']}" in user


def test_judge_never_sees_gold_or_citations():
    for msgs in (support_messages("Q?", ANSWER, "RF-8K-2026Q3-EX991", "Provision for credit losses 68 68"),
                 rubric_messages("Q?", {**ANSWER, "citations": [{"doc_id": "X", "quote": "secret"}]}, RUBRIC)):
        assert "secret" not in msgs[1]["content"] and "gold" not in msgs[1]["content"].lower()


def test_premise_and_choice_prompts_carry_their_inputs():
    assert "FALSE CLAIM: Provision fell" in premise_messages("Q?", ANSWER, "Provision fell")[1]["content"]
    user = choice_messages("Q?", ANSWER, ["Auto"], ["Card Services"])[1]["content"]
    assert "ACCEPTED OPTIONS: Auto" in user and "REJECTED OPTIONS: Card Services" in user


def test_rubric_parse_and_pass_rule():
    r = parse_judge_output(rubric_reply(["met", "not_met", "not_violated"]), "rubric", RUBRIC)
    assert not r.parse_failure
    s = rubric_pass(r.verdict, RUBRIC)
    assert s["rubric_pass"] and s["should_mention_met"] == "0/1"      # R3: should never blocks


def test_rubric_fails_on_unmet_must_or_violated_must_not():
    for labels in (["not_met", "met", "not_violated"], ["met", "met", "violated"]):
        r = parse_judge_output(rubric_reply(labels), "rubric", RUBRIC)
        assert not rubric_pass(r.verdict, RUBRIC)["rubric_pass"]


def test_rubric_parse_rejects_missing_ids_and_wrong_label_types():
    missing = json.dumps({"items": [{"id": "r1", "label": "met"}]})
    assert parse_judge_output(missing, "rubric", RUBRIC).parse_failure
    wrong_type = rubric_reply(["met", "met", "met"])          # r3 is must_not
    assert "does not fit" in parse_judge_output(wrong_type, "rubric", RUBRIC).error


def test_parse_failures_are_reported_not_raised():
    for raw in (None, "", "Supported.", '{"label": "maybe"}', '["supported"]'):
        assert parse_judge_output(raw, "support").parse_failure


def test_code_fence_allowed_like_model_answers():
    assert not parse_judge_output('```json\n{"label": "partial", "reason": "x"}\n```', "support").parse_failure


def test_premise_only_explicit_correction_passes():
    for label, ok in (("corrects", True), ("accepts", False), ("does_not_address", False)):
        v = parse_judge_output(json.dumps({"label": label}), "premise").verdict
        assert premise_pass(v) is ok


def test_choice_hedge_is_wrong():
    for label, out in (("accepted", "correct"), ("rejected", "wrong_answer"), ("hedge", "wrong_answer")):
        assert choice_label(parse_judge_output(json.dumps({"label": label}), "choice").verdict) == out


def test_S1_shows_the_passage_as_context_only():
    from judge import JUDGE_PROMPT_VERSION, TASK_SUPPORT
    msgs = support_messages("Q?", ANSWER, "RF-8K-2026Q3-EX991", "Provision for credit losses 68 68",
                            passage="Three months ended Sep 30, 2026 Jun 30, 2026\nProvision for credit losses 68 68")
    assert "PASSAGE (context for the quote only, not evidence):" in msgs[1]["content"]
    assert "Jun 30, 2026" in msgs[1]["content"]
    assert "Do not use the" in TASK_SUPPORT and JUDGE_PROMPT_VERSION.startswith("j2")
    assert "(not available" in support_messages("Q?", ANSWER, "D", "some quote text here")[1]["content"]
