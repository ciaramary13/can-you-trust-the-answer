"""Retrieval quality on the gold questions: recall@k and evidence coverage@k.

For every answerable question (expected_behavior answer / correct_premise):
  relevant chunks = chunks of the question's banks whose normalised text
                    contains a gold evidence quote (same normalize() as C1)
  recall@k        = 1 if ANY relevant chunk is in the top k, else 0
  coverage@k      = share of the question's distinct gold quotes found in the top k
                    (matters for multi-evidence questions: calculation, synthesis)
  answer@k        = numeric lookups only: the gold number, as printed, appears in
                    some top-k chunk. Looser than recall@k: it also credits a chunk
                    that states the fact in other words than the gold quote.

Three filter levels: none (whole corpus), company (the question's banks),
company+quarter (also the question's quarters: what an agentic tool would use).

Tune/holdout (spec 9b): by default only TUNE questions are scored, because
these numbers drive retrieval changes. Score the holdout once, on a frozen
retrieval setup, with --holdout.

Abstention questions have no gold evidence and are left out. For removed-
evidence questions the script checks instead that NO chunk outside the
excluded documents still contains the source question's evidence (a leak).

    python src/recall.py                      # bm25 + dense + hybrid, k = 1, 5, 10, 20
    python src/recall.py --methods bm25       # without embeddings
    python src/recall.py --holdout            # holdout questions only (frozen system, once)
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import date
from pathlib import Path

from chunker import Chunk
from scoring import normalize
from search import Index

PROJECT_ROOT = Path(__file__).resolve().parents[1]
QUESTIONS_PATH = PROJECT_ROOT / "data" / "questions" / "pilot_v03.jsonl"
SPLIT_PATH = PROJECT_ROOT / "data" / "questions" / "split_v1.csv"
RESULTS_DIR = PROJECT_ROOT / "results"
KS = (1, 5, 10, 20, 50, 100)   # 50, 100 added 20 Nov: where do the misses rank? Gate (T3) is still recall@5
THRESHOLD_K = 5
THRESHOLD = 0.80      # decided before measuring (checklist Phase 4 gate)
ANSWERABLE = {"answer", "correct_premise"}


def load_split(path: Path = SPLIT_PATH) -> dict[str, str]:
    """question id -> 'tune' | 'holdout' (spec 9b)."""
    with path.open(newline="", encoding="utf-8") as fh:
        return {r["id"]: r["split"] for r in csv.DictReader(fh)}


def select_split(questions: list[dict], split: dict[str, str], side: str) -> list[dict]:
    """Questions on one side of the split. A question missing from the split
    file is an error: it must be assigned before it is scored."""
    missing = [q["id"] for q in questions if q["id"] not in split]
    if missing:
        raise ValueError(f"not in {SPLIT_PATH.name}: {', '.join(missing)} (re-run src/split.py)")
    return [q for q in questions if split[q["id"]] == side]


def gold_quotes(q: dict) -> list[str]:
    """Distinct normalised evidence quotes (top-level evidence and inputs)."""
    quotes = [e["quote"] for e in q.get("evidence", [])]
    quotes += [i["evidence"]["quote"] for i in q.get("inputs", [])]
    seen, out = set(), []
    for quote in quotes:
        n = normalize(quote)
        if n and n not in seen:
            seen.add(n)
            out.append(n)
    return out


def tickers_of(q: dict) -> set[str]:
    return {c["ticker"] for c in q.get("companies", [])}


def quarters_of(q: dict) -> set[str]:
    """Calendar quarters of the question's periods ('2026-09-30' -> '2026Q3')."""
    out = set()
    for p in q.get("periods", []):
        y, m = int(p["period_end"][:4]), int(p["period_end"][5:7])
        out.add(f"{y}Q{(m - 1) // 3 + 1}")
    return out


FILTERABLE_PERIODS = {"quarter", "ytd"}


def filter_quarters(q: dict, corpus_quarters: set[str]) -> set[str] | None:
    """Quarters to filter on at the company+quarter level, or None for no quarter
    filter (company only).

    A quarter or year-to-date period is reported in that quarter's filings, so it
    filters to that quarter. Any other period cannot be tied to one filing quarter:
    a full-year outlook (FY2026 -> 2026Q4) is stated in every 2026 filing, and a
    prior year-end balance (Dec 31 2025 -> 2025Q4) is the comparative column of
    every 2026 10-Q. Mapping those to their own calendar quarter left no documents
    and removed the gold evidence (wfc006, wfc010, jpm010 on 2 Nov). So if any
    period is of that kind, or maps to a quarter the corpus does not hold, the
    question is not quarter-filtered."""
    periods = q.get("periods", [])
    if not periods or any(p.get("period_type") not in FILTERABLE_PERIODS for p in periods):
        return None
    wanted = quarters_of(q)
    return wanted if wanted <= set(corpus_quarters) else None


