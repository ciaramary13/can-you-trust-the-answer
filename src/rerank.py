"""Reranking over one fixed set of dense candidates (spec T5).

    python src/rerank.py candidates                  # once: dense top 50 per answerable tune question
    python src/rerank.py cohere --model cohere/rerank-5-pro-20261028 --provider cohere
    python src/rerank.py bge --revision <commit hash>   # local cross-encoder (bge-reranker-v2-m3)
    python src/rerank.py evaluate                    # dense vs every reranker, same questions

Every reranker reads the same candidate file and only re-orders it, so any
difference between rerankers comes from the reranker, not from retrieval.

Files (runs/ is gitignored; results/ is committed):
    runs/rerank_candidates_tune.jsonl    one line per question: query, candidate chunk ids
                                         and texts in dense order, relevant chunk ids (T1)
    runs/rerank_<name>.jsonl             one line per question: the reranker's order
    results/rerank_by_question_tune_<date>.csv, results/rerank_summary_tune_<date>.csv

Design choices:
  R1  The candidate file is written once and never overwritten; a reranked file
      must be a full re-ordering of exactly those candidates, for exactly those
      questions, or evaluation refuses it.
  R2  Reranker calls are logged per question and resumable: a re-run skips
      questions already done (a crashed run does not pay twice).
  R3  Recall here is the same as src/recall.py (T1/T2): a question counts if any
      chunk containing one of its gold quotes is in the top k.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUNS_DIR = PROJECT_ROOT / "runs"
RESULTS_DIR = PROJECT_ROOT / "results"
CANDIDATES_PATH = RUNS_DIR / "rerank_candidates_tune.jsonl"
DEPTH = 50
KS = (1, 5, 10, 20)
GATE_K = 5
OPENROUTER_RERANK_URL = "https://openrouter.ai/api/v1/rerank"
BGE_MODEL = "BAAI/bge-reranker-v2-m3"
BGE_MAX_LENGTH = 1024


# --- metrics ----------------------------------------------------------------------

def first_hit(order: Sequence[str], relevant: Iterable[str]) -> int | None:
    rel = set(relevant)
    return next((r for r, cid in enumerate(order, start=1) if cid in rel), None)


def recall_at(order: Sequence[str], relevant: Iterable[str], k: int) -> int:
    rel = set(relevant)
    return int(any(cid in rel for cid in order[:k]))


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value: b and c are the discordant counts
    (questions only the first system gets, only the second gets)."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


# --- candidate file (R1) ------------------------------------------------------------

def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def write_candidates(rows: list[dict], path: Path = CANDIDATES_PATH) -> Path:
    if path.exists():
        raise FileExistsError(f"{path} exists; every reranker must read the same candidates (R1)")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return path


def build_candidates(depth: int = DEPTH) -> list[dict]:
    """Dense top-`depth`, no filter, for every answerable tune question (T5)."""
    from recall import (ANSWERABLE, QUESTIONS_PATH, gold_quotes, load_split, relevant_chunks,
                        select_split, tickers_of)
    from runlog import file_hash
    from scoring import normalize
    from search import Index, index_text
    questions = [json.loads(l) for l in QUESTIONS_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    tune = [q for q in select_split(questions, load_split(), "tune") if q["expected_behavior"] in ANSWERABLE]
    index = Index.load()
    norm = [normalize(c.text) for c in index.chunks]
    stamp = {"questions_hash": file_hash(QUESTIONS_PATH),
             "corpus_lock_hash": file_hash(PROJECT_ROOT / "data" / "corpus_lock.csv"),
             "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "retriever": "dense", "filter": "none", "depth": depth}
    rows = []
    for q in sorted(tune, key=lambda q: q["id"]):
        rel = relevant_chunks(gold_quotes(q), index.chunks, norm, tickers_of(q))
        relevant = sorted({index.chunks[i].chunk_id for s in rel.values() for i in s})
        ranked = [i for i, _ in index.ranking(q["question"], "dense", depth=depth)]
        rows.append({"question_id": q["id"], "query": q["question"], "relevant": relevant,
                     "candidates": [{"chunk_id": index.chunks[i].chunk_id, "text": index_text(index.chunks[i])}
                                    for i in ranked], **stamp})
    return rows


def candidates_hash(path: Path = CANDIDATES_PATH) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


# --- rerankers (R2) ---------------------------------------------------------------

Scorer = Callable[[str, list[str]], tuple[list[float], dict]]   # (query, docs) -> (score per doc, call info)


def rerank_file(scorer: Scorer, name: str, candidates_path: Path = CANDIDATES_PATH,
                out_dir: Path = RUNS_DIR, info: dict | None = None) -> Path:
    """Re-order every question's candidates with `scorer`; append one line per
    question to runs/rerank_<name>.jsonl, skipping questions already there."""
    cands = read_jsonl(candidates_path)
    out = out_dir / f"rerank_{name}.jsonl"
    done = {r["question_id"] for r in read_jsonl(out)} if out.exists() else set()
    chash = candidates_hash(candidates_path)
    for row in cands:
        if row["question_id"] in done:
            continue
        docs = [c["text"] for c in row["candidates"]]
        t0 = time.monotonic()
        scores, call = scorer(row["query"], docs)
        if len(scores) != len(docs):
            raise ValueError(f"{name}: {len(scores)} scores for {len(docs)} candidates ({row['question_id']})")
        ranked = sorted(range(len(docs)), key=lambda i: -scores[i])      # stable: ties keep dense order
        line = {"question_id": row["question_id"], "reranker": name, "candidates_hash": chash,
                "order": [row["candidates"][i]["chunk_id"] for i in ranked],
                "scores": [scores[i] for i in ranked], "latency_ms": int((time.monotonic() - t0) * 1000),
                **(info or {}), **call}
        with out.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(line, ensure_ascii=False) + "\n")
        print(f"  {row['question_id']}: reranked")
    return out


def openrouter_scorer(model: str, host: str, api_key: str, post=None, tries: int = 3) -> Scorer:
    """Cohere (or any rerank model) through OpenRouter's /rerank, one pinned host."""
    if post is None:
        import requests
        post = requests.post

    def score(query: str, docs: list[str]):
        body = {"model": model, "query": query, "documents": docs, "top_n": len(docs),
                "provider": {"order": [host], "allow_fallbacks": False}}
        for attempt in range(tries):
            try:
                r = post(OPENROUTER_RERANK_URL, json=body, timeout=120,
                         headers={"Authorization": f"Bearer {api_key}"})
                r.raise_for_status()
                d = r.json()
                break
            except Exception:
                if attempt == tries - 1:
                    raise
                time.sleep(2 ** attempt * 2)
        if d.get("error"):
            raise RuntimeError(f"OpenRouter error: {d['error']}")
        results = d["results"]
        idx = [x["index"] for x in results]
        if sorted(idx) != list(range(len(docs))):
            raise ValueError(f"reranker returned indexes {sorted(idx)[:5]}..., not each of the {len(docs)} candidates once")
        scores = [0.0] * len(docs)
        for x in results:
            scores[x["index"]] = float(x["relevance_score"])
        return scores, {"served_model": d.get("model"), "served_provider": d.get("provider"),
                        "usage": d.get("usage")}
    return score


