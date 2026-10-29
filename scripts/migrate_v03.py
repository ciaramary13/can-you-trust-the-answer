"""One-off: convert v0.2 question files to schema v0.3.

Does only the mechanical part (renames, splits, doc_id mapping). Anything that needs
judgement is left for a person, and the validation report at the end lists it.

    python scripts/migrate_v03.py
"""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from schema import Question, check_doc_ids, check_unique_ids, manifest_doc_ids  # noqa: E402

SOURCES = [  # (file, created_by, ids to take; None = all)
    (ROOT / "data" / "ciara_12_v03_draft.jsonl", "ciara", None),
    (ROOT / "data" / "initial_questions.jsonl", "initial_set",
     {"jpm001", "jpm002", "wfc001", "bac001", "pnc001", "jpm009", "jpm010",
      "wfc006", "bac006", "jpm014", "jpm016", "bac009", "pnc007"}),
]
OUT = ROOT / "data" / "questions" / "pilot_v03.jsonl"
QUARTER_END = {"Q1": "03-31", "Q2": "06-30", "Q3": "09-30", "Q4": "12-31"}
MATERIAL = re.compile(r"\s*\(material omission if missing\)", re.I)


def doc_id_map() -> dict[str, str]:
    """Old style '0001628280-26-065582/ex99-2' -> manifest doc_id."""
    m = {}
    with open(ROOT / "data" / "manifest.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            ex = (r["exhibit"] or r["form"]).lower().replace(".", "-").replace("ex-", "ex")
            m[f"{r['accession']}/{ex}"] = r["doc_id"]
            if r["form"] == "10-Q":
                m[f"{r['accession']}/10q"] = r["doc_id"]
    return m


def fix_doc_id(old: str, mapping: dict[str, str]) -> str:
    key = re.sub(r"\s*\(.*?\)", "", old).strip().lower()   # drops "(exhibit no. TBC)"
    return mapping.get(key, old)                            # unknown ids stay, and get reported


def periods(p: dict) -> list[dict]:
    m = re.fullmatch(r"(Q[1-4]) (\d{4}) to (Q[1-4]) (\d{4})", p["label"])
    if not m:
        return [p]
    (q1, y1, q2, y2) = m.groups()
    return [{"label": f"{q} {y}", "period_end": f"{y}-{QUARTER_END[q]}", "period_type": "quarter"}
            for q, y in ((q1, y1), (q2, y2))]


def convert(old: dict, created_by: str, mapping: dict[str, str]) -> dict:
    ev = lambda e: {**e, "doc_id": fix_doc_id(e["doc_id"], mapping)}
    g_old = old["gold"]
    gold: dict = {"unit": g_old.get("unit")}
    if isinstance(g_old.get("value"), (int, float)):
        gold["value"] = g_old["value"]
    elif old["expected_behavior"] == "abstain":
        gold["unit"] = None
        gold["abstain_reason"] = ("removed_evidence" if old.get("perturbation")
                                  else {"not_disclosed": "not_disclosed"}.get(g_old.get("value"), "not_yet_reported"))
    elif g_old.get("value") is not None:
        gold["text"] = g_old["value"]
        if old["task_type"] == "table_interpretation":
            gold["accepted_answers"] = [g_old["value"]]          # K1: a person should add aliases
    if g_old.get("tolerance"):
        t = g_old["tolerance"]
        gold["tolerance"] = {t["type"]: t["amount"],
                             "reason": old.get("tolerance_reason") or "TODO: why this tolerance"}

    inputs, evidence = [], []
    for i in old.get("inputs", []):
        e = ev(i["evidence"])
        if e not in evidence:
            evidence.append(e)
        if i.get("value") is not None:                          # text quotes are evidence only
            inputs.append({**i, "evidence": e})
    keep_inputs = old["task_type"] in {"calculation", "quarterly_comparison", "synthesis", "table_interpretation"}

    pert = old.get("perturbation")
    return {
        "id": old["id"], "schema_version": "0.3", "status": "draft", "created_by": created_by,
        "verified_by": old.get("verified_by"), "task_type": old["task_type"],
        "expected_behavior": old["expected_behavior"], "non_gaap": old.get("non_gaap", False),
        "companies": [old["company"]], "periods": periods(old["period"]),
        "question": old["question"], "gold": gold, "evidence": evidence,
        "inputs": inputs if keep_inputs else [],
        "rubric": [{"type": r["type"], "text": MATERIAL.sub("", r["text"]),
                    "material": bool(MATERIAL.search(r["text"]))} for r in old.get("rubric", [])],
        "perturbation": ({"type": pert["type"], "source_id": pert["source_id"],
                          "removed_doc_ids": [fix_doc_id(d, mapping) for d in pert["removed_doc_ids"]]}
                         if pert else None),
        "answer_source": old.get("answer_source", "filing").split("+"),
        "xbrl_concept": old.get("xbrl_concept"), "corpus_version": "v0",
    }


def main() -> None:
    mapping = doc_id_map()
    rows = []
    for path, who, ids in SOURCES:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip() and (ids is None or json.loads(line)["id"] in ids):
                rows.append(convert(json.loads(line), who, mapping))

    valid, problems = [], []
    for r in rows:
        try:
            valid.append(Question.model_validate(r))
        except Exception as err:
            msgs = [e["msg"].removeprefix("Value error, ") for e in err.errors()]
            problems.append(f"{r['id']}: " + " | ".join(msgs))
    problems += check_unique_ids(valid) + check_doc_ids(valid, manifest_doc_ids(ROOT / "data" / "manifest.csv"))
    todos = [f"{r['id']}: tolerance reason missing" for r in rows
             if "TODO" in json.dumps(r.get("gold", {}).get("tolerance") or {})]

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"wrote {len(rows)} questions to {OUT.relative_to(ROOT)}")
    print(f"{len(rows) - len({p.split(':')[0] for p in problems})} pass as-is; to fix by hand:")
    for p in problems + todos:
        print("  -", p)


if __name__ == "__main__":
    main()