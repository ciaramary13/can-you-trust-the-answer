"""Offline tests for src/ingest.py. No network: they check the logic that
decides WHICH filings and WHICH exhibits we download, and what they're called."""

from datetime import date

import pytest

from ingest import (
    accession_nodash,
    coverage,
    duplicate_ids,
    exhibit_role,
    filings_from_block,
    list_exhibits,
    make_doc_id,
    manifest_row,
    older_pages_needed,
    quarter_for_earnings_8k,
    select_filings,
    wctq_doc_id,
    build_lock,
    canonical_bytes,
    compare_lock
)

def test_accession_nodash():
    assert accession_nodash("0001628280-26-054343") == "000162828026054343"


def test_make_doc_id_unchanged_for_existing_documents():
    # The 12 files already downloaded keep their IDs
    assert make_doc_id("JPM", "10-Q", date(2026, 6, 30)) == "JPM-10Q-2026Q2"
    assert make_doc_id("JPM", "8-K", date(2026, 9, 30), "EX-99.1") == "JPM-8K-2026Q3-EX991"


def test_make_doc_id_regfd_suffix_prevents_collision():
    # PNC: release = EX-99.1 of the earnings 8-K, deck = EX-99.1 of the 7.01 8-K
    release = make_doc_id("PNC", "8-K", date(2026, 9, 30), "EX-99.1")
    deck = make_doc_id("PNC", "8-K", date(2026, 9, 30), "EX-99.1", regfd=True)
    assert release == "PNC-8K-2026Q3-EX991"
    assert deck == "PNC-8K-2026Q3-EX991-FD"
    assert make_doc_id("JPM", "8-K", date(2026, 9, 30), "EX-99", regfd=True) == "JPM-8K-2026Q3-EX99-FD"


def test_wctq_doc_id_matches_their_format():
    # Same string as the first row of WCTQ's doc_manifest.csv
    assert wctq_doc_id("JPM", "8-K", "2026-10-13", "2026-10-13",
                       "0001628280-26-065616", "EX-99") == \
        "JPM_8-K_2026-10-13_0001628280-26-065616_EX-99"


def test_exhibit_roles():
    assert exhibit_role("BAC", "earnings", "EX-99.2") == "deck"        # reversed bank
    assert exhibit_role("BAC", "earnings", "EX-99.3") == "supplement"
    assert exhibit_role("PNC", "regfd", "EX-99.1") == "deck"
    assert exhibit_role("PNC", "earnings", "EX-99.1") == "release"
    assert exhibit_role("MTB", "earnings", "EX-99.4") == "unknown"     # never guessed


@pytest.mark.parametrize("filed, expected", [
    (date(2026, 7, 15), date(2026, 6, 30)),   # Q2 earnings season
    (date(2026, 10, 13), date(2026, 9, 30)),  # Q3 earnings season
    (date(2026, 6, 30), None),                # quarter-end day itself: too early
    (date(2026, 9, 1), None),                 # mid-quarter: not an earnings release
])
def test_quarter_for_earnings_8k(filed, expected):
    assert quarter_for_earnings_8k(filed) == expected


def block(filings):
    """Build SEC's parallel-list format from a list of dicts."""
    keys = ["form", "filingDate", "reportDate", "accessionNumber", "primaryDocument", "items"]
    return {k: [f[k] for f in filings] for k in keys}


def filing(form, filed, report="", items="", acc="0000000000-26-000001"):
    return {"form": form, "filingDate": filed, "reportDate": report,
            "accessionNumber": acc, "primaryDocument": "doc.htm", "items": items}


def test_select_filings():
    filings = filings_from_block(block([
        filing("10-Q", "2026-08-06", report="2026-06-30", acc="A1"),        # keep
        filing("10-Q/A", "2026-08-20", report="2026-06-30", acc="A2"),      # amendment: skip
        filing("10-Q", "2026-05-01", report="2026-03-31", acc="A3"),        # Q1: skip
        filing("8-K", "2026-07-15", items="2.02,9.01", acc="A4"),           # Q2 earnings: keep
        filing("8-K", "2026-07-15", items="7.01,9.01", acc="A5"),           # same-day deck: keep
        filing("8-K", "2026-09-10", items="7.01,9.01", acc="A6"),           # conference deck: skip
        filing("8-K", "2026-07-20", items="5.07", acc="A7"),                # shareholder vote: skip
        filing("8-K", "2026-10-13", items="2.02,7.01,9.01", acc="A8"),      # Q3 earnings: keep
    ]))
    kept = {f["accession"]: f["kind"] for f in select_filings(filings)}
    assert kept == {"A1": "10q", "A4": "earnings", "A5": "regfd", "A8": "earnings"}


def test_select_filings_dedupes_recent_and_older_page_overlap():
    f = filing("8-K", "2026-07-15", items="2.02", acc="A4")
    filings = filings_from_block(block([f])) + filings_from_block(block([f]))
    assert len(select_filings(filings)) == 1


def test_older_pages_needed():
    subs = {"filings": {"files": [
        {"name": "CIK0000019617-submissions-001.json", "filingTo": "2026-05-30"},
        {"name": "CIK0000019617-submissions-002.json", "filingTo": "2025-11-02"},
    ]}}
    assert older_pages_needed(subs, date(2026, 6, 30)) == []
    assert older_pages_needed(subs, date(2026, 3, 31)) == ["CIK0000019617-submissions-001.json"]


