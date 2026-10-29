"""Tests for src/prompts.py and src/runlog.py (spec section 1, X3)."""

from output_schema import parse_model_output
from prompts import PROMPT_VERSION, SYSTEM_PROMPT, UNITS, build_messages, prompt_hash
from runlog import CallRecord, append_record, done_keys, make_run_id, read_records

CHUNKS = [{"doc_id": "WFC-8K-2026Q3-EX991", "chunk_id": "c1", "text": "Net interest income $ 12,517 12,317"}]
Q = "What net interest income did Wells Fargo report for Q3 2026, in USD millions?"


# --- prompt ----------------------------------------------------------------------

def test_prompt_contains_question_documents_and_schema():
    msgs = build_messages(Q, CHUNKS)
    user = msgs[1]["content"]
    assert Q in user and "doc_id: WFC-8K-2026Q3-EX991" in user and "12,517" in user
    for field in ["answer", "value", "unit", "insufficient_evidence", "citations"]:
        assert f'"{field}"' in msgs[0]["content"]


def test_prompt_units_match_the_scorer():
    from scoring import UNIT_GROUPS
    scorer_units = {u for g in UNIT_GROUPS.values() for u in g}
    assert {u.lower() for u in UNITS} == scorer_units


def test_prompt_states_the_citation_rules():
    assert "word for word" in SYSTEM_PROMPT and "20 characters" in SYSTEM_PROMPT


def test_prompt_hash_is_stable_and_sensitive():
    a, b = build_messages(Q, CHUNKS), build_messages(Q, CHUNKS)
    assert prompt_hash(a) == prompt_hash(b)
    changed = build_messages(Q, [{**CHUNKS[0], "text": "Net interest income $ 12,518"}])
    assert prompt_hash(a) != prompt_hash(changed)


# --- run log ---------------------------------------------------------------------

def record(question_id="wfc001", raw='{"answer": "12,517", "value": 12517, "unit": "USD_mn", '
           '"insufficient_evidence": false, "citations": []}', api_error=None):
    msgs = build_messages(Q, CHUNKS)
    p = parse_model_output(raw)
    return CallRecord(
        run_id="abc123", question_id=question_id, system="model-x+dense", provider="test",
        model_version="model-x-2026-10-01", temperature=0.0, prompt_version=PROMPT_VERSION,
        prompt_hash=prompt_hash(msgs), messages=msgs,
        retrieved=[{"doc_id": "WFC-8K-2026Q3-EX991", "chunk_id": "c1", "rank": 1, "score": 0.9, "retriever": "dense"}],
        raw_reply=raw, parse_failure=p.parse_failure, parse_error=p.error,
        parsed=p.answer.model_dump() if p.answer else None, api_error=api_error,
        corpus_lock_hash="lock", questions_hash="qs")


def test_X3_record_round_trips(tmp_path):
    path = tmp_path / "calls.jsonl"
    append_record(path, record())
    [r] = read_records(path)
    assert r.parsed["value"] == 12517 and not r.parse_failure


def test_O3_parse_failure_is_logged_not_dropped(tmp_path):
    path = tmp_path / "calls.jsonl"
    append_record(path, record(raw="The answer is 12,517."))
    [r] = read_records(path)
    assert r.parse_failure and r.parsed is None and r.raw_reply == "The answer is 12,517."


def test_log_is_append_only(tmp_path):
    path = tmp_path / "calls.jsonl"
    append_record(path, record("wfc001"))
    first = path.read_text(encoding="utf-8")
    append_record(path, record("wfc002"))
    assert path.read_text(encoding="utf-8").startswith(first)
    assert len(read_records(path)) == 2


def test_resume_skips_done_calls_but_retries_api_errors(tmp_path):
    path = tmp_path / "calls.jsonl"
    append_record(path, record("wfc001"))
    append_record(path, record("wfc002", raw=None, api_error="timeout"))
    assert done_keys(path) == {("abc123", "wfc001", "model-x+dense")}


def test_run_id_ignores_key_order():
    assert make_run_id({"model": "x", "temperature": 0}) == make_run_id({"temperature": 0, "model": "x"})
    assert make_run_id({"model": "x"}) != make_run_id({"model": "y"})