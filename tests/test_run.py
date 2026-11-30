"""End-to-end runner with the fake client and a tiny in-memory index: no
filings, no embedding model, no API."""

import json
from argparse import Namespace

from chunker import Chunk
from recall import QUESTIONS_PATH
import pytest

import run as run_mod
from run import FakeClient, OpenRouterClient, excluded_docs, pick_questions, run, score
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


# --- OpenRouter client (no network: requests.post is replaced) -----------------

class _Reply:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


def _fake_post(reply, seen):
    def post(url, json, timeout, headers):
        seen.update(url=url, body=json, headers=headers)
        return _Reply(reply)
    return post


OK_REPLY = {"provider": "DeepInfra", "choices": [{"message": {"content": "{}"}}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 3}}


def test_openrouter_pins_one_host_with_fallbacks_off(monkeypatch):
    import requests
    seen = {}
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(requests, "post", _fake_post(OK_REPLY, seen))
    c = OpenRouterClient("deepinfra")
    assert c.call([{"role": "user", "content": "q"}], "meta-llama/x", 0.0) == ("{}", 11, 3)
    assert seen["body"]["provider"] == {"order": ["deepinfra"], "allow_fallbacks": False}
    assert seen["body"]["model"] == "meta-llama/x" and seen["body"]["temperature"] == 0.0
    assert seen["headers"]["Authorization"] == "Bearer test-key"
    assert c.provider == "openrouter/deepinfra"          # goes into the run config and run_id


def test_openrouter_reply_from_another_host_is_an_error(monkeypatch):
    import requests
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(requests, "post", _fake_post({**OK_REPLY, "provider": "Together"}, {}))
    with pytest.raises(RuntimeError, match="pinned"):
        OpenRouterClient("deepinfra").call([{"role": "user", "content": "q"}], "m", 0.0)


def test_openrouter_requires_a_pinned_host():
    with pytest.raises(SystemExit):
        OpenRouterClient(None)


def test_optional_settings_are_read_from_dotenv(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text('OPENAI_BASE_URL="https://gateway.example/v1"\r\n', encoding="utf-8")
    monkeypatch.setattr(run_mod, "PROJECT_ROOT", tmp_path)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    assert run_mod._dotenv("OPENAI_BASE_URL") == "https://gateway.example/v1"
    assert run_mod._dotenv("NOT_SET_ANYWHERE") is None



# --- saved retrieval (spec T5) ------------------------------------------------------

def write_retrieval(path, qids, side="tune", order=None):
    order = order or [f"JPM-8K-2026Q3-EX991#{i:04d}" for i in (7, 6, 5, 4, 3, 2, 1, 0)]
    with open(path, "w", encoding="utf-8") as fh:
        for q in qids:
            fh.write(json.dumps({"question_id": q, "side": side, "retriever": "dense50+fake-rerank",
                                 "order": order, "scores": [1.0 - i / 10 for i in range(len(order))]}) + "\r\n")


def test_run_uses_saved_retrieval_in_its_order(tmp_path):
    first = run(args(tmp_path, n=None), index=tiny_index())
    ids = [r.question_id for r in read_records(first)][:3]
    rf = tmp_path / "ret.jsonl"
    write_retrieval(rf, ids)
    log = run(args(tmp_path, ids=ids, retrieval_file=str(rf)), index=tiny_index())
    recs = read_records(log)
    assert log != first                                         # different retrieval -> different run_id
    assert all(r.system.endswith("dense50+fake-rerank@5") for r in recs)
    assert [c.chunk_id for c in recs[0].retrieved] == [f"JPM-8K-2026Q3-EX991#{i:04d}" for i in (7, 6, 5, 4, 3)]
    assert all(c.retriever == "dense50+fake-rerank" for c in recs[0].retrieved)


def test_saved_retrieval_must_cover_every_question_on_the_same_side(tmp_path):
    first = run(args(tmp_path, n=None), index=tiny_index())
    ids = [r.question_id for r in read_records(first)][:2]
    rf = tmp_path / "ret.jsonl"
    write_retrieval(rf, ids[:1])
    with pytest.raises(SystemExit, match="missing"):
        run(args(tmp_path, ids=ids, retrieval_file=str(rf)), index=tiny_index())
    write_retrieval(rf, ids, side="holdout")
    with pytest.raises(SystemExit, match="other split"):
        run(args(tmp_path, ids=ids, retrieval_file=str(rf)), index=tiny_index())


def test_temperature_none_is_left_out_of_the_request(monkeypatch):
    import requests
    seen = {}
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    monkeypatch.setattr(requests, "post", _fake_post(OK_REPLY, seen))
    assert run_mod._temperature("none") is None and run_mod._temperature("0") == 0.0
    OpenRouterClient("deepinfra").call([{"role": "user", "content": "q"}], "m", run_mod._temperature("None"))
    assert "temperature" not in seen["body"]


def test_k_sets_how_many_saved_chunks_the_model_sees(tmp_path):
    first = run(args(tmp_path, n=None), index=tiny_index())
    ids = [r.question_id for r in read_records(first)][:2]
    rf = tmp_path / "ret.jsonl"
    write_retrieval(rf, ids)                                 # 8 candidates per question
    log5 = run(args(tmp_path, ids=ids, retrieval_file=str(rf)), index=tiny_index())
    log8 = run(args(tmp_path, ids=ids, retrieval_file=str(rf), k=8), index=tiny_index())
    assert log5 != log8                                      # k is part of the run id
    assert len(read_records(log8)[0].retrieved) == 8 and read_records(log8)[0].system.endswith("@8")
    with pytest.raises(SystemExit, match="fewer candidates"):
        run(args(tmp_path, ids=ids, retrieval_file=str(rf), k=20), index=tiny_index())
