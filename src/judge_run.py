"""Judge pass: label every judge unit of one or more run logs (spec S1, R1, F1, K1a).

    python src/judge_run.py run --logs runs/a.jsonl runs/b.jsonl runs/c.jsonl \\
        --model <judge model, dated> --provider <host> --price-in <$/1M> --price-out <$/1M>
    python src/judge_run.py csv runs/judge_<id>.jsonl --key labels/round1/key.csv --out labels/round1/judge.csv
    python src/kappa.py --a ... --b ... --reconciled ... --judge labels/round1/judge.csv --key labels/round1/key.csv

Design choices (each can be overturned by the team):
  G1  The units are `label.build_items`: the judge labels exactly the items the
      human sheets hold, with the same item ids (label.py L1), so kappa.py can join them.
  G2  The judge gets exactly the sheet row as its user message (L4), under the
      judge's system prompt (judge.py). Rubric items are judged one at a time, as
      humans label them, so judge and humans see the same input (J1, J5).
  G3  A reply that does not parse (O1-style strictness, judge.parse_judge_output) is
      asked again, up to `--parse-tries` times in all. If it still fails, the label
      is blank: kappa.py excludes it and reports it (K3); it is never guessed.
  G4  S2: the judge's maker (the part of the model id before '/') must differ from
      the maker of every model whose answers it judges. Refused otherwise.
  G5  Every call is logged (model, host, prompt version and hash, raw reply, tokens,
      cost) to runs/judge_<id>.jsonl; the id is a hash of the judge setup only (model,
      host, temperature, prompt hash). Items are keyed by item_id (which includes the
      run id), so one file collects every run judged with that setup, a re-run resumes,
      and judging more logs later never re-judges items already done.
  G6  The console shows progress and failures only, never a label: the labellers run
      this script, and seeing the judge's labels before labelling breaks J1 (blind).
      Labels are read from the jsonl only after both labellers are done.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Mapping

from judge import JUDGE_PROMPT_VERSION, _messages, judge_prompt_hash, parse_judge_output
from label import TASK_OF, build_items

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUNS_DIR = PROJECT_ROOT / "runs"


def maker(model_id: str) -> str:
    return model_id.split("/", 1)[0].lower() if "/" in model_id else model_id.lower()


def check_family(judge_model: str, records: list[Mapping]) -> None:
    """G4 / spec S2."""
    clash = sorted({r["model_version"] for r in records if maker(r["model_version"]) == maker(judge_model)})
    if clash:
        raise SystemExit(f"S2: the judge {judge_model} is from the same maker as {clash}")


def rubric_item_of(item: Mapping, question: Mapping) -> dict:
    """The rubric item a 'rubric:rN' unit refers to."""
    n = int(item["unit"].split(":r", 1)[1])
    return question["rubric"][n - 1]


def label_of(verdict) -> str:
    return verdict.items[0].label if hasattr(verdict, "items") else verdict.label


def judge_items(items: list[dict], questions: Mapping[str, dict], client, model: str,
                temperature: float | None, out: Path, parse_tries: int = 3,
                price_in: float | None = None, price_out: float | None = None, workers: int = 1) -> Path:
    """Call the judge on every item not yet in `out`; append one line per item (G3, G5).
    workers > 1 judges several items at once (threads); lines are still written one at a
    time by this thread, so the file stays one JSON object per line."""
    from run import call_with_retries
    done = set()
    if out.exists():
        done = {json.loads(l)["item_id"] for l in out.read_text(encoding="utf-8").splitlines() if l.strip()}
    out.parent.mkdir(parents=True, exist_ok=True)
    todo = [(i, it) for i, it in enumerate(items, 1) if it["item_id"] not in done]

    def write(i, it, line):
        with out.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(line, ensure_ascii=False) + "\n")
        # G6: progress only, never the label: the labellers watch this console (J1 blind).
        print(f"  {i}/{len(items)} {it['item_type']}{'' if line['label'] else ': FAILED (blank)'}")

    def judge_one(it):
        task = TASK_OF[it["item_type"]]
        rubric = [rubric_item_of(it, questions[it["question_id"]])] if task == "rubric" else None
        messages = _messages(task, it["content"])
        attempts, label, reason, tin_all, tout_all = [], None, None, 0, 0
        for _ in range(parse_tries):
            text, tin, tout, ms, err = call_with_retries(client, messages, model, temperature)
            tin_all += tin or 0
            tout_all += tout or 0
            if err is not None:
                attempts.append({"raw": None, "error": f"api: {err}"})
                continue
            parsed = parse_judge_output(text, task, rubric)
            if parsed.parse_failure:
                attempts.append({"raw": text, "error": parsed.error})
                continue
            attempts.append({"raw": text, "error": None})
            v = parsed.verdict
            label = label_of(v)
            reason = v.items[0].reason if hasattr(v, "items") else v.reason
            break
        cost = None
        if price_in is not None and price_out is not None:
            cost = round(tin_all / 1e6 * price_in + tout_all / 1e6 * price_out, 6)
        line = {"item_id": it["item_id"], "item_type": it["item_type"], "label": label, "reason": reason,
                "question_id": it["question_id"], "run_id": it["run_id"], "system": it["system"],
                "unit": it["unit"], "judge_model": model, "judge_provider": client.provider,
                "judge_prompt_version": JUDGE_PROMPT_VERSION, "judge_prompt_hash": judge_prompt_hash(),
                "temperature": temperature, "attempts": attempts,
                "input_tokens": tin_all, "output_tokens": tout_all, "cost_usd": cost}
        return line

    if workers <= 1:
        for i, it in todo:
            write(i, it, judge_one(it))
    else:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(judge_one, it): (i, it) for i, it in todo}
            for f in as_completed(futures):
                i, it = futures[f]
                write(i, it, f.result())
    return out


def write_csv(judge_files: list[Path], out: Path, key: Path | None = None) -> Path:
    """item_id, item_type, label for kappa.py (blank = parse failure, K3). With --key,
    only the items of that label round, and every one of them must be present."""
    rows = {}
    for f in judge_files:
        for l in f.read_text(encoding="utf-8").splitlines():
            if l.strip():
                r = json.loads(l)
                rows[r["item_id"]] = r
    wanted = None
    if key is not None:
        with key.open(newline="", encoding="utf-8") as fh:
            wanted = {r["item_id"] for r in csv.DictReader(fh)}
        missing = sorted(wanted - set(rows))
        if missing:
            raise SystemExit(f"the judge has not labelled {len(missing)} items of {key.name}, e.g. {missing[:5]}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["item_id", "item_type", "label"])
        w.writeheader()
        for iid in sorted(wanted if wanted is not None else rows):
            w.writerow({"item_id": iid, "item_type": rows[iid]["item_type"], "label": rows[iid]["label"] or ""})
    return out


def main(argv=None) -> None:
    from run import OpenRouterClient, _temperature
    from runlog import final_records, make_run_id, read_records
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--logs", type=Path, nargs="+", required=True)
    r.add_argument("--model", required=True, help="dated judge model id, e.g. google/<model>-<date>")
    r.add_argument("--provider", required=True, help="the one host to pin (X3)")
    r.add_argument("--temperature", type=_temperature, default=0.0)
    r.add_argument("--parse-tries", type=int, default=3)
    r.add_argument("--workers", type=int, default=1, help="items judged at once (threads)")
    r.add_argument("--price-in", type=float)
    r.add_argument("--price-out", type=float)
    c = sub.add_parser("csv")
    c.add_argument("files", type=Path, nargs="+")
    c.add_argument("--out", type=Path, required=True)
    c.add_argument("--key", type=Path)
    args = ap.parse_args(argv)

    if args.cmd == "csv":
        print("wrote", write_csv(args.files, args.out, args.key))
        return
    from chunker import read_chunks
    from recall import QUESTIONS_PATH
    from run import load_doc_texts
    questions = {q["id"]: q for q in (json.loads(l) for l in QUESTIONS_PATH.read_text(encoding="utf-8").splitlines() if l.strip())}
    records = [x.model_dump() for p in args.logs for x in final_records(read_records(p))]
    check_family(args.model, records)
    doc_ids = ({d["doc_id"] for x in records for d in x["retrieved"]}
               | {c["doc_id"] for x in records if x["parsed"] for c in x["parsed"]["citations"]})
    items = build_items(records, questions, load_doc_texts(doc_ids), None,
                        {ch.chunk_id: ch.text for ch in read_chunks()})
    judge_id = make_run_id({"model": args.model, "provider": args.provider, "temperature": args.temperature,
                            "prompt_hash": judge_prompt_hash()})
    out = RUNS_DIR / f"judge_{judge_id}.jsonl"
    print(f"{len(items)} items from {len(args.logs)} logs -> {out}")
    judge_items(items, questions, OpenRouterClient(args.provider), args.model, args.temperature, out,
                args.parse_tries, args.price_in, args.price_out, args.workers)
    lines = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines() if l.strip()]
    failed = sum(1 for l in lines if l["label"] is None)
    cost = sum(l["cost_usd"] or 0 for l in lines)
    print(f"{len(lines)} items labelled, {failed} blank after {args.parse_tries} tries | cost ${cost:.4f} | {out}")


if __name__ == "__main__":
    main()
