"""Tests for src/scoring.py, section 4 (citation validity, C1-C5).
Test names start with the spec rule they pin down."""

import json
from pathlib import Path

import pytest

from output_schema import parse_model_output
from scoring import (MIN_QUOTE_CHARS, check_citation, html_to_text, normalize,
                     score_citations)

ROOT = Path(__file__).resolve().parents[1]

# A tiny corpus: one document, the way html_to_text + normalize would store it.
HTML = """<html><head><title>x</title></head><body>
<script type="text/javascript" src="/injected-by-sec.js"></script>
<p>Net interest margin increased 2&#160;basis points to 3.68&nbsp;percent.</p>
<table><tr><td>Net interest income</td><td>$</td><td>12,517</td><td>|</td><td>12,317</td></tr>
<tr><td>Net income &#8211; adjusted</td><td>(1,234)</td></tr></table></body></html>"""
DOCS = {"WFC-8K-2026Q3-EX991": normalize(html_to_text(HTML))}


def cite(quote, doc_id="WFC-8K-2026Q3-EX991"):
    return check_citation(doc_id, quote, DOCS)


# --- C1: quote must appear in the document after normalisation ------------------

def test_C1_exact_quote_is_valid():
    assert cite("Net interest margin increased 2 basis points")["valid"]


def test_C1_table_row_reads_cell_by_cell():
    assert cite("Net interest income 12,517 12,317")["valid"]


def test_C1_dollar_signs_commas_pipes_and_case_are_ignored():
    assert cite("net interest income | $12517 | 12,317")["valid"]


def test_C1_dash_variants_and_nbsp_match():
    assert cite("Net income - adjusted (1,234)")["valid"]           # en dash in the source
    assert cite("increased 2 basis points to 3.68 percent")["valid"]  # &#160; / &nbsp;


def test_C1_paraphrase_is_invalid():
    r = cite("Net interest income ... 12,517 12,317")              # inserted '...'
    assert not r["valid"] and r["reason"] == "quote_not_found"


def test_C1_injected_script_is_not_document_text():
    assert "injected-by-sec" not in DOCS["WFC-8K-2026Q3-EX991"]


# --- C2: minimum length ----------------------------------------------------------

def test_C2_short_quote_is_invalid_even_if_present():
    r = cite("12,517 12,317")
    assert len(normalize("12,517 12,317")) < MIN_QUOTE_CHARS
    assert not r["valid"] and r["reason"] == "quote_too_short"


# --- C3: doc_id must exist -------------------------------------------------------

def test_C3_unknown_doc_id_is_invalid():
    r = cite("Net interest income 12,517 12,317", doc_id="WFC-8K-2026Q3-EX999")
    assert not r["valid"] and r["reason"] == "unknown_doc_id"


# --- C4: per-answer counts -------------------------------------------------------

GOOD = {"doc_id": "WFC-8K-2026Q3-EX991", "quote": "Net interest income 12,517 12,317"}
BAD = {"doc_id": "WFC-8K-2026Q3-EX991", "quote": "Net interest income was about 12.5 billion"}


def test_C4_all_valid_is_fully_valid():
    s = score_citations([GOOD], False, DOCS)
    assert (s["n_citations"], s["n_valid"], s["fully_valid"]) == (1, 1, True)


def test_C4_one_bad_citation_breaks_fully_valid():
    s = score_citations([GOOD, BAD], False, DOCS)
    assert (s["n_citations"], s["n_valid"], s["fully_valid"]) == (2, 1, False)


def test_C4_zero_citations_is_not_fully_valid():
    assert score_citations([], False, DOCS)["fully_valid"] is False


# --- C5: uncited answers ---------------------------------------------------------

def test_C5_answer_without_citations_is_uncited():
    assert score_citations([], insufficient_evidence=False, doc_texts=DOCS)["uncited"]


def test_C5_abstention_without_citations_is_not_uncited():
    assert not score_citations([], insufficient_evidence=True, doc_texts=DOCS)["uncited"]


# --- C6: citations to documents the model never retrieved -------------------------

def test_C6_citation_to_a_document_never_retrieved_is_invalid():
    s = score_citations([GOOD], False, DOCS, retrieved_doc_ids=[])
    assert not s["fully_valid"] and s["citations"][0]["unretrieved"]
    assert s["citations"][0]["reason"] == "unretrieved"
    s = score_citations([GOOD], False, DOCS, retrieved_doc_ids=["WFC-8K-2026Q3-EX991"])
    assert not s["citations"][0]["unretrieved"]


# --- Works on parsed model output (output_schema) --------------------------------

def test_scores_a_parsed_model_answer():
    raw = json.dumps({"answer": "12,517", "value": 12517, "unit": "USD_mn",
                      "insufficient_evidence": False, "citations": [GOOD]})
    ans = parse_model_output(raw).answer
    assert score_citations(ans.citations, ans.insufficient_evidence, DOCS)["fully_valid"]


# --- Data check: every gold evidence quote must itself pass C1/C2 ----------------

RAW = ROOT / "data" / "raw"


@pytest.mark.skipif(not RAW.exists(), reason="data/raw not downloaded")
def test_gold_evidence_quotes_pass_C1():
    from schema import load_questions
    questions = load_questions(ROOT / "data" / "questions" / "pilot_v03.jsonl")
    needed = {e.doc_id for q in questions for e in q.evidence + [i.evidence for i in q.inputs]}
    missing = sorted(d for d in needed if not (RAW / f"{d}.htm").exists())
    if missing:
        pytest.skip(f"raw docs not downloaded: {missing}")
    docs = {d: normalize(html_to_text((RAW / f"{d}.htm").read_bytes())) for d in needed}
    bad = []
    for q in questions:
        for e in q.evidence + [i.evidence for i in q.inputs]:
            r = check_citation(e.doc_id, e.quote, docs)
            if not r["valid"]:
                bad.append(f"{q.id}: {r['reason']}: {e.doc_id}: {e.quote}")
    bad = sorted(set(bad))
    assert not bad, f"{len(bad)} gold quotes fail C1/C2:\n" + "\n".join(bad)

def test_C1_zero_width_spaces_are_ignored():
    """Citi's filings put &#8203; (zero-width space) between blocks; NFKC keeps it,
    so a correct quote copied from a chunk failed to match (smoke run 9f33122e76a3, citi006)."""
    doc = normalize(html_to_text("<p>&#8203;</p><p>Services</p><p>&#8203;</p><p>Services revenues of $6.6 billion were up 15%</p>"))
    assert check_citation("C-8K-2026Q3-EX991", "Services\nServices revenues of $6.6 billion were up 15%",
                          {"C-8K-2026Q3-EX991": doc})["valid"]