def bge_scorer(revision: str, max_length: int = BGE_MAX_LENGTH, batch_size: int = 8) -> Scorer:
    """bge-reranker-v2-m3 as a local cross-encoder (needs sentence-transformers and the model)."""
    from sentence_transformers import CrossEncoder
    model = CrossEncoder(BGE_MODEL, max_length=max_length, revision=revision)

    def score(query: str, docs: list[str]):
        s = model.predict([(query, d) for d in docs], batch_size=batch_size)
        return [float(x) for x in s], {}
    return score


# --- evaluation (R1, R3) ----------------------------------------------------------

def load_reranked(path: Path, cands: dict[str, dict]) -> dict[str, list[str]]:
    rows = {r["question_id"]: r["order"] for r in read_jsonl(path)}
    if set(rows) != set(cands):
        missing, extra = sorted(set(cands) - set(rows)), sorted(set(rows) - set(cands))
        raise ValueError(f"{path.name}: questions differ from the candidate file (missing {missing[:5]}, extra {extra[:5]})")
    for qid, order in rows.items():
        if sorted(order) != sorted(c["chunk_id"] for c in cands[qid]["candidates"]):
            raise ValueError(f"{path.name}: {qid} is not a re-ordering of its candidates (R1)")
    return rows


def evaluate(candidates_path: Path = CANDIDATES_PATH, reranked: Sequence[Path] = ()) -> tuple[list[dict], list[dict]]:
    cands = {r["question_id"]: r for r in read_jsonl(candidates_path)}
    systems = {"dense": {q: [c["chunk_id"] for c in r["candidates"]] for q, r in cands.items()}}
    for p in reranked:
        systems[p.stem.removeprefix("rerank_")] = load_reranked(p, cands)
    measurable = sorted(q for q, r in cands.items() if r["relevant"])
    per_q = []
    for qid in measurable:
        rel = cands[qid]["relevant"]
        for name, orders in systems.items():
            row = {"id": qid, "system": name, "first_hit_rank": first_hit(orders[qid], rel)}
            row.update({f"recall@{k}": recall_at(orders[qid], rel, k) for k in KS})
            per_q.append(row)
    hit = {(r["system"], r["id"]): r[f"recall@{GATE_K}"] for r in per_q}
    summary = []
    for name in systems:
        rows = [r for r in per_q if r["system"] == name]
        s = {"system": name, "n": len(rows), "not_measurable": len(cands) - len(measurable)}
        s.update({f"recall@{k}": round(sum(r[f"recall@{k}"] for r in rows) / len(rows), 3) if rows else None
                  for k in KS})
        gains = sum(hit[(name, q)] and not hit[("dense", q)] for q in measurable)
        losses = sum(hit[("dense", q)] and not hit[(name, q)] for q in measurable)
        s.update({f"gained_vs_dense@{GATE_K}": gains, f"lost_vs_dense@{GATE_K}": losses,
                  "mcnemar_p_vs_dense": float(f"{mcnemar_exact(gains, losses):.3g}") if name != "dense" else None})
        summary.append(s)
    return per_q, summary


