"""Reranking over fixed dense candidates (src/rerank.py, spec T5). Offline: the
rerank API is replaced by a fake, no index or model is loaded."""

import json

import pytest

from rerank import (append_rows, evaluate, first_hit, head_to_head, recall_of_file, retrieval_rows, mcnemar_exact, openrouter_scorer, recall_at, rerank_file,
                    write_candidates, write_results)


def cand_row(qid, ids, relevant):
    return {"question_id": qid, "query": f"question {qid}", "relevant": relevant,
            "candidates": [{"chunk_id": c, "text": f"text of {c}"} for c in ids]}


ROWS = [cand_row("q1", ["a", "b", "c", "d", "e", "g1"], ["g1"]),   # dense misses at 5, gold at 6
        cand_row("q2", ["g2", "b", "c", "d", "e", "f"], ["g2"]),   # dense hit at 1
        cand_row("q3", ["a", "b", "c", "d", "e", "f"], []),        # no gold chunk: not measurable
        cand_row("q4", ["a", "b", "c", "d", "e", "g4"], ["g4"])]   # dense miss at 5


@pytest.fixture
def cands(tmp_path):
    return write_candidates(ROWS, tmp_path / "rerank_candidates_tune.jsonl")


def scorer_preferring(prefix):
    """Fake reranker: chunk ids starting with `prefix` go to the top."""
    def score(query, docs):
        return [1.0 if d.startswith(f"text of {prefix}") else 0.0 for d in docs], {"served_model": "fake"}
    return score


# --- metrics ---------------------------------------------------------------------

def test_recall_and_first_hit_match_recall_py():
    order = ["a", "b", "g", "c"]
    assert first_hit(order, ["g"]) == 3 and first_hit(order, ["z"]) is None
    assert recall_at(order, ["g"], 2) == 0 and recall_at(order, ["g"], 3) == 1


@pytest.mark.parametrize("b,c,p", [(0, 0, 1.0), (1, 1, 1.0), (0, 6, 2 / 64), (2, 10, 2 * 79 / 4096)])
def test_mcnemar_exact(b, c, p):
    assert mcnemar_exact(b, c) == pytest.approx(p)
    assert mcnemar_exact(c, b) == pytest.approx(p)


# --- candidate file (R1) -----------------------------------------------------------

def test_R1_candidate_file_is_never_overwritten(cands):
    with pytest.raises(FileExistsError):
        write_candidates(ROWS, cands)


# --- reranking (R2) --------------------------------------------------------------

def test_rerank_reorders_and_resumes(cands, tmp_path, capsys):
    out = rerank_file(scorer_preferring("g"), "fake", cands, tmp_path, info={"requested_model": "fake-1"})
    rows = {r["question_id"]: r for r in map(json.loads, out.read_text().splitlines())}
    assert rows["q1"]["order"][0] == "g1" and rows["q1"]["requested_model"] == "fake-1"
    assert rows["q3"]["order"] == ["a", "b", "c", "d", "e", "f"]      # ties keep dense order
    capsys.readouterr()
    rerank_file(scorer_preferring("g"), "fake", cands, tmp_path)
    assert "reranked" not in capsys.readouterr().out                   # all done: nothing re-run
    assert len(out.read_text().splitlines()) == 4


def test_scorer_must_score_every_candidate(cands, tmp_path):
    with pytest.raises(ValueError, match="scores for"):
        rerank_file(lambda q, docs: ([1.0], {}), "bad", cands, tmp_path)


class _Reply:
    def __init__(self, d):
        self.d = d

    def raise_for_status(self):
        pass

    def json(self):
        return self.d


def test_openrouter_request_pins_host_and_asks_for_all_candidates():
    seen = {}

    def post(url, json, timeout, headers):
        seen.update(url=url, body=json, headers=headers)
        return _Reply({"model": "cohere/rerank-x", "results": [{"index": 1, "relevance_score": 0.9},
                                                                {"index": 0, "relevance_score": 0.1}]})
    scores, info = openrouter_scorer("cohere/rerank-x", "cohere", "k", post=post)("q", ["d0", "d1"])
    assert scores == [0.1, 0.9] and info["served_model"] == "cohere/rerank-x"
    assert seen["url"].endswith("/rerank")
    assert seen["body"]["top_n"] == 2 and seen["body"]["documents"] == ["d0", "d1"]
    assert seen["body"]["provider"] == {"order": ["cohere"], "allow_fallbacks": False}
    assert seen["headers"]["Authorization"] == "Bearer k"


