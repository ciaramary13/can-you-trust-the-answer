"""EXPLORATORY until adopted: setup C2a (spec T6-T7; numbered T5-T6 when registered) = current chunks (C0) + a
cross-encoder reranker over the dense top 100. Tune questions only; the holdout
is never touched. search.py is not changed: this wraps an Index.

For each question: dense retrieval gives the top N candidates (N = 100 primary;
50 and 200 secondary); BAAI/bge-reranker-base scores each (question, chunk)
pair, with the chunk as search.index_text(chunk) (bank / document / quarter
header + section + text), truncated to 512 tokens; candidates are re-sorted by
that score, ties broken by dense rank.

    python src/rerank_bge_base.py                    # primary + secondary, both filters
    python src/rerank_bge_base.py --filters none     # no-filter only

Writes results/rerank_by_question_<date>.csv and rerank_summary_<date>.csv, and
prints the paired comparison with C0 (dense) on the same questions.
"""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date
from math import comb
from pathlib import Path

import recall
import search
from chunker import read_chunks

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = PROJECT_ROOT / "results"

MODEL = "BAAI/bge-reranker-base"
MAX_LENGTH = 512
PRIMARY_DEPTH = 100
DEPTHS = (50, 100, 200)            # 100 primary; 50 and 200 secondary
FILTERS = ("none", "company+quarter")

# The 71 answerable tune questions with locatable evidence, fixed 20 Nov 2026
# before any reranker result (questions as of commit 04579c5). Pinned so that
# questions added later do not change the registered set.
TUNE_IDS = {
    "bac004", "bac006", "bac010", "bac011", "citi001", "citi002", "citi003", "citi005", "citi006",
    "citi007", "gs001", "gs004", "gs005", "gs007", "hban001", "hban002", "hban004", "hban005",
    "hban006", "hban007", "jpm001", "jpm002", "jpm004", "jpm005", "jpm007", "jpm009", "jpm010",
    "jpm017", "jpm018", "key001", "key003", "key004", "key005", "key006", "key007", "key008",
    "key009", "ms001", "ms003", "ms005", "ms006", "ms008", "mtb001", "mtb003", "mtb004", "mtb005",
    "mtb007", "pnc001", "pnc003", "pnc005", "pnc009", "pnc010", "pnc011", "rf001", "rf002",
    "rf003", "rf005", "rf006", "schw002", "schw003", "schw004", "schw005", "wfc001", "wfc002",
    "wfc006", "wfc007", "wfc008", "wfc009", "wfc010", "wfc011", "wfc012",
}
# The 29 questions of docs/exploratory_chunk_context.md, reported for continuity.
PREREG_29 = {
    "bac004", "bac006", "jpm001", "jpm002", "jpm004", "jpm005", "jpm007", "jpm009", "jpm010",
    "jpm017", "jpm018", "key001", "key003", "key004", "mtb001", "mtb003", "pnc001", "pnc003",
    "pnc005", "rf001", "rf002", "rf003", "wfc001", "wfc002", "wfc006", "wfc007", "wfc008",
    "wfc009", "wfc010",
}


class RerankIndex:
    """Looks like a search.Index to recall.evaluate. Methods: 'dense' (C0) and
    'rerank@N' (C2a with N dense candidates). Cross-encoder scores are cached per
    (query, chunk), so depths and filters share the work."""

    def __init__(self, index: search.Index):
        from sentence_transformers import CrossEncoder
        self.index = index
        self.chunks = index.chunks
        self.model = CrossEncoder(MODEL, max_length=MAX_LENGTH)
        self._texts: dict[int, str] = {}
        self._scores: dict[tuple[str, int], float] = {}

    def _score(self, query: str, ids: list[int]) -> list[float]:
        todo = [i for i in ids if (query, i) not in self._scores]
        if todo:
            for i in todo:
                if i not in self._texts:
                    self._texts[i] = search.index_text(self.chunks[i])
            scores = self.model.predict([(query, self._texts[i]) for i in todo], batch_size=32)
            self._scores.update({(query, i): float(s) for i, s in zip(todo, scores)})
        return [self._scores[(query, i)] for i in ids]

    def ranking(self, query, method="dense", depth=search.CANDIDATES, tickers=None,
                exclude_doc_ids=None, quarters=None):
        if method == "dense":
            return self.index.ranking(query, "dense", depth, tickers, exclude_doc_ids, quarters)
        if not method.startswith("rerank@"):
            raise ValueError(method)
        n = int(method.split("@")[1])
        cands = [i for i, _ in self.index.ranking(query, "dense", n, tickers, exclude_doc_ids, quarters)]
        scores = self._score(query, cands)
        order = sorted(range(len(cands)), key=lambda r: (-scores[r], r))   # ties: dense rank
        return [(cands[r], scores[r]) for r in order][:depth]


