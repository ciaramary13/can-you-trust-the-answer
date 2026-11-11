"""End-to-end runner with the fake client and a tiny in-memory index: no
filings, no embedding model, no API."""

import json
from argparse import Namespace

from chunker import Chunk
from recall import QUESTIONS_PATH
from run import FakeClient, excluded_docs, pick_questions, run, score
from runlog import read_records
from search import Index


def tiny_index():
    chunks = [Chunk(f"JPM-8K-2026Q3-EX991#{i:04d}", "JPM-8K-2026Q3-EX991", "JPM", "2026Q3",
                    "release", "", False, f"Net interest income was $27.0 billion in chunk {i}.")
              for i in range(8)]
    chunks.append(Chunk("RF-10Q-2026Q2#0000", "RF-10Q-2026Q2", "RF", "2026Q2", "10q", "", False,
                        "Regions other income was reported for the quarter."))
    return Index(chunks, embed=False)


def args(tmp_path, **kw):
    base = dict(client="fake", model="fake-1", retriever="bm25", temperature=0.0, n=3, ids=None,
                holdout=False, price_in=1.0, price_out=2.0, questions=str(QUESTIONS_PATH),
                out_dir=str(tmp_path))
    base.update(kw)
    return Namespace(**base)


def test_run_logs_every_question_and_resumes(tmp_path):
    idx = tiny_index()
    log = run(args(tmp_path), index=idx)
    recs = read_records(log)
    assert len(recs) == 3
    assert all(len(r.retrieved) == 5 and not r.parse_failure and r.cost_usd for r in recs)
    run(args(tmp_path), index=idx)                 # same config: nothing new is called
    assert len(read_records(log)) == 3


def test_score_writes_rows_for_every_call(tmp_path):
    log = run(args(tmp_path), index=tiny_index())
    rows = score(log)
    assert len(rows) == 3 and all("abstention" in r for r in rows)
    assert (tmp_path / f"{log.stem}_scores.jsonl").exists()


def test_removed_evidence_documents_are_excluded():
    q = {"perturbation": {"type": "removed_evidence", "source_id": "x", "removed_doc_ids": ["A", "B"]}}
    assert excluded_docs(q) == {"A", "B"} and excluded_docs({}) == set()


def test_pick_questions_is_deterministic():
    qs = [{"id": i} for i in ("b", "a", "c")]
    assert [q["id"] for q in pick_questions(qs, 2, None)] == ["a", "b"]
    assert [q["id"] for q in pick_questions(qs, None, ["c"])] == ["c"]


def test_fake_client_abstains_without_documents():
    text, _, _ = FakeClient().call([{"role": "user", "content": "Question: x"}], "f", 0)
    assert json.loads(text)["insufficient_evidence"] is True
