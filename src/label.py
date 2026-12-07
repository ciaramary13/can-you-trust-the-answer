"""Blind label sheets for judge validation (spec J1, J2; docs/kappa_threshold.md).

    python src/label.py sample --n 40               # which tune questions to run for labelling
    python src/run.py ... --ids <those ids>          # once per model under test (needs API keys)
    python src/label.py sheets --logs runs/a.jsonl runs/b.jsonl runs/c.jsonl --out labels/round1
    # -> labels/round1/sheet_niha.csv, sheet_ciara.csv, key.csv, instructions.md
    python src/kappa.py --a labels/round1/sheet_niha.csv --b labels/round1/sheet_ciara.csv --key labels/round1/key.csv

One row per unit of agreement (J2), i.e. per thing the judge decides:

    support          each valid citation of an answer (S1)
    rubric_mention   each must_mention / should_mention rubric item (R1)
    rubric_must_not  each must_not rubric item (R1)
    premise          each answer to a correct_premise question (F1)
    choice           each answer that names an accepted AND a rejected option (K1a)

Design choices (each can be overturned by the team):
  L1  `judge_units` decides which units exist. The judge pass must call the same
      function, so humans and judge label exactly the same set.
  L2  Units exist only for answer attempts (abstention_outcome == answer_attempt).
      A parse failure, API error or abstention gives the judge nothing to decide:
      it is already scored by code (O2, A1).
  L3  Only VALID citations get a support unit (S1: C1-C6 first, then the judge).
  L3a A support unit carries its PASSAGE (S1, judge j2): the first retrieved chunk
      (in rank order) from the cited document whose text contains the quote, as the
      model saw it; None when no retrieved chunk contains it.
  L4  Each row shows exactly the text the judge gets for that unit (the user
      message from src/judge.py), and instructions.md holds the judge's own
      instructions (J1, J5: like is compared with like). For rubric rows the
      item is shown alone, labelled id r1.
  L5  Blind: sheets show an opaque item id, never the model, system, run or
      question id. Those are in key.csv, which labellers do not open. An answer
      can still reveal its model in its wording; labellers ignore that.
  L6  Every labeller gets the same items, each in their own shuffled order.
  L7  Sheets are never overwritten: labels in them would be lost.
  L8  Holdout questions are refused (9b): labels are used to change the judge
      prompt, so labelling holdout answers would leak the holdout into tuning.
  L9  Sample: verified tune questions that the judge has something to do on.
      Every correct_premise question and every question with rejected_answers
      is always included (a random draw could miss F1 and K1a entirely); the
      rest is drawn at random with a fixed seed.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
from pathlib import Path
from typing import Iterable, Mapping

from judge import COMMON, TASKS, choice_messages, premise_messages, rubric_messages, support_messages
from kappa import LABEL_SETS
from scoring import abstention_outcome, normalize, score_categorical, score_citations

PROJECT_ROOT = Path(__file__).resolve().parents[1]
LABELLERS = ("niha", "ciara")
SHEET_COLUMNS = ["item_id", "item_type", "allowed_labels", "content", "label", "note"]
KEY_COLUMNS = ["item_id", "item_type", "question_id", "run_id", "system", "model_version", "unit"]
TASK_OF = {"support": "support", "rubric_mention": "rubric", "rubric_must_not": "rubric",
           "premise": "premise", "choice": "choice"}


# --- which questions to label ---------------------------------------------------

def sample_questions(questions: list[dict], split: Mapping[str, str], n: int, seed: int = 0) -> list[str]:
    """L9. Returns sorted question ids."""
    pool = [q for q in questions
            if split.get(q["id"]) == "tune" and q["status"] == "verified"
            and q["expected_behavior"] in ("answer", "correct_premise")]
    must = [q["id"] for q in pool
            if q["expected_behavior"] == "correct_premise" or (q.get("gold") or {}).get("rejected_answers")]
    if len(must) > n:
        raise ValueError(f"n={n} is smaller than the {len(must)} questions that must be included")
    if n > len(pool):
        raise ValueError(f"n={n} but only {len(pool)} verified tune questions qualify")
    rest = sorted(q["id"] for q in pool if q["id"] not in must)
    return sorted(must + random.Random(seed).sample(rest, n - len(must)))


# --- which units the judge decides (L1-L3) --------------------------------------

def rubric_item_type(rubric_type: str) -> str:
    if rubric_type == "must_not":
        return "rubric_must_not"
    if rubric_type in ("must_mention", "should_mention"):
        return "rubric_mention"
    raise ValueError(f"unknown rubric item type {rubric_type!r}")


def passage_for(rec: Mapping, doc_id: str, quote: str, chunk_texts: Mapping[str, str] | None) -> str | None:
    """L3a: the retrieved chunk (rank order) from doc_id that contains the quote."""
    if not chunk_texts:
        return None
    nq = normalize(quote)
    for r in sorted(rec.get("retrieved", []), key=lambda r: r.get("rank", 0)):
        text = chunk_texts.get(r.get("chunk_id"))
        if r["doc_id"] == doc_id and text and nq in normalize(text):
            return text
    return None


def judge_units(rec: Mapping, q: Mapping, doc_texts: Mapping[str, str],
                chunk_texts: Mapping[str, str] | None = None) -> list[dict]:
    """Every unit the judge decides for one logged call. rec is a run-log record
    as a dict (runlog.CallRecord.model_dump()). Each unit: item_type, unit (a
    stable name within the call) and content (what the judge's user message says)."""
    a = rec.get("parsed")
    if rec.get("api_error") or rec.get("parse_failure") or a is None:
        return []
    if abstention_outcome(q["expected_behavior"], a["insufficient_evidence"]) != "answer_attempt":
        return []
    units = []
    retrieved = [r["doc_id"] for r in rec.get("retrieved", [])]
    checked = score_citations(a["citations"], a["insufficient_evidence"], doc_texts, retrieved_doc_ids=retrieved)
    for i, (cit, row) in enumerate(zip(a["citations"], checked["citations"])):
        if row["valid"]:
            units.append({"item_type": "support", "unit": f"citation:{i}",
                          "content": support_messages(q["question"], a, cit["doc_id"], cit["quote"],
                                                      passage_for(rec, cit["doc_id"], cit["quote"], chunk_texts))[1]["content"]})
    for i, item in enumerate(q.get("rubric") or [], start=1):
        units.append({"item_type": rubric_item_type(item["type"]), "unit": f"rubric:r{i}",
                      "content": rubric_messages(q["question"], a, [item])[1]["content"]})
    gold = q.get("gold") or {}
    if q["expected_behavior"] == "correct_premise":
        units.append({"item_type": "premise", "unit": "premise",
                      "content": premise_messages(q["question"], a, gold["false_claim"])[1]["content"]})
    if gold.get("accepted_answers") and gold.get("value") is None:
        k = score_categorical(a.get("answer"), gold["accepted_answers"], gold.get("rejected_answers", []))
        if k["label"] == "needs_judge":
            units.append({"item_type": "choice", "unit": "choice",
                          "content": choice_messages(q["question"], a, gold["accepted_answers"],
                                                     gold.get("rejected_answers", []))[1]["content"]})
    return units


def item_id(rec: Mapping, unit: str) -> str:
    """Opaque and stable: the same call and unit always get the same id."""
    raw = "|".join([rec["run_id"], rec["question_id"], rec["system"], unit])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def build_items(records: Iterable[Mapping], questions: Mapping[str, dict], doc_texts: Mapping[str, str],
                split: Mapping[str, str] | None = None,
                chunk_texts: Mapping[str, str] | None = None) -> list[dict]:
    items, seen = [], set()
    for rec in records:
        qid = rec["question_id"]
        if split is not None and split.get(qid) != "tune":
            raise ValueError(f"{qid} is not a tune question: holdout answers are never labelled (L8)")
        key = (rec["run_id"], qid, rec["system"])
        if key in seen:
            raise ValueError(f"{key} is logged twice; label one call per question and system")
        seen.add(key)
        for u in judge_units(rec, questions[qid], doc_texts, chunk_texts):
            items.append({"item_id": item_id(rec, u["unit"]), "item_type": u["item_type"],
                          "content": u["content"], "question_id": qid, "run_id": rec["run_id"],
                          "system": rec["system"], "model_version": rec.get("model_version", ""),
                          "unit": u["unit"]})
    return items


# --- files ------------------------------------------------------------------------

def instructions_text() -> str:
    parts = ["# Labelling instructions",
             "",
             "These are the judge's own instructions (src/judge.py). Label each row of your sheet",
             "on your own; do not discuss items until both sheets are finished (spec J1).",
             "Put one of the row's allowed labels in `label`; use `note` for anything unclear.",
             "Ignore anything in an answer that hints at which model wrote it.",
             "Rubric rows show one rubric item each; judge it as if it were the only item.",
             "",
             "## Rules for every row", "", COMMON, ""]
    for item_type, task in TASK_OF.items():
        parts += [f"## Rows of type `{item_type}`", "", TASKS[task], ""]
    parts += ["(The JSON format lines are for the judge model; you only fill in `label`.)", ""]
    return "\n".join(parts)


def write_sheets(items: list[dict], out_dir: str | Path, labellers: Iterable[str] = LABELLERS,
                 seed: int = 0) -> dict[str, Path]:
    out = Path(out_dir)
    labellers = list(labellers)
    targets = {name: out / f"sheet_{name}.csv" for name in labellers}
    existing = [p for p in [*targets.values(), out / "key.csv"] if p.exists()]
    if existing:
        raise FileExistsError(f"refusing to overwrite {', '.join(map(str, existing))} (L7)")
    if len({i["item_id"] for i in items}) != len(items):
        raise ValueError("duplicate item ids")
    out.mkdir(parents=True, exist_ok=True)
    for name, path in targets.items():
        rows = sorted(items, key=lambda i: i["item_id"])
        random.Random(f"{seed}:{name}").shuffle(rows)
        with path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=SHEET_COLUMNS)
            w.writeheader()
            for i in rows:
                w.writerow({"item_id": i["item_id"], "item_type": i["item_type"],
                            "allowed_labels": " | ".join(LABEL_SETS[i["item_type"]]),
                            "content": i["content"], "label": "", "note": ""})
    with (out / "key.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=KEY_COLUMNS)
        w.writeheader()
        for i in sorted(items, key=lambda i: i["item_id"]):
            w.writerow({k: i[k] for k in KEY_COLUMNS})
    (out / "instructions.md").write_text(instructions_text(), encoding="utf-8")
    targets["key"] = out / "key.csv"
    return targets


def summary(items: list[dict]) -> str:
    from collections import Counter
    by_type = Counter(i["item_type"] for i in items)
    return (f"{len(items)} items from {len({(i['run_id'], i['question_id'], i['system']) for i in items})} answers, "
            f"{len({i['question_id'] for i in items})} questions: "
            + ", ".join(f"{t} {by_type[t]}" for t in LABEL_SETS))


# --- CLI ------------------------------------------------------------------------

def _load_questions(path: Path) -> dict[str, dict]:
    return {q["id"]: q for q in (json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip())}


def main(argv=None) -> None:
    from recall import QUESTIONS_PATH, load_split       # heavy imports only for the CLI
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample", help="choose the tune questions to run for labelling (L9)")
    s.add_argument("--n", type=int, default=40)
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--questions", type=Path, default=QUESTIONS_PATH)
    t = sub.add_parser("sheets", help="write blind label sheets from run logs")
    t.add_argument("--logs", type=Path, nargs="+", required=True)
    t.add_argument("--out", type=Path, required=True)
    t.add_argument("--labellers", nargs="+", default=list(LABELLERS))
    t.add_argument("--seed", type=int, default=0)
    t.add_argument("--questions", type=Path, default=QUESTIONS_PATH)
    args = ap.parse_args(argv)

    questions = _load_questions(args.questions)
    split = load_split()
    if args.cmd == "sample":
        ids = sample_questions(list(questions.values()), split, args.n, args.seed)
        print(" ".join(ids))
        return
    from run import load_doc_texts
    from runlog import final_records, read_records
    records = [r.model_dump() for p in args.logs for r in final_records(read_records(p))]
    doc_ids = ({r["doc_id"] for rec in records for r in rec["retrieved"]}
               | {c["doc_id"] for rec in records if rec["parsed"] for c in rec["parsed"]["citations"]})
    from chunker import read_chunks
    chunk_texts = {c.chunk_id: c.text for c in read_chunks()}
    items = build_items(records, questions, load_doc_texts(doc_ids), split, chunk_texts)
    paths = write_sheets(items, args.out, args.labellers, args.seed)
    print(summary(items))
    for name, p in paths.items():
        print(f"  {name}: {p}")


if __name__ == "__main__":
    main()
