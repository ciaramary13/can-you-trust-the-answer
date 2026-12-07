"""Judge pass (src/judge_run.py). Offline: a fake judge client, hand-made run-log
records (as in tests/test_label.py); no model is called. G1-G5 are judge_run.py's
design choices."""

import json

import pytest

from judge_run import check_family, judge_items, write_csv
from kappa import LABEL_SETS, read_labels
from label import build_items
from test_label import DOC_TEXTS, QUESTIONS, SPLIT, rec


class FakeJudge:
    """Answers each task with a valid label; `bad_first` garbage replies first."""
    provider = "openrouter/fake"

    def __init__(self, bad_first=0):
        self.bad_left = bad_first
        self.calls = 0

    def call(self, messages, model, temperature):
        self.calls += 1
        if self.bad_left:
            self.bad_left -= 1
            return "Sure! Here is my verdict: supported", 10, 5
        system, user = messages[0]["content"], messages[1]["content"]
        if "QUOTE supports" in system:
            reply = {"label": "supported", "reason": "x"}
        elif "rubric item" in system:
            lab = "not_violated" if "(must_not)" in user else "met"
            reply = {"items": [{"id": "r1", "label": lab, "reason": "x"}]}
        elif "FALSE CLAIM" in system:
            reply = {"label": "corrects", "reason": "x"}
        else:
            reply = {"label": "accepted", "reason": "x"}
        return json.dumps(reply), 100, 20


RECS = [rec("bk001"), rec("bk002"), rec("bk003", answer="Auto, unlike Card Services.")]


@pytest.fixture
def items():
    return build_items(RECS, QUESTIONS, DOC_TEXTS, SPLIT)


def lines(path):
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def test_G1_G2_every_item_gets_a_valid_label_under_the_same_id(items, tmp_path):
    out = judge_items(items, QUESTIONS, FakeJudge(), "fakejudge/j-1", 0.0, tmp_path / "j.jsonl",
                      price_in=1.0, price_out=2.0)
    got = lines(out)
    assert [g["item_id"] for g in got] == [i["item_id"] for i in items]
    for g in got:
        assert g["label"] in LABEL_SETS[g["item_type"]]
        assert g["judge_prompt_version"].startswith("j3") and len(g["judge_prompt_hash"]) == 64
    must_not = [g for g in got if g["item_type"] == "rubric_must_not"]
    assert must_not and all(g["label"] == "not_violated" for g in must_not)
    assert {g["item_type"] for g in got} == {"support", "rubric_mention", "rubric_must_not", "premise", "choice"}
    assert got[0]["cost_usd"] == pytest.approx((100 * 1.0 + 20 * 2.0) / 1e6)


def test_G3_unparsable_reply_is_asked_again(items, tmp_path):
    judge = FakeJudge(bad_first=2)
    out = judge_items(items[:1], QUESTIONS, judge, "fakejudge/j-1", 0.0, tmp_path / "j.jsonl")
    (g,) = lines(out)
    assert g["label"] == "supported" and len(g["attempts"]) == 3 and judge.calls == 3


def test_G3_still_unparsable_is_blank_never_guessed(items, tmp_path):
    out = judge_items(items[:1], QUESTIONS, FakeJudge(bad_first=99), "fakejudge/j-1", 0.0,
                      tmp_path / "j.jsonl", parse_tries=3)
    (g,) = lines(out)
    assert g["label"] is None and all(a["error"] for a in g["attempts"])
    csv_path = write_csv([out], tmp_path / "judge.csv")
    assert read_labels(csv_path, allow_blank=True)["support"] == {g["item_id"]: None}


def test_G5_rerun_resumes(items, tmp_path):
    out = tmp_path / "j.jsonl"
    judge_items(items, QUESTIONS, FakeJudge(), "fakejudge/j-1", 0.0, out)
    again = FakeJudge()
    judge_items(items, QUESTIONS, again, "fakejudge/j-1", 0.0, out)
    assert again.calls == 0 and len(lines(out)) == len(items)


def test_G4_judge_from_a_tested_maker_is_refused():
    recs = [{"model_version": "google/model-under-test"}, {"model_version": "anthropic/claude-x"}]
    with pytest.raises(SystemExit, match="S2"):
        check_family("google/judge-model", recs)
    check_family("somelab/judge-model", recs)            # different maker: fine


def test_csv_for_kappa_follows_the_label_key(items, tmp_path):
    out = judge_items(items, QUESTIONS, FakeJudge(), "fakejudge/j-1", 0.0, tmp_path / "j.jsonl")
    key = tmp_path / "key.csv"
    key.write_text("item_id,item_type\n" + "".join(f"{i['item_id']},{i['item_type']}\n" for i in items[:3]))
    labels = read_labels(write_csv([out], tmp_path / "judge.csv", key))
    assert sum(len(v) for v in labels.values()) == 3
    key.write_text("item_id,item_type\nnot-judged,support\n")
    with pytest.raises(SystemExit, match="not labelled"):
        write_csv([out], tmp_path / "judge2.csv", key)
