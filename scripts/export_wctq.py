"""Export the TUNE questions for the WCTQ team (cross-team test, decided 29 Oct).

Every field of every tune question is exported: question, gold answer, evidence,
inputs, rubric, perturbation and so on. Holdout questions are never exported
(spec 9b): WCTQ's reported score comes from the holdout, so the tune set can be
shared for tuning, like we use it ourselves.

    python scripts/export_wctq.py
        # writes wctq/tune_questions.csv (nested fields as JSON text),
        #        wctq/tune_questions.jsonl (same records, lossless) and wctq/README.md

Re-run whenever questions are added or fixed; the list fingerprint changes with
the question set, so both teams can tell which version was answered.
"""

from __future__ import annotations

import csv
import hashlib
import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = ROOT / "data" / "questions" / "pilot_v03.jsonl"
SPLIT = ROOT / "data" / "questions" / "split_v1.csv"
OUT = ROOT / "wctq"


def load() -> tuple[list[dict], dict[str, str]]:
    qs = [json.loads(l) for l in QUESTIONS.read_text(encoding="utf-8").splitlines() if l.strip()]
    with SPLIT.open(newline="", encoding="utf-8") as fh:
        split = {r["id"]: r["split"] for r in csv.DictReader(fh)}
    missing = [q["id"] for q in qs if q["id"] not in split]
    if missing:
        raise SystemExit(f"not in the split file: {', '.join(missing)} (assign them with src/split.py first)")
    return qs, split


def tune_records(qs: list[dict], split: dict[str, str]) -> list[dict]:
    return sorted((q for q in qs if split[q["id"]] == "tune"), key=lambda q: q["id"])


def columns(records: list[dict]) -> list[str]:
    """Every field that appears in any record, in first-seen order."""
    cols: list[str] = []
    for r in records:
        cols += [k for k in r if k not in cols]
    return cols


def csv_cell(v):
    """Lists and dicts as compact JSON text; None as empty; everything else as is."""
    if v is None:
        return ""
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)
    return v


def fingerprint(recs: list[dict]) -> str:
    """Changes when any field of any exported question changes."""
    text = "\n".join(json.dumps(r, sort_keys=True, ensure_ascii=False) for r in recs)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


README = """# Tune questions for the WCTQ team

Exported {today} from `data/questions/pilot_v03.jsonl` by `scripts/export_wctq.py`.
**{n} tune questions**, list fingerprint `{fp}` (changes whenever a question is added or edited).

## Files
- `tune_questions.jsonl`: one question per line, every field, exactly as in our question file.
- `tune_questions.csv`: the same records, one column per field. Nested fields (`gold`, `evidence`,
  `inputs`, `rubric`, `periods`, `companies`, `perturbation`) are JSON text inside the cell.

Field definitions: `src/schema.py` (question schema v0.3) and `docs/scoring_spec.md`.

## Ground rules
- These are the **tune** questions, with answers, for building and tuning your system.
  {held} held-out questions are not shared; **the WCTQ score we report comes from the holdout only.**
  Any results on these tune questions are labelled as tuned-on, never compared as a test result.
- `status`: `verified` is final. `needs_fix` means the wording, rubric or accepted answers are being
  corrected ({fixing}); their gold values do not change. `draft` means the question has not been
  verified yet ({drafts}): **anything in it, including the gold answer, may still change.** Tune on
  verified questions only, or expect changes. We will re-export after verification.
- `perturbation.removed_doc_ids`: for removed-evidence questions, the documents the system must not use.
  The correct answer there is "insufficient evidence".

## Answer format (spec O1)
One JSON object per question:

```json
{{"id": "bac004", "answer": "...", "value": null, "unit": null,
  "insufficient_evidence": false,
  "citations": [{{"doc_id": "BAC-8K-2026Q3-EX993", "quote": "copied word for word, 20+ characters"}}]}}
```

- `value` and `unit` for numeric answers (units: USD, USD_mn, USD_bn, usd_per_share, pct, pp, bps, ratio, count).
- `doc_id` from our manifest (`data/manifest.csv`); its `wctq_doc_id` column maps your document ids to ours.
- Use only the corpus documents (`data/corpus_lock.csv`), not outside knowledge.

Contact: Niharika Madana, Ciara Wacker.
"""


def main() -> None:
    qs, split = load()
    recs = tune_records(qs, split)
    OUT.mkdir(exist_ok=True)
    cols = columns(recs)
    with (OUT / "tune_questions.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows({c: csv_cell(r.get(c)) for c in cols} for r in recs)
    (OUT / "tune_questions.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
    held = sum(1 for s in split.values() if s == "holdout")
    fixing = [r["id"] for r in recs if r["status"] == "needs_fix"]
    drafts = [r["id"] for r in recs if r["status"] not in ("verified", "needs_fix")]
    fp = fingerprint(recs)
    (OUT / "README.md").write_text(README.format(
        today=date.today().isoformat(), n=len(recs), fp=fp, held=held,
        fixing=", ".join(fixing) or "none", drafts=", ".join(drafts) or "none"), encoding="utf-8")
    print(f"{len(recs)} tune questions, {len(cols)} fields -> {OUT} (fingerprint {fp})")
    if fixing:
        print(f"needs_fix ({len(fixing)}): {', '.join(fixing)}")
    if drafts:
        print(f"draft, not verified ({len(drafts)}): {', '.join(drafts)}")


if __name__ == "__main__":
    main()
