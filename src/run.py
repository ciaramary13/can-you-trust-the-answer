"""End-to-end runner: retrieve -> prompt -> model -> parse -> log -> score.

Fixed top-5 condition (spec T3): the same retriever and k for every model, no
bank or quarter filter. Removed-evidence questions exclude their removed
documents from retrieval, so the model cannot see the evidence (spec H/T4).

    # dry run with a stand-in model: checks the whole pipeline, costs nothing
    python src/run.py run --client fake --model fake-1 --n 5

    # real run (key in .env or the environment; see CLIENTS below)
    python src/run.py run --client openai --model gpt-x-2026-xx-xx --n 5 \\
        --price-in 2.50 --price-out 10.00
    python src/run.py run --client anthropic --model claude-x --n 5
    python src/run.py run --client openrouter --model <vendor>/<model> --provider <host> --n 5 \\
        --price-in <USD per 1M in> --price-out <USD per 1M out>

    # score a log (never calls a model, so it can be re-run for free)
    python src/run.py score runs/<run_id>.jsonl

    # with saved reranked retrieval (spec T5; built once by src/rerank.py retrieval)
    python src/run.py run --client openrouter --model <vendor>/<model> --provider <host> \\
        --retrieval-file data/retrieval/cohere_tune.jsonl --n 5

Only TUNE questions are run unless --holdout is given (spec 9b). The log is
append-only and resumable: re-running the same command skips logged calls.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from output_schema import parse_model_output  # noqa: E402
from prompts import PROMPT_VERSION, build_messages, prompt_hash  # noqa: E402
from recall import QUESTIONS_PATH, load_split, select_split, tickers_of  # noqa: E402
from runlog import (CallRecord, RetrievedChunk, append_record, done_keys,  # noqa: E402
                    file_hash, final_records, make_run_id, read_records)
from search import Hit  # noqa: E402
from scoring import (abstention_outcome, html_to_text, normalize, score_categorical,  # noqa: E402
                     score_citations, score_numeric)

RUNS_DIR = PROJECT_ROOT / "runs"
CORPUS_LOCK = PROJECT_ROOT / "data" / "corpus_lock.csv"
RAW_DIR = PROJECT_ROOT / "data" / "raw"
TOP_K = 5


# --- model clients -------------------------------------------------------------
# Each client: call(messages, model, temperature) -> (text, input_tokens, output_tokens)

class FakeClient:
    """Stand-in model for dry runs and tests. Answers from the top chunk: cites
    its first 60 characters and abstains when nothing was retrieved."""
    provider = "fake"

    def call(self, messages, model, temperature):
        user = messages[-1]["content"]
        if "=== doc_id:" not in user:
            reply = {"answer": "The documents do not say.", "value": None, "unit": None,
                     "insufficient_evidence": True, "citations": []}
        else:
            block = user.split("=== doc_id: ", 1)[1]
            doc_id, rest = block.split(" ===\n", 1)
            quote = rest.split("\n=== doc_id:", 1)[0].strip()[:60]
            reply = {"answer": "See citation.", "value": None, "unit": None,
                     "insufficient_evidence": False,
                     "citations": [{"doc_id": doc_id, "quote": quote}]}
        return json.dumps(reply), len(user) // 4, 50


def _dotenv(name: str) -> str | None:
    """A setting from the environment, or from .env (gitignored) if it is not set there."""
    if name not in os.environ and (PROJECT_ROOT / ".env").exists():
        for line in (PROJECT_ROOT / ".env").read_text(encoding="utf-8").splitlines():
            if line.strip().startswith(f"{name}="):
                os.environ[name] = line.split("=", 1)[1].strip().strip('"')
    return os.environ.get(name) or None


def _env(name: str) -> str:
    value = _dotenv(name)
    if not value:
        raise SystemExit(f"{name} is not set (put it in .env, which is gitignored)")
    return value


class OpenAIClient:
    """Any OpenAI-compatible chat-completions endpoint. OPENAI_API_KEY, and
    OPENAI_BASE_URL if the course gateway is not api.openai.com."""
    provider = "openai"

    def call(self, messages, model, temperature):
        import requests
        base = (_dotenv("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        body = {"model": model, "messages": messages}
        if temperature is not None:
            body["temperature"] = temperature
        r = requests.post(f"{base}/chat/completions", json=body, timeout=120,
                          headers={"Authorization": f"Bearer {_env('OPENAI_API_KEY')}"})
        r.raise_for_status()
        d = r.json()
        u = d.get("usage", {})
        return d["choices"][0]["message"]["content"], u.get("prompt_tokens"), u.get("completion_tokens")


class AnthropicClient:
    """Anthropic Messages API. ANTHROPIC_API_KEY."""
    provider = "anthropic"

    def call(self, messages, model, temperature):
        import requests
        system = "\n".join(m["content"] for m in messages if m["role"] == "system")
        body = {"model": model, "max_tokens": 1024, "system": system,
                "messages": [m for m in messages if m["role"] != "system"]}
        if temperature is not None:
            body["temperature"] = temperature
        r = requests.post("https://api.anthropic.com/v1/messages", json=body, timeout=120,
                          headers={"x-api-key": _env("ANTHROPIC_API_KEY"),
                                   "anthropic-version": "2023-06-01"})
        r.raise_for_status()
        d = r.json()
        text = "".join(b.get("text", "") for b in d["content"] if b.get("type") == "text")
        return text, d["usage"]["input_tokens"], d["usage"]["output_tokens"]


def _norm_host(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch.isalnum())


class OpenRouterClient:
    """OpenRouter (OpenAI-compatible). OPENROUTER_API_KEY.

    OpenRouter can serve one model from several hosts, whose outputs can differ
    (quantisation, context limits). So every call is pinned to ONE host with
    fallbacks off, the host is part of `provider` (and so of the run_id, X3), and
    a reply that reports a different host is an error, never silently logged."""
    URL = "https://openrouter.ai/api/v1/chat/completions"

    def __init__(self, host: str | None):
        if not host:
            raise SystemExit("--provider <host> is required with --client openrouter (spec X3: pinned host)")
        self.host = host
        self.provider = f"openrouter/{host}"

    def body(self, messages, model, temperature) -> dict:
        body = {"model": model, "messages": messages,
                "provider": {"order": [self.host], "allow_fallbacks": False}}
        if temperature is not None:
            body["temperature"] = temperature
        return body

    def call(self, messages, model, temperature):
        import requests
        r = requests.post(self.URL, json=self.body(messages, model, temperature), timeout=180,
                          headers={"Authorization": f"Bearer {_env('OPENROUTER_API_KEY')}"})
        r.raise_for_status()
        d = r.json()
        if d.get("error"):
            raise RuntimeError(f"OpenRouter error: {d['error']}")
        served = d.get("provider")
        if served and _norm_host(self.host) not in _norm_host(served) and _norm_host(served) not in _norm_host(self.host):
            raise RuntimeError(f"served by {served!r}, but the run is pinned to {self.host!r}")
        u = d.get("usage") or {}
        return d["choices"][0]["message"]["content"], u.get("prompt_tokens"), u.get("completion_tokens")


CLIENTS = {"fake": FakeClient, "openai": OpenAIClient, "anthropic": AnthropicClient,
           "openrouter": OpenRouterClient}


# --- run -----------------------------------------------------------------------

def excluded_docs(q: dict) -> set[str]:
    p = q.get("perturbation") or {}
    return set(p.get("removed_doc_ids", [])) if p.get("type") == "removed_evidence" else set()


def pick_questions(questions: list[dict], n: int | None, ids: list[str] | None) -> list[dict]:
    """--ids wins; otherwise the first n by id, which is deterministic and spans banks."""
    if ids:
        by_id = {q["id"]: q for q in questions}
        missing = [i for i in ids if i not in by_id]
        if missing:
            raise SystemExit(f"not on this side of the split: {', '.join(missing)}")
        return [by_id[i] for i in ids]
    return sorted(questions, key=lambda q: q["id"])[:n] if n else questions


def call_with_retries(client, messages, model, temperature, tries=3):
    for attempt in range(tries):
        try:
            t0 = time.monotonic()
            text, tin, tout = client.call(messages, model, temperature)
            return text, tin, tout, int((time.monotonic() - t0) * 1000), None
        except Exception as e:  # noqa: BLE001 - logged, run continues
            err = f"{type(e).__name__}: {e}"
            if attempt < tries - 1:
                time.sleep(2 ** attempt * 2)
    return None, None, None, None, err


def load_retrieval(path: Path, side: str, question_ids: list[str]) -> tuple[dict[str, dict], str]:
    """Saved retrieval (spec T5): question id -> row, and the retriever label.
    Every question to run must be in the file, on the same side of the split:
    a missing question is an error, never a silent fallback to dense."""
    rows = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            rows[r["question_id"]] = r
    wrong_side = sorted(q for q in question_ids if q in rows and rows[q]["side"] != side)
    missing = sorted(q for q in question_ids if q not in rows)
    if wrong_side or missing:
        raise SystemExit(f"{Path(path).name} cannot serve these questions: missing {missing[:8]}, "
                         f"other split {wrong_side[:8]} (build them with src/rerank.py retrieval)")
    labels = {r["retriever"] for r in rows.values()}
    if len(labels) != 1:
        raise SystemExit(f"{Path(path).name} mixes retrievers: {sorted(labels)}")
    return rows, labels.pop()


def run(args, index=None) -> Path:
    questions = [json.loads(l) for l in Path(args.questions).read_text(encoding="utf-8").splitlines() if l.strip()]
    side = "holdout" if args.holdout else "tune"
    chosen = pick_questions(select_split(questions, load_split(), side), args.n, args.ids)
    retrieval_file = getattr(args, "retrieval_file", None)
    saved, retriever = None, args.retriever
    if retrieval_file:
        saved, retriever = load_retrieval(Path(retrieval_file), side, [q["id"] for q in chosen])
    if index is None:
        from search import Index
        index = Index.load(embed=saved is None and args.retriever in ("dense", "hybrid"))
    by_chunk_id = {c.chunk_id: c for c in index.chunks}
    client = (OpenRouterClient(getattr(args, "provider", None)) if args.client == "openrouter"
              else CLIENTS[args.client]())
    k = getattr(args, "k", None) or TOP_K
    if saved is not None:
        short = sorted(q for q, row in saved.items() if q in {c["id"] for c in chosen} and len(row["order"]) < k)
        if short:
            raise SystemExit(f"--k {k} but the retrieval file holds fewer candidates for {short[:5]}")
    system = f"{args.model}+{retriever}@{k}"
    config = {"model": args.model, "provider": client.provider, "retriever": retriever,
              "k": k, "temperature": args.temperature, "prompt_version": PROMPT_VERSION,
              "corpus_lock": file_hash(CORPUS_LOCK), "questions": file_hash(args.questions), "side": side}
    if getattr(args, "repeat", 1) != 1:     # repeat 1 keeps the run_ids logged before repeats existed
        config["repeat"] = args.repeat
    if saved is not None:
        config["retrieval_file"] = file_hash(retrieval_file)
    run_id = make_run_id(config)
    log = Path(args.out_dir) / f"{run_id}.jsonl"
    done = done_keys(log)

    for q in chosen:
        if (run_id, q["id"], system) in done:
            print(f"  {q['id']}: already logged, skipped")
            continue
        if saved is not None:
            row = saved[q["id"]]
            hits = [Hit(by_chunk_id[cid], float(s), r)
                    for r, (cid, s) in enumerate(zip(row["order"][:k], row["scores"][:k]), start=1)]
        else:
            hits = index.search(q["question"], k=k, method=args.retriever,
                                exclude_doc_ids=excluded_docs(q) or None)
        chunks = [{"doc_id": h.chunk.doc_id, "text": h.chunk.text} for h in hits]
        messages = build_messages(q["question"], chunks)
        text, tin, tout, ms, err = call_with_retries(client, messages, args.model, args.temperature)
        parsed = parse_model_output(text) if err is None else None
        cost = None
        if tin is not None and args.price_in is not None and args.price_out is not None:
            cost = round(tin / 1e6 * args.price_in + (tout or 0) / 1e6 * args.price_out, 6)
        append_record(log, CallRecord(
            run_id=run_id, question_id=q["id"], system=system, provider=client.provider,
            model_version=args.model, temperature=args.temperature,
            prompt_version=PROMPT_VERSION, prompt_hash=prompt_hash(messages), messages=messages,
            retrieved=[RetrievedChunk(doc_id=h.chunk.doc_id, chunk_id=h.chunk.chunk_id, rank=h.rank,
                                      score=float(h.score), retriever=retriever) for h in hits],
            raw_reply=text, parse_failure=bool(parsed and parsed.parse_failure) or err is not None,
            parse_error=parsed.error if parsed else None,
            parsed=parsed.answer.model_dump() if parsed and parsed.answer else None,
            api_error=err, latency_ms=ms, input_tokens=tin, output_tokens=tout, cost_usd=cost,
            corpus_lock_hash=config["corpus_lock"], questions_hash=config["questions"]))
        status = "API ERROR " + err if err else ("parse failure" if parsed.parse_failure else "ok")
        print(f"  {q['id']}: {status}")
    print(f"run {run_id} -> {log}")
    return log


# --- score ---------------------------------------------------------------------

def load_doc_texts(doc_ids, raw_dir: Path = RAW_DIR) -> dict[str, str]:
    """Normalised full text of each document that exists locally (C1 needs the
    whole filing, not just the retrieved chunks)."""
    out = {}
    for d in doc_ids:
        p = raw_dir / f"{d}.htm"
        if p.exists():
            out[d] = normalize(html_to_text(p.read_bytes()))
    return out


def score_record(rec: CallRecord, q: dict, doc_texts: dict[str, str]) -> dict:
    """Code-checkable dimensions only. Judge-based ones (citation support, rubric,
    false premise, K1a needs_judge) are left for the judge pass."""
    a = rec.parsed
    row = {"id": q["id"], "task_type": q["task_type"], "expected": q["expected_behavior"],
           "parse_failure": rec.parse_failure, "api_error": rec.api_error is not None}
    row["abstention"] = abstention_outcome(q["expected_behavior"], None if a is None else a["insufficient_evidence"])
    g = q.get("gold") or {}
    if a is not None and row["abstention"] == "answer_attempt":
        if g.get("value") is not None:
            tol = g.get("tolerance") or {}
            row["answer"] = score_numeric(a.get("value"), a.get("unit"), g["value"], g["unit"],
                                          tol.get("rel", 0.0) or 0.0, tol.get("abs", 0.0) or 0.0)["label"]
        elif g.get("accepted_answers"):
            row["answer"] = score_categorical(a.get("answer"), g["accepted_answers"],
                                              g.get("rejected_answers", []))["label"]
        else:
            row["answer"] = "needs_judge"
    if a is not None:
        c = score_citations(a["citations"], a["insufficient_evidence"], doc_texts,
                            retrieved_doc_ids=[r.doc_id for r in rec.retrieved])
        row["citations_fully_valid"] = c["fully_valid"]
        row["uncited"] = c["uncited"]
    return row


def score(log: Path, questions_path: Path = QUESTIONS_PATH) -> list[dict]:
    recs = read_records(log)
    qs = {json.loads(l)["id"]: json.loads(l) for l in questions_path.read_text(encoding="utf-8").splitlines() if l.strip()}
    doc_texts = load_doc_texts({c.doc_id for r in recs for c in r.retrieved}
                               | {c["doc_id"] for r in recs if r.parsed for c in r.parsed["citations"]})
    calls = recs                     # every call, for cost
    recs = final_records(recs)       # one per question and system (a resumed run logs retries)
    rows = [score_record(r, qs[r.question_id], doc_texts) for r in recs]
    out = log.with_name(log.stem + "_scores.jsonl")
    out.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    cost = sum(r.cost_usd or 0 for r in calls)
    print(f"{len(rows)} calls | parse failures {sum(r['parse_failure'] for r in rows)} | cost ${cost:.4f}")
    for key in ("abstention", "answer", "citations_fully_valid"):
        print(f"  {key}: {dict(Counter(r.get(key) for r in rows if key in r))}")
    scored = [r["answer"] for r in rows if r.get("answer") not in (None, "needs_judge")]
    if scored:
        strict, lenient = scored.count("correct"), scored.count("correct") + scored.count("rounded")
        print(f"  accuracy of code-scored answers: strict {strict}/{len(scored)}, lenient {lenient}/{len(scored)} (N4a)")
    print(f"wrote {out}")
    return rows


def _temperature(s: str) -> float | None:
    """'none' -> None: the request carries no temperature, and the log records None (X3)."""
    return None if s.strip().lower() == "none" else float(s)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--client", choices=CLIENTS, required=True)
    r.add_argument("--model", required=True, help="exact, pinned model string")
    r.add_argument("--provider", help="OpenRouter only: the one host to pin, e.g. deepinfra (X3)")
    r.add_argument("--retriever", default="dense", choices=["bm25", "dense", "hybrid"])
    r.add_argument("--k", type=int, default=TOP_K, help="chunks given to the model (spec T3: 5; T8 tests 20)")
    r.add_argument("--retrieval-file", help="saved reranked retrieval (spec T5), e.g. data/retrieval/cohere_tune.jsonl")
    r.add_argument("--temperature", type=_temperature, default=0.0,
                   help="a number, or 'none' to send no temperature (some reasoning models reject it)")
    r.add_argument("--n", type=int, default=5)
    r.add_argument("--ids", nargs="+")
    r.add_argument("--holdout", action="store_true")
    r.add_argument("--repeat", type=int, default=1,
                   help="repeat number for main runs (2, 3, ...): a new run_id, so the call is not skipped as already logged")
    r.add_argument("--price-in", type=float, help="USD per 1M input tokens")
    r.add_argument("--price-out", type=float, help="USD per 1M output tokens")
    r.add_argument("--questions", default=str(QUESTIONS_PATH))
    r.add_argument("--out-dir", default=str(RUNS_DIR))
    s = sub.add_parser("score")
    s.add_argument("log", type=Path)
    a = ap.parse_args()
    if a.cmd == "run":
        score(run(a))
    else:
        score(a.log)


if __name__ == "__main__":
    main()
