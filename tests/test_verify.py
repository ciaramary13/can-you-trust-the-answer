"""Tests for src/verify.py: automatic pre-checks (V1-V6) and recording results."""

import copy
import csv
import datetime as dt
import json

import pytest

from verify import (MANIFEST_PATH, QUESTIONS_PATH, eval_formula, mark, number_in_quote,
                    prechecks, read_raw, worksheet)
from schema import manifest_doc_ids

ROWS = read_raw()
BY_ID = {r["id"]: r for r in ROWS}
KNOWN = manifest_doc_ids(MANIFEST_PATH)


def q(qid):
    return copy.deepcopy(BY_ID[qid])


# --- the committed question file ---------------------------------------------------

def test_every_question_passes_prechecks():
    problems = {r["id"]: prechecks(r, KNOWN, BY_ID) for r in ROWS}
    assert {k: v for k, v in problems.items() if v} == {}


# --- pre-checks catch real mistakes -------------------------------------------------

def test_V1_unknown_doc_id():
    bad = q("key001")
    bad["evidence"][0]["doc_id"] = "KEY-10Q-2099Q9"
    assert any(p.startswith("V1") for p in prechecks(bad, KNOWN, BY_ID))


def test_V2_input_typo():
    bad = q("pnc003")
    bad["inputs"][0]["value"] = 198          # quote says 189
    assert any(p.startswith("V2") for p in prechecks(bad, KNOWN, BY_ID))


def test_V3_wrong_gold_for_formula():
    bad = q("mtb003")
    bad["gold"]["value"] = -5.62
    assert any(p.startswith("V3") for p in prechecks(bad, KNOWN, BY_ID))


def test_V4_gold_not_in_quote():
    bad = q("key001")
    bad["gold"]["value"] = 153098
    assert any(p.startswith("V4") for p in prechecks(bad, KNOWN, BY_ID))


def test_V5_removed_evidence_must_cover_source_docs():
    bad = q("rf001-x")
    bad["perturbation"]["removed_doc_ids"] = bad["perturbation"]["removed_doc_ids"][1:]
    src_docs = {e["doc_id"] for e in BY_ID["rf001"]["evidence"]}
    if src_docs & set(bad["perturbation"]["removed_doc_ids"]) == src_docs:
        pytest.skip("first removed doc is not one the source cites")
    assert any(p.startswith("V5") for p in prechecks(bad, KNOWN, BY_ID))


def test_number_formats():
    assert number_in_quote(153089, "Total deposits 153,089 148,713")
    assert number_in_quote(2.43, "Net interest margin 2.43 2.43 2.61")
    assert number_in_quote(1200, "noninterest expense of $1.2B to accrue")
    assert not number_in_quote(1530, "Total deposits 153,089")


def test_formula_evaluator_refuses_code():
    assert eval_formula("(a / b - 1) * 100", {"a": 775, "b": 818}) == pytest.approx(-5.257, abs=1e-3)
    with pytest.raises(ValueError):
        eval_formula("__import__('os').system('echo hi')", {})


# --- recording results ------------------------------------------------------------------

@pytest.fixture
def tmp_files(tmp_path):
    """A copy of the question file with every question back at draft, so these
    tests don't depend on how much real verification has been done."""
    qp = tmp_path / "q.jsonl"
    rows = [{**r, "status": "draft", "verified_by": None} for r in ROWS]
    qp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return qp, tmp_path / "log.csv"


def test_mark_verified_updates_record_and_log(tmp_files):
    qp, lp = tmp_files
    mark("key001", "ciara", "verified", path=qp, log_path=lp, today=dt.date(2026, 11, 6))
    rec = next(json.loads(l) for l in qp.open(encoding="utf-8") if json.loads(l)["id"] == "key001")
    assert rec["status"] == "verified" and rec["verified_by"] == "ciara"
    assert list(csv.DictReader(lp.open(encoding="utf-8", newline="")))[0]["result"] == "verified"


def test_mark_changes_only_that_line(tmp_files):
    qp, lp = tmp_files
    before = qp.read_text(encoding="utf-8").splitlines()
    mark("key001", "ciara", "verified", path=qp, log_path=lp)
    after = qp.read_text(encoding="utf-8").splitlines()
    assert sum(a != b for a, b in zip(before, after)) == 1


def test_cannot_verify_own_question(tmp_files):
    qp, lp = tmp_files
    with pytest.raises(SystemExit):
        mark("jpm004", "ciara", "verified", path=qp, log_path=lp)


def test_needs_fix_requires_a_note(tmp_files):
    qp, lp = tmp_files
    with pytest.raises(SystemExit):
        mark("key001", "ciara", "needs_fix", path=qp, log_path=lp)
    mark("key001", "ciara", "needs_fix", note="wrong column", path=qp, log_path=lp)
    rec = next(json.loads(l) for l in qp.open(encoding="utf-8") if json.loads(l)["id"] == "key001")
    assert rec["status"] == "needs_fix" and rec["verified_by"] is None


# --- worksheet ----------------------------------------------------------------------

def test_worksheet_skips_own_questions_and_puts_sources_first(tmp_files):
    qp, _ = tmp_files
    text = worksheet("ciara", path=qp)
    ids = [line.split()[1] for line in text.splitlines() if line.startswith("## ")]
    assert ids and all(BY_ID[i]["created_by"] != "ciara" for i in ids)
    assert ids.index("rf001") < ids.index("rf001-x")
