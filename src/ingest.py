"""Download SEC EDGAR filings (HTML) for the CYTA benchmark corpus.

Two steps, run separately so a person checks the list in between:

    python src/ingest.py discover   # writes data/manifest_candidates.csv
    # review it, keep the rows you want, save as data/manifest.csv
    python src/ingest.py download   # fetches each manifest row into data/raw/

What is collected, per bank and quarter (same document set as the WCTQ corpus):
  - the 10-Q (main document)
  - every EX-99.x exhibit of the earnings 8-K (Item 2.02): release, supplement, deck
  - every EX-99.x exhibit of an Item 7.01 8-K filed the SAME DAY as the earnings
    8-K (JPM and PNC file their slide decks this way)

Each exhibit gets a role (release / supplement / deck) from EXHIBIT_ROLES, which
copies the WCTQ team's hand-checked bank_exhibit_map.csv. Anything not in that
table is labelled "unknown" and must be checked by hand before it goes in the
manifest.

Never run this during model runs. The corpus is downloaded once and versioned.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

# --- Settings -----------------------------------------------------------------

BANKS = {  # ticker -> CIK (SEC's permanent company ID)
    "JPM": 19617,
    "WFC": 72971,
    "BAC": 70858,
    "PNC": 713676,
    "KEY": 91576,
    "RF": 1281761,
    "MTB": 36270,
    # Added 13 Nov 2026 (corpus v2); exhibit roles mapped 19 Nov (see EXHIBIT_ROLES).
    "C": 831001,       # Citigroup
    "GS": 886982,      # Goldman Sachs
    "MS": 895421,      # Morgan Stanley
    "HBAN": 49196,     # Huntington Bancshares
    "SCHW": 316709,    # Charles Schwab
}

QUARTER_ENDS = [date(2026, 6, 30), date(2026, 9, 30)]

# An earnings 8-K counts for a quarter if filed within this many days after
# the quarter ends. Banks report 2-4 weeks after quarter end.
EARNINGS_WINDOW_DAYS = 45

# Which exhibit is which document, by bank. Copied from the WCTQ team's
# reference/bank_exhibit_map.csv (hand-checked over 10 quarters).
# Key: (ticker, kind, exhibit). kind is "earnings" (Item 2.02 8-K) or
# "regfd" (Item 7.01 8-K filed the same day).
EXHIBIT_ROLES = {
    ("JPM", "earnings", "EX-99.1"): "release",
    ("JPM", "earnings", "EX-99.2"): "supplement",
    ("JPM", "regfd", "EX-99"): "deck",
    ("WFC", "earnings", "EX-99.1"): "release",
    ("WFC", "earnings", "EX-99.2"): "supplement",
    ("WFC", "earnings", "EX-99.3"): "deck",
    ("BAC", "earnings", "EX-99.1"): "release",
    ("BAC", "earnings", "EX-99.2"): "deck",        # reverse of the usual order
    ("BAC", "earnings", "EX-99.3"): "supplement",
    ("PNC", "earnings", "EX-99.1"): "release",
    ("PNC", "earnings", "EX-99.2"): "supplement",
    ("PNC", "regfd", "EX-99.1"): "deck",           # NOT the release: separate 8-K
    ("KEY", "earnings", "EX-99.1"): "release",
    ("KEY", "earnings", "EX-99.2"): "deck",        # reverse of the usual order
    ("KEY", "earnings", "EX-99.3"): "supplement",
    ("RF", "earnings", "EX-99.1"): "release",
    ("RF", "earnings", "EX-99.2"): "supplement",
    ("RF", "earnings", "EX-99.3"): "deck",
    ("MTB", "earnings", "EX-99.1"): "release",
    ("MTB", "earnings", "EX-99.2"): "deck",        # MTB files no supplement
    # Corpus v2 (19 Nov 2026), checked by hand from the downloaded exhibits:
    ("C", "earnings", "EX-99.1"): "release",
    ("C", "earnings", "EX-99.2"): "supplement",    # Quarterly Financial Data Supplement
    # C EX-99.3 is a list of registered securities, not earnings content: left out
    ("GS", "earnings", "EX-99.1"): "release",      # release incl. financial tables
    ("GS", "earnings", "EX-99.2"): "deck",         # earnings presentation; GS files no supplement
    ("MS", "earnings", "EX-99.1"): "release",
    ("MS", "earnings", "EX-99.2"): "supplement",   # MS files no deck in the 8-K
    ("HBAN", "earnings", "EX-99.1"): "release",
    ("HBAN", "earnings", "EX-99.2"): "supplement", # HBAN files no deck in the 8-K
    ("SCHW", "earnings", "EX-99.1"): "release",    # Schwab files only the release
}

# SEC allows at most 10 requests/second. We stay at 5 to leave a margin.
MIN_SECONDS_BETWEEN_REQUESTS = 0.2

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"  # gitignored: large, rebuildable from the manifest
CANDIDATES_PATH = DATA_DIR / "manifest_candidates.csv"
MANIFEST_PATH = DATA_DIR / "manifest.csv"  # committed: the reviewed list

LOCK_PATH = DATA_DIR / "corpus_lock.csv"   # committed: SHA-256 of every corpus file
LOCK_COLUMNS = ["doc_id", "content_sha256", "raw_sha256", "bytes", "wctq_doc_id"]

MANIFEST_COLUMNS = [
    "doc_id", "ticker", "cik", "form", "period_end", "kind", "exhibit", "role",
    "accession", "filed", "report_date", "items", "url", "wctq_doc_id",
]


# --- HTTP client ----------------------------------------------------------------

class SecClient:
    """Polite HTTP client for SEC: required User-Agent, rate limit, retries."""

    def __init__(self, user_agent: str):
        self.session = requests.Session()
        # SEC blocks requests without a descriptive User-Agent with contact info.
        self.session.headers.update(
            {"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"}
        )
        self._last_request = 0.0

    def get(self, url: str, max_tries: int = 5) -> requests.Response:
        for attempt in range(1, max_tries + 1):
            wait = MIN_SECONDS_BETWEEN_REQUESTS - (time.monotonic() - self._last_request)
            if wait > 0:
                time.sleep(wait)
            self._last_request = time.monotonic()
            try:
                resp = self.session.get(url, timeout=30)
            except (requests.ConnectionError, requests.Timeout):
                resp = None
            if resp is not None and resp.status_code == 200:
                return resp
            if resp is not None and resp.status_code not in (429, 500, 502, 503, 504):
                resp.raise_for_status()  # 403/404 etc.: retrying won't help
            time.sleep(2 ** attempt)  # 2, 4, 8, 16 s
        raise RuntimeError(f"Gave up after {max_tries} tries: {url}")


# --- Pure helpers (no network; covered by tests) ----------------------------------

def accession_nodash(accession: str) -> str:
    """'0001628280-26-054343' -> '000162828026054343' (format used in URLs)."""
    return accession.replace("-", "")


def filing_folder_url(cik: int | str, accession: str) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession_nodash(accession)}"


def period_label(quarter_end: date) -> str:
    """date(2026, 6, 30) -> '2026Q2'."""
    return f"{quarter_end.year}Q{(quarter_end.month - 1) // 3 + 1}"


def make_doc_id(ticker: str, form: str, quarter_end: date, exhibit: str = "",
                regfd: bool = False) -> str:
    """Readable, stable ID.

    'JPM-10Q-2026Q2', 'JPM-8K-2026Q3-EX991', and for exhibits of the same-day
    Item 7.01 8-K a '-FD' suffix: 'JPM-8K-2026Q3-EX99-FD'. Without the suffix,
    PNC's deck (EX-99.1 of the 7.01 8-K) would get the same ID as its release.
    """
    parts = [ticker, form.replace("-", ""), period_label(quarter_end)]
    if exhibit:
        parts.append(exhibit.replace("-", "").replace(".", ""))
    if regfd:
        parts.append("FD")
    return "-".join(parts)


def wctq_doc_id(ticker: str, form: str, report_date: str, filed: str,
                accession: str, doc_type: str) -> str:
    """The WCTQ team's doc_id for the same file (their 03_edgar_download.py),
    kept as a crosswalk column so citations can be matched across teams."""
    period = report_date or filed
    return f"{ticker}_{form.replace('/', '')}_{period}_{accession}_{doc_type}"


def exhibit_role(ticker: str, kind: str, exhibit: str) -> str:
    return EXHIBIT_ROLES.get((ticker, kind, exhibit), "unknown")


def quarter_for_10q(report_date: date) -> date | None:
    """A 10-Q's report date is its period end; keep it only if it's one of ours."""
    return report_date if report_date in QUARTER_ENDS else None


def quarter_for_earnings_8k(filed: date) -> date | None:
    """Assign an earnings 8-K to the quarter that ended shortly before it was filed."""
    for qe in QUARTER_ENDS:
        if qe < filed <= qe + timedelta(days=EARNINGS_WINDOW_DAYS):
            return qe
    return None


def filings_from_block(block: dict) -> list[dict]:
    """SEC stores filings as parallel lists; turn them into one dict per filing."""
    keys = {"form": "form", "filingDate": "filed", "reportDate": "report_date",
            "accessionNumber": "accession", "primaryDocument": "primary_document",
            "items": "items"}
    n = len(block["accessionNumber"])
    return [{new: block[old][i] for old, new in keys.items()} for i in range(n)]


def older_pages_needed(submissions: dict, earliest: date) -> list[str]:
    """Names of the older filing pages that reach back to `earliest`.

    'recent' holds only about the last 1,000 filings. JPM and BAC file thousands
    of prospectuses a year, so an earnings 8-K can fall off 'recent'."""
    return [page["name"] for page in submissions["filings"].get("files", [])
            if page["filingTo"] >= earliest.isoformat()]


def select_filings(filings: list[dict]) -> list[dict]:
    """Keep our 10-Qs, earnings 8-Ks, and Item 7.01 8-Ks filed the same day as
    an earnings 8-K. Adds 'kind' and 'quarter_end' to each kept filing."""
    def items(f):
        return [x.strip() for x in f["items"].split(",")]

    kept = []
    earnings_days = {}  # filing date -> quarter end
    for f in filings:
        # Exact match on "10-Q" deliberately skips amendments ("10-Q/A").
        if f["form"] == "10-Q" and f["report_date"]:
            qe = quarter_for_10q(date.fromisoformat(f["report_date"]))
            if qe:
                kept.append({**f, "kind": "10q", "quarter_end": qe})
        elif f["form"] == "8-K" and "2.02" in items(f):
            qe = quarter_for_earnings_8k(date.fromisoformat(f["filed"]))
            if qe:
                kept.append({**f, "kind": "earnings", "quarter_end": qe})
                earnings_days[f["filed"]] = qe
    for f in filings:
        if (f["form"] == "8-K" and "7.01" in items(f) and "2.02" not in items(f)
                and f["filed"] in earnings_days):
            kept.append({**f, "kind": "regfd", "quarter_end": earnings_days[f["filed"]]})
    # Same filing listed twice (recent + older page overlap): keep one
    unique = {f["accession"]: f for f in kept}
    return list(unique.values())


def list_exhibits(index_html: str) -> list[tuple[str, str]]:
    """Every EX-99* HTML document in a filing's -index.htm page.
    Returns (document_type, url) pairs, in the order the filing lists them."""
    soup = BeautifulSoup(index_html, "html.parser")
    out = []
    for table in soup.find_all("table", class_="tableFile"):
        for tr in table.find_all("tr"):
            cells = tr.find_all("td")
            if len(cells) < 4:
                continue  # header row uses <th>
            link = cells[2].find("a")
            doc_type = cells[3].get_text(strip=True)
            if not (link and link.get("href") and doc_type.startswith("EX-99")):
                continue
            href = link["href"].replace("/ix?doc=", "")  # strip inline-XBRL viewer
            if href.lower().endswith((".htm", ".html")):
                out.append((doc_type, "https://www.sec.gov" + href))
    return out


def manifest_row(ticker: str, cik: int, filing: dict, exhibit: str = "",
                 url: str = "") -> dict:
    """One manifest row for a 10-Q (no exhibit) or one exhibit of an 8-K."""
    qe = filing["quarter_end"]
    kind = filing["kind"]
    if kind == "10q":
        url = f"{filing_folder_url(cik, filing['accession'])}/{filing['primary_document']}"
        role, doc_type = "10q", filing["form"]
    else:
        role, doc_type = exhibit_role(ticker, kind, exhibit), exhibit
    return {
        "doc_id": make_doc_id(ticker, filing["form"], qe, exhibit, regfd=(kind == "regfd")),
        "ticker": ticker, "cik": cik, "form": filing["form"],
        "period_end": qe.isoformat(), "kind": kind, "exhibit": exhibit, "role": role,
        "accession": filing["accession"], "filed": filing["filed"],
        "report_date": filing["report_date"], "items": filing["items"], "url": url,
        "wctq_doc_id": wctq_doc_id(ticker, filing["form"], filing["report_date"],
                                   filing["filed"], filing["accession"], doc_type),
    }


def coverage(rows: list[dict]) -> dict[tuple[str, str], set[str]]:
    """(ticker, quarter) -> roles found, for the summary printed after discover."""
    out: dict[tuple[str, str], set[str]] = {}
    for r in rows:
        q = period_label(date.fromisoformat(r["period_end"]))
        out.setdefault((r["ticker"], q), set()).add(r["role"])
    return out


def duplicate_ids(rows: list[dict]) -> list[str]:
    ids = [r["doc_id"] for r in rows]
    return sorted({d for d in ids if ids.count(d) > 1})


def title_snippet(html: bytes, n: int = 120) -> str:
    """First words of a document, so a person can confirm its role at a glance."""
    text = BeautifulSoup(html[:300_000], "html.parser").get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text)[:n]


# --- Commands -----------------------------------------------------------------

def make_client(user_agent: str | None = None) -> SecClient:
    """Build a client from an explicit User-Agent or the SEC_USER_AGENT env var."""
    user_agent = user_agent or os.environ.get("SEC_USER_AGENT")
    if not user_agent:
        raise ValueError('Set SEC_USER_AGENT, e.g. "Fordham CYTA your.name@fordham.edu"')
    return SecClient(user_agent)


def discover(client: SecClient) -> list[dict]:
    """Find candidate documents, write them to CANDIDATES_PATH, and return them."""
    all_rows = []
    earliest = min(QUARTER_ENDS)
    for ticker, cik in BANKS.items():
        subs = client.get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json").json()
        filings = filings_from_block(subs["filings"]["recent"])
        for name in older_pages_needed(subs, earliest):
            older = client.get(f"https://data.sec.gov/submissions/{name}").json()
            filings += filings_from_block(older)

        for f in sorted(select_filings(filings), key=lambda f: (f["filed"], f["accession"])):
            if f["kind"] == "10q":
                all_rows.append(manifest_row(ticker, cik, f))
                continue
            index_url = f"{filing_folder_url(cik, f['accession'])}/{f['accession']}-index.htm"
            exhibits = list_exhibits(client.get(index_url).text)
            if not exhibits:
                print(f"  {ticker} {f['accession']} ({f['kind']}): no EX-99 exhibits")
            for exhibit, url in exhibits:
                all_rows.append(manifest_row(ticker, cik, f, exhibit, url))
        print(f"{ticker}: {sum(r['ticker'] == ticker for r in all_rows)} documents")

    print("\nCoverage (roles found per bank and quarter):")
    cov = coverage(all_rows)
    for ticker in BANKS:
        for qe in QUARTER_ENDS:
            q = period_label(qe)
            roles = cov.get((ticker, q), set())
            want = {"10q", "release", "supplement", "deck"}
            missing = sorted(want - roles)
            print(f"  {ticker:4s} {q}: {', '.join(sorted(roles)) or 'nothing yet'}"
                  + (f"   missing: {', '.join(missing)}" if missing else ""))

    unknown = [r["doc_id"] for r in all_rows if r["role"] == "unknown"]
    if unknown:
        print(f"\nCHECK BY HAND (role unknown): {', '.join(unknown)}")
    for dup in duplicate_ids(all_rows):
        print(f"WARNING: {dup} matched more than one document. Keep only the right one.")

    DATA_DIR.mkdir(exist_ok=True)
    with CANDIDATES_PATH.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=MANIFEST_COLUMNS)
        writer.writeheader()
        writer.writerows(sorted(all_rows, key=lambda r: r["doc_id"]))
    print(f"\nWrote {len(all_rows)} rows to {CANDIDATES_PATH}.")
    print(f"Review them, then save the rows to keep as {MANIFEST_PATH}.")
    return all_rows


def download(client: SecClient) -> list[dict]:
    """Download every manifest row into RAW_DIR. Returns one metadata dict per file."""
    if not MANIFEST_PATH.exists():
        raise FileNotFoundError(
            f"{MANIFEST_PATH} not found. Run discover, review, and save it first.")
    with MANIFEST_PATH.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise ValueError(f"{MANIFEST_PATH} has no rows.")
    if "url" not in rows[0]:
        raise ValueError(f"{MANIFEST_PATH} is in the old format (no url column). "
                         "Run discover again and save the new candidates as the manifest.")
    dups = duplicate_ids(rows)
    if dups:
        raise ValueError(f"Duplicate doc_ids in manifest: {', '.join(dups)}")
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    results = []
    for row in rows:
        html_path = RAW_DIR / f"{row['doc_id']}.htm"
        meta_path = RAW_DIR / f"{row['doc_id']}.json"
        if html_path.exists() and meta_path.exists():
            print(f"skip  {row['doc_id']} (already downloaded)")
            results.append(json.loads(meta_path.read_text(encoding="utf-8")))
            continue
        content = client.get(row["url"]).content
        html_path.write_bytes(content)  # raw bytes, so the hash matches SEC's file
        meta = {
            **row,
            "bytes": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
            "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "title": title_snippet(content),
        }
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        print(f"saved {row['doc_id']:24s} {row['role']:10s} {len(content) / 1e6:5.1f} MB  "
              f"| {meta['title'][:70]}")
        results.append(meta)
    return results


# SEC's servers append a bot-protection script with a RANDOM path to every file
# they serve, just before </body>, e.g.
#   <script type="text/javascript"  src="/4k06Qn/dnFL/JpI/..."></script></body>
# So two downloads of the same filing never have the same raw hash. Git on
# Windows can also turn LF line endings into CRLF. The content hash ignores both.
SEC_INJECTED_SCRIPT = re.compile(
    rb'<script type="text/javascript"\s+src="/[A-Za-z0-9/_\-]+"></script>(?=\s*</body>)',
    re.IGNORECASE)


def canonical_bytes(raw: bytes) -> bytes:
    """The filing as the company filed it: LF line endings, SEC's script removed."""
    return SEC_INJECTED_SCRIPT.sub(b"", raw.replace(b"\r\n", b"\n"))


