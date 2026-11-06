"""Second-person verification of pilot questions.

    # 1. Worksheet of everything you need to check (skips your own questions)
    python src/verify.py worksheet --by ciara

    # 2. Record each result as you go (validates, then rewrites the question file)
    python src/verify.py mark key001 --by ciara --result verified
    python src/verify.py mark rf003 --by ciara --result needs_fix --note "Q2 provision is 67 not 68"

    # 3. Progress
    python src/verify.py status

Automatic pre-checks (V1-V6) catch typos before you open a filing. They don't
replace checking: a quote can be internally consistent and still come from the
wrong column, period or bank. Only the person verifying can confirm that.

Every mark is also appended to data/questions/verification_log.csv with the
date and note, so there's a record of who checked what and why something
failed. The question file has no notes field, so the log keeps them.
"""

from __future__ import annotations

import argparse
import ast
import csv
import datetime as dt
import json
import operator
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from schema import Question, manifest_doc_ids  # noqa: E402

QUESTIONS_PATH = PROJECT_ROOT / "data" / "questions" / "pilot_v03.jsonl"
SPLIT_PATH = PROJECT_ROOT / "data" / "questions" / "split_v1.csv"
MANIFEST_PATH = PROJECT_ROOT / "data" / "manifest.csv"
LOG_PATH = PROJECT_ROOT / "data" / "questions" / "verification_log.csv"
LOG_FIELDS = ["date", "id", "verifier", "result", "note"]


# --- file I/O ------------------------------------------------------------------

def read_raw(path: Path = QUESTIONS_PATH) -> list[dict]:
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def write_raw(rows: list[dict], path: Path = QUESTIONS_PATH) -> None:
    """Same line format as the existing file, so diffs show only real changes."""
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    path.write_text(text, encoding="utf-8")


def read_split(path: Path = SPLIT_PATH) -> dict[str, str]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as fh:
        return {r["id"]: r["split"] for r in csv.DictReader(fh)}


# --- automatic pre-checks ------------------------------------------------------------

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Pow: operator.pow, ast.USub: operator.neg,
        ast.UAdd: operator.pos}


