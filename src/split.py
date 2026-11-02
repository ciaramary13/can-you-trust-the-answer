"""Tune/holdout split of the pilot questions (Stuart, 29 Oct: hold out ~20%).

    python src/split.py            # writes data/questions/split_v1.csv, prints a summary

The holdout must be fixed BEFORE anyone tunes prompts or retrieval on the rest,
and never changed after. So the split is deterministic: same question file,
same seed -> same split.

How it chooses (each rule a team decision that can be overturned):
  H1  Questions in one family stay together. A perturbed question (e.g. jpm014,
      jpm001 with its evidence removed) asks the same thing as its source, so
      tuning on one and testing on the other would leak the answer.
  H2  Holdout size is round(20% of questions).
  H3  The holdout must contain exactly one false-premise question and between
      one and two abstention questions, so every special case is tested and
      still tuned on.
  H4  Among the splits that pass H1-H3, prefer (in order): the most banks, the
      most task types, author shares closest to the full set's, then fewer
      perturbation families (so the holdout tests more distinct questions).
  H5  Candidates are sampled with a fixed seed; ties go to the lowest sorted
      id list, so the result never depends on run order.
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
QUESTIONS_PATH = PROJECT_ROOT / "data" / "questions" / "pilot_v03.jsonl"
SPLIT_PATH = PROJECT_ROOT / "data" / "questions" / "split_v1.csv"

HOLDOUT_FRACTION = 0.2
SEED = 20261029          # date of the meeting where the split was agreed
N_CANDIDATES = 200_000


def load_questions(path: Path = QUESTIONS_PATH) -> list[dict]:
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def family_of(q: dict) -> str:
    """H1: a perturbed question belongs to its source's family."""
    p = q.get("perturbation") or {}
    return p.get("source_id") or q["id"]


def families(questions: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for q in questions:
        out.setdefault(family_of(q), []).append(q)
    return out


def ticker(q: dict) -> str:
    return q["companies"][0]["ticker"]


def passes_rules(holdout: list[dict], size: int) -> bool:
    """H2 and H3."""
    if len(holdout) != size:
        return False
    beh = Counter(q["expected_behavior"] for q in holdout)
    return beh["correct_premise"] == 1 and 1 <= beh["abstain"] <= 2


def preference(holdout: list[dict], all_qs: list[dict]) -> tuple:
    """H4, as a sort key: smaller is better."""
    n, n_all = len(holdout), len(all_qs)
    authors_all = Counter(q["created_by"] for q in all_qs)
    authors = Counter(q["created_by"] for q in holdout)
    author_gap = sum(abs(authors[a] / n - c / n_all) for a, c in authors_all.items())
    n_families = len({family_of(q) for q in holdout})
    perturbed_pairs = n - n_families
    return (
        -len({ticker(q) for q in holdout}),
        -len({q["task_type"] for q in holdout}),
        round(author_gap, 6),
        perturbed_pairs,
        sorted(q["id"] for q in holdout),          # H5 tie-break
    )


def choose_holdout(questions: list[dict], seed: int = SEED,
                   n_candidates: int = N_CANDIDATES) -> list[dict]:
    size = round(HOLDOUT_FRACTION * len(questions))
    fams = families(questions)
    names = sorted(fams)
    rng = random.Random(seed)
    best, best_key = None, None
    for _ in range(n_candidates):
        rng.shuffle(names)
        picked: list[dict] = []
        for name in names:
            if len(picked) + len(fams[name]) <= size:
                picked.extend(fams[name])
            if len(picked) == size:
                break
        if not passes_rules(picked, size):
            continue
        key = preference(picked, questions)
        if best_key is None or key < best_key:
            best, best_key = list(picked), key
    if best is None:
        raise RuntimeError("No split satisfies H1-H3; check the question mix.")
    return sorted(best, key=lambda q: q["id"])


def holdout_hash(ids: list[str]) -> str:
    """Short fingerprint of the holdout, to quote in minutes and the weekly update
    so any later change to the holdout is visible."""
    return hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()[:12]


def write_split(questions: list[dict], holdout: list[dict], path: Path = SPLIT_PATH) -> None:
    hold_ids = {q["id"] for q in holdout}
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "split", "family", "ticker", "task_type", "expected_behavior", "created_by"])
        for q in sorted(questions, key=lambda q: q["id"]):
            w.writerow([q["id"], "holdout" if q["id"] in hold_ids else "tune", family_of(q),
                        ticker(q), q["task_type"], q["expected_behavior"], q["created_by"]])


def read_split(path: Path = SPLIT_PATH) -> dict[str, str]:
    with path.open(encoding="utf-8") as fh:
        return {r["id"]: r["split"] for r in csv.DictReader(fh)}


def summary(questions: list[dict], holdout: list[dict]) -> str:
    def counts(qs, key):
        return ", ".join(f"{k} {v}" for k, v in sorted(Counter(key(q) for q in qs).items()))
    tune = [q for q in questions if q not in holdout]
    lines = [f"holdout {len(holdout)} / tune {len(tune)}   fingerprint {holdout_hash([q['id'] for q in holdout])}",
             "holdout ids: " + ", ".join(q["id"] for q in holdout)]
    for name, key in [("bank", ticker), ("task type", lambda q: q["task_type"]),
                      ("behaviour", lambda q: q["expected_behavior"]),
                      ("author", lambda q: q["created_by"])]:
        lines.append(f"  {name:10s} holdout: {counts(holdout, key)}")
        lines.append(f"  {'':10s} tune:    {counts(tune, key)}")
    return "\n".join(lines)


if __name__ == "__main__":
    qs = load_questions()
    hold = choose_holdout(qs)
    write_split(qs, hold)
    print(summary(qs, hold))
    print(f"\nWrote {SPLIT_PATH.relative_to(PROJECT_ROOT)}")
