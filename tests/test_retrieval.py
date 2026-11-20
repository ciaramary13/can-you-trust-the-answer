"""Tests for src/chunker.py, src/search.py (BM25 parts) and src/recall.py.
Offline and fast: no filings, no embedding model."""

import pytest

from chunker import (Chunk, chunk_blocks, header_rows, parse_blocks, quarter_label,
                     running_key, split_sentences, table_parts)
from recall import (answer_at_k, coverage_at_k, filter_quarters, first_hit_rank, gold_quotes, load_split,
                    printed_number, quarters_of, recall_at_k, select_split)
from scoring import normalize
from search import Index, context_header, index_text, rrf, tokenize

FILING = b"""<html><head><title>x</title></head><body>
<ix:header><div>hidden xbrl 0000019617 FALSE</div></ix:header>
<div style="display:none">hidden</div>
<div>Net interest income</div>
<div>Net interest income was $27.0 billion, up 6%.</div>
<table>
  <tr><td></td><td>3Q26</td><td></td><td>2Q26</td></tr>
  <tr><td>Net interest income</td><td>$</td><td>27,036</td><td>25,511</td></tr>
  <tr><td>Adjusted efficiency ratio<sup>(1)</sup></td><td>55.8</td><td>56.9</td></tr>
</table>
<script type="text/javascript" src="/4k06Qn/dnFL"></script>
</body></html>"""


def chunks_of(html=FILING):
    return chunk_blocks(parse_blocks(html), "JPM-8K-2026Q3-EX992", "JPM", "2026Q3", "supplement")


# --- parsing ---------------------------------------------------------------------

def test_parse_drops_xbrl_header_hidden_text_and_scripts():
    text = " ".join(str(c) for _, c in parse_blocks(FILING))
    assert "hidden" not in text and "0000019617" not in text and "4k06Qn" not in text


def test_table_cells_joined_and_empty_cells_dropped():
    tables = [c for k, c in parse_blocks(FILING) if k == "table"]
    assert tables[0][1] == ["Net interest income", "$", "27,036", "25,511"]


def test_tag_boundaries_become_spaces_like_the_citation_scorer():
    # 'ratio<sup>(1)</sup>' must read 'ratio (1)', as html_to_text does
    table = [c for k, c in parse_blocks(FILING) if k == "table"][0]
    assert table[2][0] == "Adjusted efficiency ratio (1)"


# --- chunking --------------------------------------------------------------------

def test_gold_style_quote_matches_a_table_chunk():
    chunk = [c for c in chunks_of() if c.is_table][0]
    assert normalize("Net interest income $ 27,036 25,511") in normalize(chunk.text)


def test_heading_sets_section_and_stays_with_its_text():
    prose = [c for c in chunks_of() if not c.is_table][0]
    assert prose.section == "Net interest income"
    assert prose.text.startswith("Net interest income\nNet interest income was")


def test_chunk_ids_are_doc_id_plus_running_number():
    assert [c.chunk_id for c in chunks_of()] == ["JPM-8K-2026Q3-EX992#0000", "JPM-8K-2026Q3-EX992#0001"]


def test_long_table_split_between_rows_with_header_repeated():
    rows = [["3Q26", "2Q26"]] + [[f"Line item {i}", f"{i},000", f"{i},100"] for i in range(200)]
    parts = table_parts(rows, limit=500)
    assert len(parts) > 1
    for part in parts:
        lines = part.split("\n")
        assert lines[0] == "3Q26 | 2Q26"                    # header repeated in every part
        assert len(part) <= 500 + 40
    body = [l for p in parts for l in p.split("\n")[1:]]
    assert body == [f"Line item {i} | {i},000 | {i},100" for i in range(200)]   # every row once, whole


def test_header_rows_stop_at_first_data_row():
    rows = [["Quarter ended"], ["3Q26", "2Q26"], ["Net income", "15,305", "21,155"]]
    assert header_rows(rows) == 2


def test_split_sentences_and_overlong_sentence_fallback():
    text = "First sentence here. " * 200
    pieces = split_sentences(text, limit=300)
    assert all(len(p) <= 300 for p in pieces) and " ".join(pieces) == text.strip()
    boilerplate = "word " * 1000                            # one 5,000-char "sentence"
    assert all(len(p) <= 300 for p in split_sentences(boilerplate, limit=300))


