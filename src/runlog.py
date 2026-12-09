"""Per-call run log (spec X3, O3). One JSON line per model call, append-only.

Scoring reads these files and never calls a model, so scorers can be fixed and
re-run without paying for new model calls. The log is also what makes a run
resumable: anything already logged is skipped.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class RetrievedChunk(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_id: str
    chunk_id: str
    rank: int = Field(ge=1)
    score: float | None = None
    retriever: str                      # "dense" | "bm25"


class CallRecord(BaseModel):
    """Everything needed to audit, re-score or reproduce one model call."""
    model_config = ConfigDict(extra="forbid")

    # what was run
    run_id: str                         # hash of the run config (make_run_id)
    question_id: str
    system: str                         # e.g. "gpt-x+dense"
    provider: str
    model_version: str                  # exact, pinned model string
    temperature: float | None           # None = provider does not allow setting it
    prompt_version: str
    prompt_hash: str
    messages: list[dict]                # the full prompt as sent
    retrieved: list[RetrievedChunk]     # what the model saw, in order
    # what came back
    raw_reply: str | None               # exact text, before any parsing
    parse_failure: bool
    parse_error: str | None = None
    parsed: dict | None = None          # ModelAnswer as dict, None on parse failure
    api_error: str | None = None        # call failed after retries
    # cost and timing
    latency_ms: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    # versions (X3)
    corpus_lock_hash: str
    questions_hash: str
    timestamp_utc: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))


def file_hash(path: str | Path) -> str:
    """SHA-256 of a file's bytes, e.g. data/corpus_lock.csv or the questions file."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def make_run_id(config: dict) -> str:
    """Same config -> same run_id, regardless of key order."""
    canonical = json.dumps(config, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]


def append_record(path: str | Path, record: CallRecord) -> None:
    """Append one line. Never rewrites earlier lines."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8", newline="\n") as f:
        f.write(record.model_dump_json() + "\n")


def read_records(path: str | Path) -> list[CallRecord]:
    p = Path(path)
    if not p.exists():
        return []
    return [CallRecord.model_validate_json(line)
            for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def done_keys(path: str | Path) -> set[tuple[str, str, str]]:
    """(run_id, question_id, system) already logged without an API error, so a
    crashed run resumes where it stopped and failed calls get retried."""
    return {(r.run_id, r.question_id, r.system) for r in read_records(path) if r.api_error is None}


def final_records(records: list) -> list:
    """One record per (run_id, question_id, system): the last call without an API
    error, or the last call if every attempt failed. A resumed run appends a new
    record after a failed one, so scoring and labelling must use this, not every
    line. Works on CallRecord objects and on their model_dump() dicts."""
    def get(r, k):
        return r[k] if isinstance(r, dict) else getattr(r, k)
    best: dict = {}
    order: list = []
    for r in records:
        key = (get(r, "run_id"), get(r, "question_id"), get(r, "system"))
        if key not in best:
            order.append(key)
            best[key] = r
        elif get(r, "api_error") is None or get(best[key], "api_error") is not None:
            best[key] = r
    return [best[k] for k in order]