INDEX_PAGE = """
<table class="tableFile" summary="Document Format Files">
  <tr><th>Seq</th><th>Description</th><th>Document</th><th>Type</th><th>Size</th></tr>
  <tr><td>1</td><td>8-K</td>
      <td><a href="/ix?doc=/Archives/edgar/data/19617/000162828026065582/jpm-20261013.htm">jpm-20261013.htm</a></td>
      <td>8-K</td><td>40000</td></tr>
  <tr><td>2</td><td>EARNINGS RELEASE</td>
      <td><a href="/Archives/edgar/data/19617/000162828026065582/a3q26exhibit991.htm">a3q26exhibit991.htm</a></td>
      <td>EX-99.1</td><td>900000</td></tr>
  <tr><td>3</td><td>SUPPLEMENT</td>
      <td><a href="/Archives/edgar/data/19617/000162828026065582/a3q26exhibit992.htm">a3q26exhibit992.htm</a></td>
      <td>EX-99.2</td><td>2000000</td></tr>
  <tr><td>4</td><td>GRAPHIC</td>
      <td><a href="/Archives/edgar/data/19617/000162828026065582/chart.jpg">chart.jpg</a></td>
      <td>EX-99.2</td><td>5000</td></tr>
</table>
"""


def test_list_exhibits_returns_every_ex99_html_only():
    ex = list_exhibits(INDEX_PAGE)
    assert [t for t, _ in ex] == ["EX-99.1", "EX-99.2"]     # 8-K body and .jpg skipped
    assert ex[1][1] == ("https://www.sec.gov/Archives/edgar/data/19617/"
                        "000162828026065582/a3q26exhibit992.htm")


def test_list_exhibits_never_substitutes():
    # The old fallback could return 99.1 when 99.2 was asked for. Now nothing
    # is "asked for": each exhibit keeps its own number.
    page = INDEX_PAGE.replace(">EX-99.2<", ">EX-10.1<")
    assert [t for t, _ in list_exhibits(page)] == ["EX-99.1"]


def test_manifest_row_for_10q_and_exhibit():
    q2 = {"form": "10-Q", "filed": "2026-08-06", "report_date": "2026-06-30",
          "accession": "0001628280-26-054343", "primary_document": "jpm-20260630.htm",
          "items": "", "kind": "10q", "quarter_end": date(2026, 6, 30)}
    r = manifest_row("JPM", 19617, q2)
    assert r["doc_id"] == "JPM-10Q-2026Q2" and r["role"] == "10q"
    assert r["url"].endswith("/000162828026054343/jpm-20260630.htm")
    assert r["wctq_doc_id"] == "JPM_10-Q_2026-06-30_0001628280-26-054343_10-Q"

    fd = {"form": "8-K", "filed": "2026-10-13", "report_date": "2026-10-13",
          "accession": "0001628280-26-065616", "primary_document": "x.htm",
          "items": "7.01,9.01", "kind": "regfd", "quarter_end": date(2026, 9, 30)}
    r = manifest_row("JPM", 19617, fd, "EX-99", "https://www.sec.gov/x.htm")
    assert r["doc_id"] == "JPM-8K-2026Q3-EX99-FD" and r["role"] == "deck"


def test_coverage_and_duplicates():
    rows = [{"doc_id": "A", "ticker": "JPM", "period_end": "2026-09-30", "role": "release"},
            {"doc_id": "A", "ticker": "JPM", "period_end": "2026-09-30", "role": "deck"}]
    assert coverage(rows) == {("JPM", "2026Q3"): {"release", "deck"}}
    assert duplicate_ids(rows) == ["A"]

# --- corpus lock -----------------------------------------------------------------

# Two real downloads of the same SEC file differ only in this injected script
FILING = b"<html><body><p>Net interest income 27,036</p>\n%s</body></html>\n"
DOWNLOAD_1 = FILING % b'<script type="text/javascript"  src="/ZKIQkH/5jIN4S/q/Itm/RQU0NDU"></script>'
DOWNLOAD_2 = FILING % b'<script type="text/javascript"  src="/4k06Qn/dnFL/JpI/pHn/QMTtgcXU"></script>'


def test_canonical_bytes_ignores_sec_script_and_line_endings():
    assert DOWNLOAD_1 != DOWNLOAD_2
    assert canonical_bytes(DOWNLOAD_1) == canonical_bytes(DOWNLOAD_2)
    assert canonical_bytes(DOWNLOAD_1.replace(b"\n", b"\r\n")) == canonical_bytes(DOWNLOAD_2)
    assert b"Net interest income 27,036" in canonical_bytes(DOWNLOAD_1)


def test_canonical_bytes_keeps_a_real_change():
    edited = DOWNLOAD_2.replace(b"27,036", b"27,063")
    assert canonical_bytes(DOWNLOAD_1) != canonical_bytes(edited)


def test_build_lock_same_content_hash_for_two_downloads(tmp_path):
    (tmp_path / "A.htm").write_bytes(DOWNLOAD_1)
    (tmp_path / "B.htm").write_bytes(DOWNLOAD_2)
    a, b = build_lock([{"doc_id": "A", "wctq_doc_id": "W"},
                       {"doc_id": "B", "wctq_doc_id": "W"}], tmp_path)
    assert a["content_sha256"] == b["content_sha256"]
    assert a["raw_sha256"] != b["raw_sha256"]
    assert a["bytes"] == len(DOWNLOAD_1)


def test_build_lock_fails_on_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        build_lock([{"doc_id": "A", "wctq_doc_id": "W"}], tmp_path)


def test_compare_lock_reports_every_kind_of_difference():
    locked = [{"doc_id": "A", "content_sha256": "1"}, {"doc_id": "B", "content_sha256": "2"}]
    current = [{"doc_id": "A", "content_sha256": "1x"}, {"doc_id": "C", "content_sha256": "3"}]
    assert compare_lock(locked, current) == [
        "CHANGED  A", "MISSING  B (in lock, not in manifest)", "UNLOCKED C (in manifest, not in lock)"]
    assert compare_lock(locked, locked) == []