def test_running_headers_and_page_numbers_are_dropped():
    blocks = [("para", "Wells Fargo & Company | 5")] + \
             [("table", [["Wells Fargo & Company", str(n)]]) for n in range(6, 12)] + \
             [("para", "Net interest income was $12.5 billion.")]
    chunks = chunk_blocks(blocks, "WFC-10Q-2026Q2", "WFC", "2026Q2", "10q")
    assert [c.text for c in chunks] == ["Net interest income was $12.5 billion."]
    assert running_key("Wells Fargo & Company | 37") == "Wells Fargo & Company | #"


def test_quarter_label():
    assert quarter_label("2026-09-30") == "2026Q3" and quarter_label("2026-06-30") == "2026Q2"


# --- search (BM25 only) -----------------------------------------------------------

def make_chunk(i, ticker, quarter, text, doc_type="supplement"):
    return Chunk(f"{ticker}-8K-{quarter}-EX992#{i:04d}", f"{ticker}-8K-{quarter}-EX992",
                 ticker, quarter, doc_type, "", True, text)


CORPUS = [
    make_chunk(0, "JPM", "2026Q3", "Net interest income | 27,036 | 25,511"),
    make_chunk(1, "JPM", "2026Q2", "Net interest income | 25,511 | 25,366"),
    make_chunk(2, "WFC", "2026Q3", "Net interest income | 12,517 | 12,317"),
    make_chunk(3, "WFC", "2026Q3", "Noninterest expense | 13,709 | 13,520"),
] + [  # unrelated chunks, so common words get realistic (low) BM25 weight
    make_chunk(10 + i, "PNC", "2026Q2", text) for i, text in enumerate([
        "Allowance for credit losses | 5,123", "Total deposits | 421,000",
        "Common equity Tier 1 ratio | 10.6", "Provision for credit losses | 191",
        "Book value per share | 125.01", "Efficiency ratio | 61.2"])
]


def test_tokenize_normalises_numbers_like_citations():
    assert tokenize("Net interest income was $27,036 million") == ["net", "interest", "income", "27036", "million"]


def test_context_header_names_bank_document_and_quarter():
    h = context_header(CORPUS[0])
    for part in ["JPMorgan Chase", "JPM", "financial supplement", "Q3 2026", "3Q26",
                 "third quarter 2026", "September 30, 2026"]:
        assert part in h
    assert index_text(CORPUS[0]).endswith(CORPUS[0].text)


def test_bm25_uses_context_to_pick_bank_and_quarter():
    index = Index(CORPUS, embed=False)
    assert index.search("Wells Fargo net interest income", k=1, method="bm25")[0].chunk.chunk_id == CORPUS[2].chunk_id
    assert index.search("JPMorgan net interest income Q3 2026", k=1, method="bm25")[0].chunk.chunk_id == CORPUS[0].chunk_id


def test_filters_and_exclusions_apply_before_ranking():
    index = Index(CORPUS, embed=False)
    hits = index.search("net interest income", k=4, method="bm25", tickers={"WFC"})
    assert {h.chunk.ticker for h in hits} == {"WFC"}
    hits = index.search("net interest income", k=4, method="bm25", tickers={"JPM"}, quarters={"2026Q2"})
    assert [h.chunk.chunk_id for h in hits] == [CORPUS[1].chunk_id]
    hits = index.search("net interest income", k=4, method="bm25", exclude_doc_ids={"JPM-8K-2026Q3-EX992"})
    assert CORPUS[0].chunk_id not in [h.chunk.chunk_id for h in hits]


def test_dense_without_embeddings_raises_clearly():
    with pytest.raises(RuntimeError):
        Index(CORPUS, embed=False).search("x", method="dense")


def test_unknown_method_rejected():
    with pytest.raises(ValueError):
        Index(CORPUS, embed=False).search("x", method="magic")


def test_rrf_rewards_agreement_between_rankings():
    scores = rrf([[1, 2, 3], [2, 1, 4]])
    assert scores[1] == scores[2] > scores[3] > 0 and set(scores) == {1, 2, 3, 4}


# --- recall metrics ----------------------------------------------------------------