def mcnemar_exact(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)


def model_revision() -> str:
    """Commit hash of the downloaded model snapshot, for the results file (X3)."""
    try:
        from huggingface_hub import snapshot_download
        return Path(snapshot_download(MODEL, local_files_only=True)).name
    except Exception:
        return "unknown"


def compare(rows, method, filt, ids, base="dense", k=5):
    by = {(r["method"], r["id"]): r[f"recall@{k}"] for r in rows if r["filter"] == filt and r["measurable"]}
    ids = sorted(i for i in ids if (base, i) in by)
    gains = [i for i in ids if by[(method, i)] and not by[(base, i)]]
    losses = [i for i in ids if not by[(method, i)] and by[(base, i)]]
    return {"n": len(ids), "base": sum(by[(base, i)] for i in ids), "new": sum(by[(method, i)] for i in ids),
            "gains": gains, "losses": losses, "p": mcnemar_exact(len(gains), len(losses))}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--filters", nargs="+", default=list(FILTERS), choices=FILTERS)
    ap.add_argument("--depths", nargs="+", type=int, default=list(DEPTHS))
    args = ap.parse_args()

    questions = [json.loads(l) for l in recall.QUESTIONS_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    questions = [q for q in recall.select_split(questions, recall.load_split(), "tune") if q["id"] in TUNE_IDS]
    assert len(questions) == len(TUNE_IDS), "registered question missing"

    idx = RerankIndex(search.Index(read_chunks(), embed=True))
    methods = ["dense"] + [f"rerank@{n}" for n in sorted(args.depths, key=lambda n: n != PRIMARY_DEPTH)]
    rows = []
    for f in args.filters:
        rows += recall.evaluate(idx, questions, methods, f)
        print(f"filter={f} done")

    stamp = date.today().isoformat()
    RESULTS_DIR.mkdir(exist_ok=True)
    rev = model_revision()
    fields = ["id", "task_type", "method", "filter", "measurable", "first_hit_rank"] + \
             [f"{m}@{k}" for k in recall.KS for m in ("recall", "coverage")] + ["answer@5"]
    with (RESULTS_DIR / f"rerank_by_question_{stamp}.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    summary = recall.summarize(rows)
    for s in summary:
        s["model"], s["model_revision"] = MODEL, rev
    with (RESULTS_DIR / f"rerank_summary_{stamp}.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(summary[0]))
        w.writeheader()
        w.writerows(summary)

    print(f"\n{MODEL} @ {rev}\n{'method':12s} {'filter':16s} n   R@1   R@5   R@10  R@20")
    for s in summary:
        print(f"{s['method']:12s} {s['filter']:16s} {s['n']:<3d} "
              + " ".join(f"{s[f'recall@{k}']:.2f} " for k in recall.KS))
    for label, ids in (("71 registered (primary)", TUNE_IDS), ("29 from chunk-context note", PREREG_29)):
        for f in args.filters:
            for m in methods[1:]:
                c = compare(rows, m, f, ids)
                print(f"\n{label}, {f}, {m} vs dense: recall@5 {c['base']}/{c['n']} -> {c['new']}/{c['n']} | "
                      f"gains {len(c['gains'])}: {', '.join(c['gains']) or '-'} | losses {len(c['losses'])}: "
                      f"{', '.join(c['losses']) or '-'} | McNemar exact p = {c['p']:.4f}")


if __name__ == "__main__":
    main()