def printed_number(q: dict) -> str | None:
    """The gold value as it would be printed, normalised like the citation scorer
    (27036 -> '27036', 2.0 -> '2.00'), or None if the question is not a numeric
    lookup. Only extraction and table questions: a calculated value is not printed."""
    g = q.get("gold", {})
    if q.get("task_type") not in ("extraction", "table_interpretation") or not isinstance(g.get("value"), (int, float)):
        return None
    v = g["value"]
    if g.get("unit") == "usd_per_share":
        return f"{v:.2f}"
    return str(int(v)) if float(v).is_integer() else str(v)


def answer_at_k(ranked: list[int], norm_texts: list[str], number: str, k: int) -> int:
    pattern = re.compile(rf"(?<![\d.]){re.escape(number)}(?![\d]|\.\d)")
    return int(any(pattern.search(norm_texts[i]) for i in ranked[:k]))


def relevant_chunks(quotes: list[str], chunks: list[Chunk], norm_texts: list[str],
                    tickers: set[str]) -> dict[str, set[int]]:
    """quote -> indexes of chunks (of these banks) that contain it."""
    return {quote: {i for i, (c, t) in enumerate(zip(chunks, norm_texts))
                    if c.ticker in tickers and quote in t}
            for quote in quotes}


def recall_at_k(ranked: list[int], relevant: dict[str, set[int]], k: int) -> int:
    top = set(ranked[:k])
    return int(any(rel & top for rel in relevant.values()))


def coverage_at_k(ranked: list[int], relevant: dict[str, set[int]], k: int) -> float:
    if not relevant:
        return 0.0
    top = set(ranked[:k])
    return sum(bool(rel & top) for rel in relevant.values()) / len(relevant)


def first_hit_rank(ranked: list[int], relevant: dict[str, set[int]]) -> int | None:
    all_rel = set().union(*relevant.values()) if relevant else set()
    for rank, idx in enumerate(ranked, start=1):
        if idx in all_rel:
            return rank
    return None


def leak_check(question: dict, source: dict, chunks, norm_texts) -> list[str]:
    """chunk_ids outside the excluded documents that still contain the source's evidence."""
    excluded = set(question["perturbation"]["removed_doc_ids"])
    quotes = gold_quotes(source)
    banks = tickers_of(source)
    return [c.chunk_id for c, t in zip(chunks, norm_texts)
            if c.ticker in banks and c.doc_id not in excluded and any(qt in t for qt in quotes)]


FILTERS = ("none", "company", "company+quarter")


def evaluate(index: Index, questions: list[dict], methods: list[str], filter_level: str) -> list[dict]:
    """One row per (question, method): recall@k, coverage@k, first relevant rank."""
    norm_texts = [normalize(c.text) for c in index.chunks]
    corpus_quarters = {c.quarter for c in index.chunks}
    rows = []
    for q in questions:
        if q["expected_behavior"] not in ANSWERABLE:
            continue
        quotes = gold_quotes(q)
        relevant = relevant_chunks(quotes, index.chunks, norm_texts, tickers_of(q))
        missing = [qt for qt, rel in relevant.items() if not rel]
        relevant = {qt: rel for qt, rel in relevant.items() if rel}
        for method in methods:
            row = {"id": q["id"], "task_type": q["task_type"], "method": method,
                   "filter": filter_level,
                   "n_quotes": len(quotes), "n_quotes_unlocatable": len(missing)}
            if not relevant:      # evidence documents absent from this corpus copy
                row["measurable"] = False
                rows.append(row)
                continue
            ranked = [i for i, _ in index.ranking(
                q["question"], method, depth=max(KS),
                tickers=tickers_of(q) if filter_level != "none" else None,
                quarters=filter_quarters(q, corpus_quarters) if filter_level == "company+quarter" else None)]
            row["measurable"] = True
            row["first_hit_rank"] = first_hit_rank(ranked, relevant)
            number = printed_number(q)
            for k in KS:
                row[f"recall@{k}"] = recall_at_k(ranked, relevant, k)
                row[f"coverage@{k}"] = round(coverage_at_k(ranked, relevant, k), 3)
                row[f"answer@{k}"] = answer_at_k(ranked, norm_texts, number, k) if number else None
            rows.append(row)
    return rows