def head_to_head(per_q: list[dict], k: int = GATE_K) -> list[dict]:
    """Every pair of rerankers (not dense) on the same questions at k: questions
    only one of them gets, and the exact McNemar p (T5 tie rule)."""
    hit = {(r["system"], r["id"]): r[f"recall@{k}"] for r in per_q}
    names = sorted({r["system"] for r in per_q} - {"dense"})
    qids = sorted({r["id"] for r in per_q})
    out = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            only_a = sum(hit[(a, q)] and not hit[(b, q)] for q in qids)
            only_b = sum(hit[(b, q)] and not hit[(a, q)] for q in qids)
            out.append({"first": a, "second": b, f"only_first@{k}": only_a, f"only_second@{k}": only_b,
                        "mcnemar_p": float(f"{mcnemar_exact(only_a, only_b):.3g}")})
    return out


def write_results(per_q: list[dict], summary: list[dict], out_dir: Path = RESULTS_DIR,
                  stamp: str | None = None) -> tuple[Path, Path]:
    stamp = stamp or date.today().isoformat()
    out_dir.mkdir(exist_ok=True)
    paths = (out_dir / f"rerank_by_question_tune_{stamp}.csv", out_dir / f"rerank_summary_tune_{stamp}.csv")
    for path, rows in zip(paths, (per_q, summary)):
        with path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    return paths


def format_summary(summary: list[dict]) -> str:
    head = f"{'system':40s} {'n':>3s}  " + "  ".join(f"R@{k:<3d}" for k in KS) + "   gained / lost vs dense @5   McNemar p"
    lines = [head]
    for s in summary:
        lines.append(f"{s['system']:40s} {s['n']:3d}  " + "  ".join(f"{s[f'recall@{k}']:.2f} " for k in KS)
                     + (f"   {s['gained_vs_dense@5']:>3d} / {s['lost_vs_dense@5']:<3d}              {s['mcnemar_p_vs_dense']:.2g}"
                        if s["system"] != "dense" else ""))
    lines.append(f"Gate (T3, recall@5 >= 0.80): " + ", ".join(
        f"{s['system']} {'PASS' if s['recall@5'] >= 0.8 else 'FAIL'}" for s in summary))
    return "\n".join(lines)


# --- CLI ----------------------------------------------------------------------

def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Reranking over fixed dense candidates (spec T5)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("candidates")
    c = sub.add_parser("cohere")
    c.add_argument("--model", required=True, help="dated OpenRouter rerank model, e.g. cohere/rerank-5-pro-20261028")
    c.add_argument("--provider", required=True, help="the one host to pin, e.g. cohere")
    b = sub.add_parser("bge")
    b.add_argument("--revision", required=True, help="Hugging Face commit hash of BAAI/bge-reranker-v2-m3")
    sub.add_parser("evaluate")
    args = ap.parse_args(argv)

    if args.cmd == "candidates":
        rows = build_candidates()
        path = write_candidates(rows)
        print(f"{len(rows)} questions, {sum(1 for r in rows if r['relevant'])} measurable -> {path} "
              f"(candidates hash {candidates_hash(path)})")
    elif args.cmd == "cohere":
        from run import _env
        name = args.model.replace("/", "_")
        out = rerank_file(openrouter_scorer(args.model, args.provider, _env("OPENROUTER_API_KEY")), name,
                          info={"requested_model": args.model, "pinned_provider": args.provider})
        print(f"-> {out}")
    elif args.cmd == "bge":
        name = f"bge-reranker-v2-m3@{args.revision[:8]}"
        out = rerank_file(bge_scorer(args.revision), name,
                          info={"requested_model": BGE_MODEL, "revision": args.revision, "max_length": BGE_MAX_LENGTH})
        print(f"-> {out}")
    else:
        reranked = sorted(p for p in RUNS_DIR.glob("rerank_*.jsonl") if p != CANDIDATES_PATH)
        per_q, summary = evaluate(CANDIDATES_PATH, reranked)
        print(format_summary(summary))
        for h in head_to_head(per_q):
            print(f"head to head @5: {h['first']} only {h['only_first@5']}, {h['second']} only {h['only_second@5']}, "
                  f"McNemar p {h['mcnemar_p']:.2g} ({'no significant difference: T5 tie rule applies' if h['mcnemar_p'] >= 0.05 else 'significant'})")
        print("wrote", *write_results(per_q, summary))


if __name__ == "__main__":
    main()