def eval_formula(formula: str, names: dict[str, float]) -> float:
    """Arithmetic only (+ - * / ** and names); anything else raises."""
    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.Name):
            return names[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "abs":
            return abs(ev(node.args[0]))
        raise ValueError(f"unsupported expression: {ast.dump(node)[:60]}")
    return ev(ast.parse(formula, mode="eval"))


def printed_forms(x: float) -> set[str]:
    """How a number might be printed in a filing: 153089 -> 153,089; -3.8 -> 3.8, (3.8)."""
    a = abs(x)
    forms = {f"{a:,.0f}"} if a == int(a) else {f"{a:,.{d}f}".rstrip("0") for d in (1, 2, 3)}
    forms |= {f.replace(",", "") for f in forms}
    return forms


def number_in_quote(x: float, quote: str) -> bool:
    tokens = set(re.findall(r"\d[\d,]*(?:\.\d+)?", quote))
    tokens |= {t.rstrip("0").rstrip(".") if "." in t else t for t in tokens}
    if printed_forms(x) & tokens:
        return True
    # "$1.2B" / "1.2 billion" in prose, with the input stored in $ millions
    for t in re.findall(r"(\d[\d,]*(?:\.\d+)?)\s*(?:B\b|bn\b|billion)", quote, flags=re.IGNORECASE):
        if abs(float(t.replace(",", "")) * 1000 - abs(x)) < 1e-6:
            return True
    return False


def prechecks(q: dict, known_docs: set[str], by_id: dict[str, dict]) -> list[str]:
    """Problems found automatically. Empty list = nothing caught (not = verified)."""
    probs: list[str] = []
    gold = q.get("gold") or {}

    # V1 every cited document exists in the frozen corpus
    docs = [e["doc_id"] for e in q.get("evidence", [])] + \
           [i["evidence"]["doc_id"] for i in q.get("inputs", [])]
    probs += [f"V1 unknown doc_id {d}" for d in docs if d not in known_docs]

    # V2 each input's value is printed in its own quote
    for i in q.get("inputs", []):
        if not number_in_quote(i["value"], i["evidence"]["quote"]):
            probs.append(f"V2 input {i['name']}={i['value']} not found in its quote")

    # V3 calculation: formula on the inputs reproduces the gold within tolerance
    if q.get("formula") and gold.get("value") is not None:
        try:
            got = eval_formula(q["formula"], {i["name"]: i["value"] for i in q["inputs"]})
            tol = (gold.get("tolerance") or {}).get("abs", 0) or 0
            if abs(got - gold["value"]) > tol + 1e-9:
                probs.append(f"V3 formula gives {got:.4f}, gold is {gold['value']} (tol {tol})")
        except Exception as e:  # noqa: BLE001 - report, don't crash the worksheet
            probs.append(f"V3 formula could not be evaluated: {e}")

    # V4 lookup: the gold number is printed in at least one evidence quote
    if gold.get("value") is not None and not q.get("inputs"):
        if not any(number_in_quote(gold["value"], e["quote"]) for e in q.get("evidence", [])):
            probs.append(f"V4 gold {gold['value']} not found in any evidence quote")

    # V5 removed evidence: every document the source question cites is removed
    p = q.get("perturbation")
    if p:
        src = by_id.get(p["source_id"])
        if src is None:
            probs.append(f"V5 source question {p['source_id']} not found")
        else:
            src_docs = {e["doc_id"] for e in src.get("evidence", [])} | \
                       {i["evidence"]["doc_id"] for i in src.get("inputs", [])}
            missing = sorted(src_docs - set(p["removed_doc_ids"]))
            probs += [f"V5 source cites {d}, which is not removed" for d in missing]

    # V6 nothing to check against
    if q["expected_behavior"] != "abstain" and not docs:
        probs.append("V6 no evidence quotes")
    return probs


# --- what a human must confirm, by question kind --------------------------------------

def checklist(q: dict) -> list[str]:
    common = ["The question has one reasonable reading: period, bank, basis (reported vs managed) are unambiguous."]
    if q["expected_behavior"] == "abstain":
        reason = (q.get("gold") or {}).get("abstain_reason")
        if reason == "removed_evidence":
            return common + [
                "With the listed documents removed, no remaining document answers it. Check prior-quarter columns in the other quarter's filings.",
                "The source question it was made from is itself correct (verify that one first).",
            ]
        return common + [
            "Search the bank's filings in the corpus: the figure is genuinely not disclosed (not just under another name).",
        ]
    if q["expected_behavior"] == "correct_premise":
        return common + [
            "The false claim really is false, per the quoted figures.",
            "Every number in the gold text matches the filing.",
            "Each rubric item is fair: a correct answer would satisfy it.",
        ]
    items = common + ["Each quote appears word for word on the stated page, in the stated table."]
    if q.get("inputs"):
        items += ["Each input comes from the right column (quarter) and row.",
                  "The formula answers what the question asks (sign, % vs pp, which period is the base)."]
    else:
        items += ["The gold number is in the right column for the period asked (not prior period, not year-to-date)."]
    items += ["Unit and scale match the filing (millions vs billions, % vs bps)."]
    if q.get("trap"):
        items += ["The trap is real: the distractor value is actually in the document."]
    if q.get("rubric"):
        items += ["Each rubric item is fair: a correct answer would satisfy it."]
    return items


def gold_summary(q: dict) -> str:
    g = q.get("gold") or {}
    if g.get("value") is not None:
        tol = (g.get("tolerance") or {})
        return f"{g['value']} {g.get('unit') or ''} (tolerance: {tol.get('abs', tol.get('rel'))})"
    if g.get("abstain_reason"):
        return f"ABSTAIN ({g['abstain_reason']})"
    return g.get("text") or ", ".join(g.get("accepted_answers", [])) or "(see rubric)"


def worksheet(verifier: str, path: Path = QUESTIONS_PATH) -> str:
    rows = read_raw(path)
    by_id = {r["id"]: r for r in rows}
    known = manifest_doc_ids(MANIFEST_PATH)
    split = read_split()
    todo = [r for r in rows if r["created_by"] != verifier and r["status"] != "verified"]
    # Source questions before the removed-evidence versions made from them.
    todo.sort(key=lambda r: (r.get("perturbation") is not None, r["id"]))

    out = [f"# Verification worksheet: {verifier}", "",
           f"{len(todo)} questions written by someone else and not yet verified. "
           "Record each one as you finish it:", "",
           "```", f"python src/verify.py mark <id> --by {verifier} --result verified",
           f"python src/verify.py mark <id> --by {verifier} --result needs_fix --note \"what's wrong\"",
           "```", "",
           "Automatic pre-checks have been run; anything they caught is flagged. "
           "A clean pre-check only means the numbers are self-consistent, not that they're right.", ""]
    for q in todo:
        flags = prechecks(q, known, by_id)
        tag = " · HOLDOUT" if split.get(q["id"]) == "holdout" else ""
        out += ["---", "", f"## {q['id']}{tag}  ({q['task_type']}, {q['companies'][0]['ticker']})", "",
                f"**Question:** {q['question']}", "",
                f"**Gold:** {gold_summary(q)}", ""]
        if q.get("formula"):
            out += [f"**Formula:** `{q['formula']}`", ""]
        if q.get("trap"):
            out += [f"**Trap:** {q['trap']}", ""]
        ev = [("evidence", e) for e in q.get("evidence", [])] + \
             [(f"input {i['name']} = {i['value']}", i["evidence"]) for i in q.get("inputs", [])]
        if ev:
            out += ["**Where to look:**", ""]
            seen = set()
            for label, e in ev:
                key = (e["doc_id"], e["quote"])
                page = f"p. {e['printed_page']}" if e.get("printed_page") else "page not recorded"
                out.append(f"- [{label}] `{e['doc_id']}`, {page}, {e.get('section') or 'section not recorded'}"
                           + ("" if key not in seen else " (same quote as above)"))
                if key not in seen:
                    out.append(f"  > {e['quote']}")
                seen.add(key)
            out.append("")
        if q.get("perturbation"):
            p = q["perturbation"]
            out += [f"**Made from:** {p['source_id']}. **Removed:** {', '.join(p['removed_doc_ids'])}", ""]
        if q.get("rubric"):
            out += ["**Rubric:**", ""] + [f"- {r['type']}: {r['text']}" for r in q["rubric"]] + [""]
        out += ["**Pre-check:** " + ("✅ nothing caught" if not flags else "⚠️ " + "; ".join(flags)), "",
                "**Confirm:**", ""] + [f"- [ ] {c}" for c in checklist(q)] + [""]
    return "\n".join(out)


# --- recording results ------------------------------------------------------------------

def mark(qid: str, verifier: str, result: str, note: str = "",
         path: Path = QUESTIONS_PATH, log_path: Path = LOG_PATH,
         today: dt.date | None = None) -> dict:
    rows = read_raw(path)
    idx = next((i for i, r in enumerate(rows) if r["id"] == qid), None)
    if idx is None:
        raise SystemExit(f"No question with id {qid}")
    q = dict(rows[idx])
    if q["created_by"] == verifier:
        raise SystemExit(f"{qid} was written by {verifier}; it must be verified by someone else.")
    if result == "needs_fix" and not note:
        raise SystemExit("needs_fix requires --note saying what's wrong.")
    q["status"] = result
    q["verified_by"] = verifier if result == "verified" else None
    Question.model_validate(q)          # refuse to write an invalid record
    rows[idx] = q
    write_raw(rows, path)

    new_log = not log_path.exists()
    with log_path.open("a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=LOG_FIELDS)
        if new_log:
            w.writeheader()
        w.writerow({"date": (today or dt.date.today()).isoformat(), "id": qid,
                    "verifier": verifier, "result": result, "note": note})
    return q


def status_report() -> str:
    rows = read_raw()
    lines = []
    for author in sorted({r["created_by"] for r in rows}):
        mine = [r for r in rows if r["created_by"] == author]
        done = sum(r["status"] == "verified" for r in mine)
        fix = [r["id"] for r in mine if r["status"] == "needs_fix"]
        lines.append(f"{author}'s questions: {done}/{len(mine)} verified"
                     + (f"; needs fix: {', '.join(fix)}" if fix else ""))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("worksheet")
    w.add_argument("--by", required=True)
    w.add_argument("--out", help="write to this file instead of printing")
    m = sub.add_parser("mark")
    m.add_argument("id")
    m.add_argument("--by", required=True)
    m.add_argument("--result", required=True, choices=["verified", "needs_fix"])
    m.add_argument("--note", default="")
    sub.add_parser("status")
    a = ap.parse_args(argv)

    if a.cmd == "worksheet":
        text = worksheet(a.by)
        if a.out:
            Path(a.out).write_text(text, encoding="utf-8")
            print(f"Wrote {a.out}")
        else:
            print(text)
    elif a.cmd == "mark":
        mark(a.id, a.by, a.result, a.note)
        print(f"{a.id}: {a.result}")
        print(status_report())
    else:
        print(status_report())


if __name__ == "__main__":
    main()