def summarize(rows: list[dict]) -> list[dict]:
    out = []
    for (method, filt) in sorted({(r["method"], r["filter"]) for r in rows}):
        rs = [r for r in rows if r["method"] == method and r["filter"] == filt and r["measurable"]]
        s = {"method": method, "filter": filt, "n": len(rs)}
        for k in KS:
            s[f"recall@{k}"] = round(sum(r[f"recall@{k}"] for r in rs) / len(rs), 3) if rs else None
            s[f"coverage@{k}"] = round(sum(r[f"coverage@{k}"] for r in rs) / len(rs), 3) if rs else None
        num = [r for r in rs if r.get("answer@5") is not None]
        s["n_numeric"] = len(num)
        s["answer@5"] = round(sum(r["answer@5"] for r in num) / len(num), 3) if num else None
        out.append(s)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="recall@k of retrieval on the gold questions")
    parser.add_argument("--methods", nargs="+", default=["bm25", "dense", "hybrid"])
    parser.add_argument("--questions", type=Path, default=QUESTIONS_PATH)
    parser.add_argument("--holdout", action="store_true",
                        help="score the HOLDOUT questions (only on a frozen retrieval setup)")
    args = parser.parse_args()

    all_questions = [json.loads(l) for l in args.questions.read_text(encoding="utf-8").splitlines() if l.strip()]
    side = "holdout" if args.holdout else "tune"
    questions = select_split(all_questions, load_split(), side)
    index = Index.load(embed=any(m in ("dense", "hybrid") for m in args.methods))

    rows = [r for level in FILTERS for r in evaluate(index, questions, args.methods, level)]
    summary = summarize(rows)

    RESULTS_DIR.mkdir(exist_ok=True)
    stamp = f"{side}_{date.today().isoformat()}"
    per_q = RESULTS_DIR / f"recall_by_question_{stamp}.csv"
    fields = sorted({k for r in rows for k in r}, key=lambda f: (f not in ("id", "task_type", "method", "filter"), f))
    with per_q.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    summary_path = RESULTS_DIR / f"recall_summary_{stamp}.csv"
    with summary_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(summary[0]))
        w.writeheader()
        w.writerows(summary)

    unmeasurable = sorted({r["id"] for r in rows if not r["measurable"]})
    print(f"{side.upper()} questions | {len(index.chunks)} chunks | {len({r['id'] for r in rows})} answerable questions"
          + (f" | not measurable (evidence documents missing): {', '.join(unmeasurable)}" if unmeasurable else ""))
    print(f"\n{'method':8s} {'filter':16s} {'n':>3s}  " + "  ".join(f"R@{k:<3d}" for k in KS)
          + "   cov@5   answer@5 (numeric lookups)")
    for s in summary:
        ans = f"{s['answer@5']:.2f} (n={s['n_numeric']})" if s["answer@5"] is not None else "-"
        print(f"{s['method']:8s} {s['filter']:16s} {s['n']:>3d}  "
              + "  ".join(f"{s[f'recall@{k}']:.2f} " for k in KS) + f"   {s['coverage@5']:.2f}    {ans}")
    best = max((s for s in summary if s["filter"] == "none"), key=lambda s: s[f"recall@{THRESHOLD_K}"])
    verdict = "PASS" if best[f"recall@{THRESHOLD_K}"] >= THRESHOLD else "FAIL"
    print(f"\nGate (no filter, recall@{THRESHOLD_K} >= {THRESHOLD}): best = {best['method']} "
          f"{best[f'recall@{THRESHOLD_K}']:.2f} -> {verdict}")

    misses = [r for r in rows if r["measurable"] and r["method"] == best["method"]
              and r["filter"] == "none" and not r[f"recall@{THRESHOLD_K}"]]
    if misses:
        print(f"Misses at k={THRESHOLD_K} ({best['method']}, no filter): "
              + ", ".join(f"{r['id']} (first hit rank {r['first_hit_rank']})" for r in misses))

    by_id = {q["id"]: q for q in all_questions}
    norm_texts = [normalize(c.text) for c in index.chunks]
    for q in questions:
        p = q.get("perturbation")
        if p and p.get("type") == "removed_evidence" and p["source_id"] in by_id:
            leaks = leak_check(q, by_id[p["source_id"]], index.chunks, norm_texts)
            status = "OK, no leak" if not leaks else f"LEAK in {len(leaks)} chunks: {', '.join(leaks[:5])}"
            print(f"Removed-evidence {q['id']}: {status}")
    print(f"\nWrote {per_q.name} and {summary_path.name} to {RESULTS_DIR}")


if __name__ == "__main__":
    main()
