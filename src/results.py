"""Results tables for the main runs (spec section 10: X1-X5).

    python src/results.py --logs runs/<a>.jsonl runs/<b>.jsonl ... --judge runs/judge_<id>.jsonl \\
        --side tune --out results/main_tune

Writes <out>_per_question.csv (one row per model, repeat and question) and
<out>_summary.md (the tables), and prints the summary.

Design choices (each can be overturned by the team):
  R1  Logs are grouped into one "system" per (model_version, provider, k). Within a
      system, repeats are ordered by their first call's timestamp: repeat 1 is the
      earliest. Headline rates, Wilson intervals (X1), McNemar tests (X2) and the
      ranking (X5) use repeat 1 only, so every model is measured once on the same
      questions. Only repeat 1 is judged. Later repeats are reported as stability: the
      share of questions whose code-checked outcome (abstention outcome, code answer
      label, citation validity) matches repeat 1.
  R2  One record per question and system: the last successful call (runlog.final_records).
  R3  Correctness for X4: numeric and categorical golds use the code label (`correct`;
      `rounded` is not correct, N4a); a categorical answer sent to the judge (K1a) is
      correct if the judge says `accepted`. Questions with neither a numeric nor a
      categorical gold rely on rubric_pass alone.
  R4  correct_premise questions also need the judge's premise label `corrects` (F1).
      The X4 formula does not name F1; this reads F1 into "correct". Flagged for
      the team.
  R5  A judge unit with no label (blank after retries, or missing from the judge
      files) counts as not supported / not met / violated, and is counted in the
      summary so it is visible.
  R6  X4 strict counts `partial` support as not supported; X4 lenient counts it as
      supported (30 Nov decision).
  R7  Abstention questions are reported as counts (A2). false_abstain is over all
      answerable questions (A3). Parse failures stay in every denominator (A1b, O3).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from label import item_id, judge_units  # noqa: E402
from runlog import final_records, read_records  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent


# --- statistics ------------------------------------------------------------------

def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    """95% Wilson score interval for k successes out of n (X1)."""
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value from the discordant counts b and c (X2)."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


# --- per question ------------------------------------------------------------------

def rubric_pass(q: dict, labels: dict[str, str | None]) -> bool | None:
    """R2: every must_mention met and no must_not violated. None if the question has no
    must_mention / must_not items. Missing labels fail (R5)."""
    ok, any_item = True, False
    for i, item in enumerate(q.get("rubric") or [], start=1):
        lab = labels.get(f"rubric:r{i}")
        if item["type"] == "must_mention":
            any_item = True
            ok &= lab == "met"
        elif item["type"] == "must_not":
            any_item = True
            ok &= lab == "not_violated"
    return ok if any_item else None


def question_row(rec: dict, q: dict, score: dict, judge: dict[str, dict], doc_texts: dict) -> dict:
    """One model answer -> every dimension needed for the tables."""
    units = judge_units(rec, q, doc_texts, None)
    labels, missing = {}, 0
    for u in units:
        j = judge.get(item_id(rec, u["unit"]))
        lab = j["label"] if j else None
        missing += lab is None
        labels[u["unit"]] = lab
    support = [labels[u["unit"]] for u in units if u["item_type"] == "support"]
    gold = q.get("gold") or {}
    outcome = "parse_failure" if (rec.get("parse_failure") or rec.get("api_error")) else score["abstention"]
    row = {"question_id": q["id"], "task_type": q["task_type"], "expected": q["expected_behavior"],
           "outcome": outcome, "answer": score.get("answer"), "fully_valid": score.get("citations_fully_valid"),
           "n_support": len(support), "n_supported": sum(s == "supported" for s in support),
           "n_partial": sum(s == "partial" for s in support), "judge_missing": missing}
    attempt = outcome == "answer_attempt"
    if gold.get("value") is not None or gold.get("accepted_answers"):
        correct = score.get("answer") == "correct" or (score.get("answer") == "needs_judge"
                                                        and labels.get("choice") == "accepted")
    else:
        correct = True                                    # R3: rubric decides
    if q["expected_behavior"] == "correct_premise":
        row["premise"] = labels.get("premise")
        correct = correct and labels.get("premise") == "corrects"    # R4
    rp = rubric_pass(q, labels)
    row["rubric_pass"] = rp
    row["correct"] = bool(attempt and correct)
    base = attempt and correct and bool(score.get("citations_fully_valid")) and rp is not False
    strict = base and all(s == "supported" for s in support)
    lenient = base and all(s in ("supported", "partial") for s in support)
    row["trust_strict"] = bool(strict or outcome == "correct_abstain")
    row["trust_lenient"] = bool(lenient or outcome == "correct_abstain")
    return row


# --- loading -----------------------------------------------------------------------

def load_judge(paths: list[Path]) -> dict[str, dict]:
    out = {}
    for p in paths:
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                j = json.loads(line)
                if j.get("label") is not None or j["item_id"] not in out:
                    out[j["item_id"]] = j
    return out


def system_key(rec: dict) -> str:
    return f"{rec['model_version']} ({rec['provider'].split('/')[-1]}) @{len(rec['retrieved'])}"


def git_commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=PROJECT_ROOT,
                              capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return "unknown"


# --- tables ------------------------------------------------------------------------

def fmt(k: int, n: int) -> str:
    lo, hi = wilson(k, n)
    return f"{k}/{n} = {k / n:.0%} [{lo:.0%}, {hi:.0%}]" if n else "n/a"


def summarise(rows_by_sys: dict[str, list[list[dict]]], costs: dict[str, float],
              n_boot: int = 10000, seed: int = 0) -> str:
    lines = []
    head = ("| System | Trustworthy (X4 strict) | X4 lenient | Correct (of answerable) | "
            "Citations fully valid (of attempts) | False abstain (of answerable) | Abstention questions "
            "(correct / missed) | False premise corrected | Parse failures | Judge units missing | Cost |")
    lines += [head, "|" + "---|" * 11]
    for s, reps in rows_by_sys.items():
        r = reps[0]
        n = len(r)
        ans = [x for x in r if x["expected"] != "abstain"]
        att = [x for x in r if x["outcome"] == "answer_attempt"]
        ab = [x for x in r if x["expected"] == "abstain"]
        fp = [x for x in r if x["expected"] == "correct_premise"]
        lines.append("| " + " | ".join([
            s, fmt(sum(x["trust_strict"] for x in r), n), fmt(sum(x["trust_lenient"] for x in r), n),
            fmt(sum(x["correct"] for x in ans), len(ans)),
            fmt(sum(bool(x["fully_valid"]) for x in att), len(att)),
            fmt(sum(x["outcome"] == "false_abstain" for x in ans), len(ans)),
            f"{sum(x['outcome'] == 'correct_abstain' for x in ab)} / {sum(x['outcome'] == 'missed_abstain' for x in ab)} of {len(ab)}",
            f"{sum(x.get('premise') == 'corrects' for x in fp)} of {len(fp)}",
            str(sum(x["outcome"] == "parse_failure" for x in r)),
            str(sum(x["judge_missing"] for x in r)), f"${costs.get(s, 0):.2f}"]) + " |")

    # X5: rank by X4 strict, tiers by McNemar against the best, rank ranges by bootstrap.
    systems = list(rows_by_sys)
    by_q = {s: {x["question_id"]: x["trust_strict"] for x in rows_by_sys[s][0]} for s in systems}
    common = sorted(set.intersection(*(set(v) for v in by_q.values()))) if systems else []
    rate = {s: sum(by_q[s][q] for q in common) / len(common) if common else 0.0 for s in systems}
    best = max(systems, key=lambda s: rate[s]) if systems else None
    lines += ["", f"Ranking (X5) on {len(common)} questions answered by every system; McNemar against "
              f"the best ({best}); rank range = 95% of {n_boot} bootstrap resamples of questions.", "",
              "| Rank | System | X4 strict | vs best: b / c | McNemar p | Tier | Rank range |", "|---|---|---|---|---|---|---|"]
    rng = random.Random(seed)
    ranks = defaultdict(list)
    for _ in range(n_boot if len(systems) > 1 else 0):
        sample = [rng.choice(common) for _ in common]
        sc = {s: sum(by_q[s][q] for q in sample) for s in systems}
        for s in systems:
            ranks[s].append(1 + sum(sc[t] > sc[s] for t in systems))
    for i, s in enumerate(sorted(systems, key=lambda s: -rate[s]), start=1):
        b = sum(by_q[best][q] and not by_q[s][q] for q in common)
        c = sum(by_q[s][q] and not by_q[best][q] for q in common)
        p = mcnemar_exact(b, c) if s != best else 1.0
        tier = "top" if (s == best or p >= 0.05) else "below top"
        rr = sorted(ranks[s]) if ranks[s] else [i]
        lo, hi = rr[int(0.025 * (len(rr) - 1))], rr[int(0.975 * (len(rr) - 1))]
        lines.append(f"| {i} | {s} | {rate[s]:.0%} | {b} / {c} | {p:.3g} | {tier} | {lo}-{hi} |")

    # Stability across repeats (R1): code-checked outcome only, because only repeat 1 is judged.
    def code_outcome(x):
        return (x["outcome"], x["answer"], x["fully_valid"])
    rep_lines = []
    for s, reps in rows_by_sys.items():
        if len(reps) > 1:
            first = {x["question_id"]: code_outcome(x) for x in reps[0]}
            for k, r in enumerate(reps[1:], start=2):
                same = sum(first.get(x["question_id"]) == code_outcome(x) for x in r)
                rep_lines.append(f"| {s} | {k} | {same}/{len(r)} |")
    if rep_lines:
        lines += ["", "Repeats (stability on the code checks: outcome, code answer label and citation validity; "
                  "not used for the headline or the ranking):", "",
                  "| System | Repeat | Same code-checked outcome as repeat 1 |", "|---|---|---|", *rep_lines]
    return "\n".join(lines)


def main(argv=None) -> None:
    from recall import QUESTIONS_PATH, load_split
    from run import load_doc_texts, score_record
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--logs", type=Path, nargs="+", required=True)
    ap.add_argument("--judge", type=Path, nargs="+", required=True)
    ap.add_argument("--side", choices=["tune", "holdout"], required=True)
    ap.add_argument("--out", type=Path, required=True, help="path prefix, e.g. results/main_tune")
    ap.add_argument("--questions", type=Path, default=QUESTIONS_PATH)
    args = ap.parse_args(argv)

    qs = {q["id"]: q for q in (json.loads(l) for l in args.questions.read_text(encoding="utf-8").splitlines() if l.strip())}
    split = load_split()
    judge = load_judge(args.judge)
    groups: dict[str, list[tuple[str, list]]] = defaultdict(list)
    costs: dict[str, float] = defaultdict(float)
    for p in args.logs:
        calls = read_records(p)
        recs = [r for r in final_records(calls) if split.get(r.question_id) == args.side]
        if not recs:
            continue
        s = system_key(recs[0].model_dump())
        groups[s].append((min(r.timestamp_utc for r in recs), recs))
        costs[s] += sum(r.cost_usd or 0 for r in calls)
    doc_ids = {d.doc_id for g in groups.values() for _, recs in g for r in recs for d in r.retrieved} | \
              {c["doc_id"] for g in groups.values() for _, recs in g for r in recs if r.parsed for c in r.parsed["citations"]}
    doc_texts = load_doc_texts(doc_ids)
    rows_by_sys, flat = {}, []
    for s, reps in groups.items():
        rows_by_sys[s] = []
        for k, (_, recs) in enumerate(sorted(reps, key=lambda x: x[0]), start=1):
            rows = []
            for r in recs:
                q = qs[r.question_id]
                row = question_row(r.model_dump(), q, score_record(r, q, doc_texts), judge, doc_texts)
                row.update(system=s, repeat=k, run_id=r.run_id)
                rows.append(row)
            rows_by_sys[s].append(rows)
            flat += rows
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with (args.out.parent / f"{args.out.name}_per_question.csv").open("w", newline="", encoding="utf-8") as fh:
        cols = ["system", "repeat", "run_id", "question_id", "task_type", "expected", "outcome", "answer",
                "correct", "fully_valid", "n_support", "n_supported", "n_partial", "rubric_pass", "premise",
                "trust_strict", "trust_lenient", "judge_missing"]
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(flat)
    jv = sorted({j.get("judge_prompt_version", "?") + " " + j.get("judge_prompt_hash", "")[:12] for j in judge.values()})
    meta = (f"Side: {args.side}. Scorer commit {git_commit()}. Judge prompt(s): {', '.join(jv)}. "
            f"Run ids: {', '.join(sorted({x['run_id'] for x in flat}))}.")
    text = meta + "\n\n" + summarise(rows_by_sys, costs)
    (args.out.parent / f"{args.out.name}_summary.md").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