def test_openrouter_reply_missing_a_candidate_is_an_error():
    post = lambda url, json, timeout, headers: _Reply({"results": [{"index": 0, "relevance_score": 1}]})
    with pytest.raises(ValueError, match="not each"):
        openrouter_scorer("m", "h", "k", post=post)("q", ["d0", "d1"])


# --- evaluation --------------------------------------------------------------------

def test_evaluate_counts_gains_losses_on_the_same_questions(cands, tmp_path):
    good = rerank_file(scorer_preferring("g"), "good", cands, tmp_path)
    bad = rerank_file(scorer_preferring("f"), "bad", cands, tmp_path)   # pushes g2 to rank 2 in q2
    per_q, summary = evaluate(cands, [good, bad])
    s = {r["system"]: r for r in summary}
    assert s["dense"]["n"] == 3 and s["dense"]["not_measurable"] == 1
    assert s["dense"]["recall@5"] == pytest.approx(1 / 3, abs=1e-3)       # rounded to 3 decimals
    assert s["good"]["recall@5"] == 1.0
    assert (s["good"]["gained_vs_dense@5"], s["good"]["lost_vs_dense@5"]) == (2, 0)
    assert s["bad"]["recall@1"] == 0.0
    paths = write_results(per_q, summary, tmp_path, stamp="test")
    assert all(p.exists() for p in paths)


def test_reranked_file_must_match_the_candidates(cands, tmp_path):
    out = rerank_file(scorer_preferring("g"), "x", cands, tmp_path)
    lines = out.read_text().splitlines()
    out.write_text("\n".join(lines[:-1]) + "\n")                       # one question missing
    with pytest.raises(ValueError, match="questions differ"):
        evaluate(cands, [out])
    row = json.loads(lines[0])
    row["order"][0] = "intruder"
    out.write_text("\n".join([json.dumps(row)] + lines[1:]) + "\n")
    with pytest.raises(ValueError, match="re-ordering"):
        evaluate(cands, [out])


def test_head_to_head_compares_rerankers_only(cands, tmp_path):
    good = rerank_file(scorer_preferring("g"), "good", cands, tmp_path)
    bad = rerank_file(scorer_preferring("f"), "bad", cands, tmp_path)
    per_q, _ = evaluate(cands, [good, bad])
    (h,) = head_to_head(per_q)
    assert (h["first"], h["second"]) == ("bad", "good")
    assert (h["only_first@5"], h["only_second@5"]) == (0, 2)
    assert h["mcnemar_p"] == pytest.approx(0.5)


# --- saved retrieval for model runs ----------------------------------------------

QS = [{"id": "q2", "question": "two?", "expected_behavior": "answer"},
      {"id": "q1", "question": "one?", "expected_behavior": "answer",
       "perturbation": {"type": "removed_evidence", "removed_doc_ids": ["DOC-X"]}}]


def dense_top(q):
    return [(f"{q['id']}-c{i}", f"text {i}{' gold' if i == 4 else ''}") for i in range(6)]


def gold_last(q):
    return [f"{q['id']}-c4"]


def prefer_gold(query, docs):
    return [1.0 if "gold" in d else 0.0 for d in docs], {"served_model": "fake"}


def test_retrieval_rows_rerank_once_and_skip_done(tmp_path):
    out = tmp_path / "cohere_tune.jsonl"
    assert append_rows(out, retrieval_rows(QS, "tune", dense_top, gold_last, prefer_gold, "dense6+fake")) == 2
    rows = [json.loads(l) for l in out.read_text().splitlines()]
    assert [r["question_id"] for r in rows] == ["q1", "q2"]
    assert rows[0]["order"][0] == "q1-c4" and rows[0]["dense"][0] == "q1-c0"
    assert rows[0]["excluded_doc_ids"] == ["DOC-X"] and rows[1]["excluded_doc_ids"] == []
    assert rows[0]["side"] == "tune" and rows[0]["retriever"] == "dense6+fake"
    again = retrieval_rows(QS, "tune", dense_top, gold_last, prefer_gold, "dense6+fake", done={"q1", "q2"})
    assert list(again) == []


def test_recall_of_saved_file_compares_dense_and_reranked(tmp_path):
    out = tmp_path / "f.jsonl"
    append_rows(out, retrieval_rows(QS, "tune", dense_top, gold_last, prefer_gold, "dense6+fake"))
    dense, reranked = recall_of_file(out)
    assert dense["recall@1"] == 0.0 and dense["recall@5"] == 1.0
    assert reranked["system"] == "dense6+fake" and reranked["recall@1"] == 1.0