def build_lock(manifest_rows: list[dict], raw_dir: Path) -> list[dict]:
    """Hash every manifest document as it is on disk now.

    content_sha256: hash of the canonical bytes. Identical across downloads,
                    machines and teams. This is what verify compares.
    raw_sha256:     hash of this particular download, for the record.
    """
    lock_rows = []
    for row in manifest_rows:
        path = raw_dir / f"{row['doc_id']}.htm"
        if not path.exists():
            raise FileNotFoundError(f"{path} missing. Run download first.")
        raw = path.read_bytes()
        lock_rows.append({
            "doc_id": row["doc_id"],
            "content_sha256": hashlib.sha256(canonical_bytes(raw)).hexdigest(),
            "raw_sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw),
            "wctq_doc_id": row["wctq_doc_id"],
        })
    return sorted(lock_rows, key=lambda r: r["doc_id"])


def compare_lock(locked: list[dict], current: list[dict]) -> list[str]:
    """Differences between the committed lock and the files on disk (content hash)."""
    old = {r["doc_id"]: r["content_sha256"] for r in locked}
    new = {r["doc_id"]: r["content_sha256"] for r in current}
    problems = [f"CHANGED  {d}" for d in sorted(old.keys() & new.keys()) if old[d] != new[d]]
    problems += [f"MISSING  {d} (in lock, not in manifest)" for d in sorted(old.keys() - new.keys())]
    problems += [f"UNLOCKED {d} (in manifest, not in lock)" for d in sorted(new.keys() - old.keys())]
    return problems


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def lock() -> None:
    """Write data/corpus_lock.csv: the committed fingerprint of every corpus file."""
    rows = build_lock(read_csv(MANIFEST_PATH), RAW_DIR)
    with LOCK_PATH.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=LOCK_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Locked {len(rows)} documents -> {LOCK_PATH}. Commit this file.")


def verify() -> None:
    """Re-hash the files on disk and compare with the committed lock."""
    if not LOCK_PATH.exists():
        raise FileNotFoundError(f"{LOCK_PATH} not found. Run lock first.")
    problems = compare_lock(read_csv(LOCK_PATH), build_lock(read_csv(MANIFEST_PATH), RAW_DIR))
    if problems:
        print("\n".join(problems))
        sys.exit(f"Corpus does NOT match the lock ({len(problems)} problems).")
    print(f"OK: all {len(read_csv(LOCK_PATH))} documents match the lock.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["discover", "download", "lock", "verify"])
    args = parser.parse_args()
    try:
        if args.command == "lock":
            lock()
        elif args.command == "verify":
            verify()
        else:
            client = make_client()
            discover(client) if args.command == "discover" else download(client)
    except (ValueError, FileNotFoundError) as err:
        sys.exit(str(err))


if __name__ == "__main__":
    main()