def test_recall_coverage_and_first_hit():
    relevant = {"quote a": {7}, "quote b": {9}}
    ranked = [3, 7, 5, 6, 8, 9]
    assert recall_at_k(ranked, relevant, 1) == 0 and recall_at_k(ranked, relevant, 2) == 1
    assert coverage_at_k(ranked, relevant, 5) == 0.5 and coverage_at_k(ranked, relevant, 6) == 1.0
    assert first_hit_rank(ranked, relevant) == 2 and first_hit_rank([1, 2], relevant) is None


def test_gold_quotes_deduplicated_and_normalised():
    q = {"evidence": [{"doc_id": "D", "quote": "Net interest income $ 27,036"}],
         "inputs": [{"evidence": {"doc_id": "D", "quote": "Net interest income 27036"}}]}
    assert gold_quotes(q) == ["net interest income 27036"]


def test_quarters_of_question():
    q = {"periods": [{"period_end": "2026-06-30"}, {"period_end": "2026-09-30"}]}
    assert quarters_of(q) == {"2026Q2", "2026Q3"}


CORPUS_Q = {"2026Q2", "2026Q3"}


def period(end, kind):
    return {"label": "x", "period_end": end, "period_type": kind}


def test_filter_quarters_keeps_quarter_and_ytd_periods():
    q = {"periods": [period("2026-06-30", "quarter"), period("2026-09-30", "ytd")]}
    assert filter_quarters(q, CORPUS_Q) == {"2026Q2", "2026Q3"}


def test_filter_quarters_drops_filter_for_full_year_outlook():
    # wfc006 / jpm010: FY2026 maps to 2026Q4, which has no documents
    q = {"periods": [period("2026-12-31", "annual")]}
    assert filter_quarters(q, CORPUS_Q) is None


def test_filter_quarters_drops_filter_for_prior_year_end_comparative():
    # wfc010: Dec 31 2025 balance, printed in the Q2 2026 10-Q
    q = {"periods": [period("2025-12-31", "point_in_time")]}
    assert filter_quarters(q, CORPUS_Q) is None


def test_filter_quarters_drops_filter_when_any_period_is_unfilterable():
    q = {"periods": [period("2026-09-30", "quarter"), period("2026-12-31", "annual")]}
    assert filter_quarters(q, CORPUS_Q) is None


def test_filter_quarters_drops_filter_for_quarter_outside_corpus():
    q = {"periods": [period("2025-09-30", "quarter")]}
    assert filter_quarters(q, CORPUS_Q) is None


def test_quarter_filter_never_removes_gold_on_real_questions():
    """Every answerable question with a quarter filter must keep the quarter of
    each gold evidence document (doc_id ...-2026Q3...)."""
    import json, re
    from recall import QUESTIONS_PATH
    for line in QUESTIONS_PATH.read_text(encoding="utf-8").splitlines():
        q = json.loads(line)
        if q["expected_behavior"] == "abstain":
            continue
        fq = filter_quarters(q, CORPUS_Q)
        if fq is None:
            continue
        docs = [e["doc_id"] for e in q["evidence"]] + [i["evidence"]["doc_id"] for i in q.get("inputs", [])]
        doc_q = {f"2026Q{m}" for d in docs for m in re.findall(r"2026Q(\d)", d)}
        assert doc_q & fq, f"{q['id']}: filter {fq} excludes all gold documents {sorted(doc_q)}"


def test_answer_at_k_matches_whole_printed_number_only():
    texts = [normalize("Net interest income 27,036"), normalize("Other 127,0365")]
    assert answer_at_k([0], texts, "27036", 1) == 1
    assert answer_at_k([1], texts, "27036", 1) == 0
    eps = {"task_type": "extraction", "gold": {"value": 2.0, "unit": "usd_per_share"}}
    assert printed_number(eps) == "2.00"
    calc = {"task_type": "calculation", "gold": {"value": -3.8, "unit": "bps"}}
    assert printed_number(calc) is None


def test_recall_scores_tune_only_by_default_and_never_mixes_sides():
    split = load_split()
    qs = [{"id": i} for i in split]
    tune, hold = select_split(qs, split, "tune"), select_split(qs, split, "holdout")
    assert {q["id"] for q in tune}.isdisjoint({q["id"] for q in hold})
    assert len(tune) + len(hold) == len(split) and len(hold) == round(0.2 * len(split))   # spec H2


def test_unassigned_question_cannot_be_scored():
    with pytest.raises(ValueError, match="re-run src/split.py"):
        select_split([{"id": "new999"}], load_split(), "tune")
