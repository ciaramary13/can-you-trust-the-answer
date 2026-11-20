"""EXPLORATORY: richer context headers for chunks ("this table is in the income
statement"), measured on TUNE questions only (spec 9b, T2/T3). Nothing here is
adopted; search.index_text() is unchanged unless a variant is chosen later.

Why: most table chunks are 15-20 rows of numbers. The current header says which
bank, document and quarter a chunk is from, and chunk.section is often just
"THIRD QUARTER 2026" or "Supplemental Information". Nothing says what KIND of
table it is, so a dense embedding of the chunk is mostly numbers.

All variants are deterministic (no LLM). They change only what is INDEXED; the
text shown to an answering model stays chunk.text.

  base      current header: bank, doc type, quarter + section + text
  stmt      base + "Statement: income statement" style label(s) + table title
  stmt_rows stmt + the table's row labels (no numbers) placed BEFORE the text,
            so they are inside the 512-token embedding window even when the
            numbers are truncated
  labels    stmt_rows, but tables are indexed WITHOUT their numbers (tests the
            dilution diagnosis: does the number soup hurt the embedding?)

    python src/chunk_context.py                 # all variants, dense + hybrid
    python src/chunk_context.py --variants base stmt --methods dense
    python src/chunk_context.py --show PNC-8K-2026Q3-EX991#0079
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import date
from pathlib import Path

import search
from chunker import Chunk, read_chunks

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = PROJECT_ROOT / "results"

# Canonical statement / table types, with the words that identify them in a table
# title, section heading or row label. Order matters only for display.
STATEMENT_TYPES: list[tuple[str, re.Pattern]] = [
    ("income statement (statement of income, earnings)", re.compile(
        r"income statement|statements? of (consolidated )?income|statements? of operations|"
        r"summary of operations|results of operations|^earnings\b|consolidated financial highlights|"
        r"financial highlights|selected (company-wide )?financial", re.I | re.M)),
    ("balance sheet (statement of condition)", re.compile(
        r"balance sheets?|statements? of (financial )?condition|period-end balances", re.I)),
    ("average balance sheet, yields and net interest margin", re.compile(
        r"average balances?|yields? and rates|net interest (margin|yield)|taxable-equivalent", re.I)),
    ("business segment results", re.compile(
        r"segment|line of business|lines of business|by business", re.I)),
    ("credit quality, allowance and charge-offs", re.compile(
        r"allowance for (credit|loan)|charge-offs?|nonperforming|nonaccrual|credit quality|"
        r"provision for credit losses|criticized|delinquen", re.I)),
    ("capital and liquidity", re.compile(
        r"capital ratios?|cet1|common equity tier 1|risk-based capital|tangible (book|common)|"
        r"liquidity coverage|leverage ratio|share repurchases?|buyback", re.I)),
    ("non-GAAP reconciliation", re.compile(
        r"non-gaap|reconciliation|as adjusted|adjusted|excluding (integration|significant)", re.I)),
    ("noninterest income and fee revenue", re.compile(r"noninterest income|fee income|fees\b", re.I)),
    ("noninterest expense", re.compile(r"noninterest expense|operating expense|efficiency ratio", re.I)),
    ("loans and deposits", re.compile(r"\bloans? (and leases|portfolio|composition)|deposits\b", re.I)),
]

_HAS_DIGIT = re.compile(r"\d")


def table_title(chunk: Chunk) -> str:
    """Leading lines of a table chunk that hold no numbers: the table's own title
    and caption rows (repeated on every part by the chunker's header rows)."""
    out = []
    for line in chunk.text.split("\n")[:4]:
        cells = [c.strip() for c in line.split("|") if c.strip()]
        if not cells or any(_HAS_DIGIT.search(c) for c in cells[1:]):
            break
        if len(cells) == 1 or not any(_HAS_DIGIT.search(c) for c in cells):
            out.append(" ".join(cells))
    return " / ".join(out)[:200]


def row_labels(chunk: Chunk, limit: int = 40) -> list[str]:
    """First cell of each data row (the line item), numbers dropped."""
    labels = []
    for line in chunk.text.split("\n"):
        first = line.split("|")[0].strip()
        if first and "|" in line and len(first) < 120 and not _HAS_DIGIT.fullmatch(first.replace(",", "")):
            labels.append(re.sub(r"\s+\(?\d\)?$", "", first))   # drop footnote markers
    return labels[:limit]


def statement_types(chunk: Chunk) -> list[str]:
    """Statement types named by the title/section; if the title names none, fall
    back to the row labels (a table of NII / noninterest income / net income rows
    is an income statement even when its title is 'Earnings')."""
    head = f"{chunk.section}\n{table_title(chunk) if chunk.is_table else chunk.text[:200]}"
    found = [name for name, pat in STATEMENT_TYPES if pat.search(head)]
    if not found and chunk.is_table:
        rows = " ".join(row_labels(chunk)).lower()
        if "net interest income" in rows and "net income" in rows:
            found.append(STATEMENT_TYPES[0][0])
        found += [name for name, pat in STATEMENT_TYPES[1:] if pat.search(rows)][:2]
    return found


def _numbers_dropped(text: str) -> str:
    return "\n".join(line.split("|")[0].strip() for line in text.split("\n"))


def make_index_text(variant: str):
    def index_text(chunk: Chunk) -> str:
        base_head = search.context_header(chunk)
        if variant == "base":
            return search.index_text(chunk)
        kinds = statement_types(chunk)
        title = table_title(chunk) if chunk.is_table else ""
        parts = [base_head]
        if kinds:
            parts.append("Statement: " + "; ".join(kinds))
        if title and title.lower() not in chunk.section.lower():
            parts.append("Table: " + title)
        if chunk.section:
            parts.append("Section: " + chunk.section)
        if variant in ("stmt_rows", "labels") and chunk.is_table:
            labels = row_labels(chunk)
            if labels:
                parts.append("Rows: " + "; ".join(labels))
        if variant == "labels" and chunk.is_table:
            return "\n".join(parts)           # numbers left out of the indexed text
        parts.append(chunk.text)
        return "\n".join(parts)
    return index_text


VARIANTS = ("base", "stmt", "stmt_rows", "labels")

# The 29 answerable tune questions fixed in docs/exploratory_chunk_context.md (split as of
# commit 50c6112). Pinned so questions added later do not change the pre-registered set.
PREREG_IDS = {
    "bac004", "bac006", "jpm001", "jpm002", "jpm004", "jpm005", "jpm007", "jpm009", "jpm010",
    "jpm017", "jpm018", "key001", "key003", "key004", "mtb001", "mtb003", "pnc001", "pnc003",
    "pnc005", "rf001", "rf002", "rf003", "wfc001", "wfc002", "wfc006", "wfc007", "wfc008",
    "wfc009", "wfc010",
}


def run(variants, methods, filters) -> list[dict]:
    import recall                              # imports search; patched per variant below
    questions = recall.select_split(
        [json.loads(l) for l in recall.QUESTIONS_PATH.read_text(encoding="utf-8").splitlines() if l.strip()],
        recall.load_split(), "tune")
    questions = [q for q in questions if q["id"] in PREREG_IDS]
    assert len(questions) == len(PREREG_IDS), "pre-registered question missing"
    chunks = read_chunks()
    original = search.index_text
    summary = []
    for v in variants:
        search.index_text = make_index_text(v) if v != "base" else original
        try:
            index = search.Index(chunks, embed=any(m in ("dense", "hybrid") for m in methods))
            rows = [r for f in filters for r in recall.evaluate(index, questions, methods, f)]
        finally:
            search.index_text = original
        for s in recall.summarize(rows):
            s["variant"] = v
            summary.append(s)
        for r in rows:
            r["variant"] = v
        _write(rows, f"chunk_context_by_question_{date.today().isoformat()}.csv", append=v != variants[0])
        print(f"{v:10s} done")
    return summary


def _write(rows, name, append=False, fields=None):
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / name
    fields = fields or ["variant", "id", "task_type", "method", "filter", "measurable", "first_hit_rank",
                        "recall@1", "recall@5", "recall@10", "recall@20", "coverage@5", "answer@5"]
    with path.open("a" if append else "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        if not append:
            w.writeheader()
        w.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--variants", nargs="+", default=list(VARIANTS), choices=VARIANTS)
    ap.add_argument("--methods", nargs="+", default=["dense", "hybrid"])
    ap.add_argument("--filters", nargs="+", default=["none", "company+quarter"])
    ap.add_argument("--show", help="print every variant's indexed text for one chunk_id")
    args = ap.parse_args()

    if args.show:
        c = next(c for c in read_chunks() if c.chunk_id == args.show)
        for v in VARIANTS:
            print(f"===== {v}\n{make_index_text(v)(c) if v != 'base' else search.index_text(c)}\n")
        return

    summary = run(args.variants, args.methods, args.filters)
    _write(summary, f"chunk_context_summary_{date.today().isoformat()}.csv",
           fields=["variant"] + [k for k in summary[0] if k != "variant"])
    print(f"\n{'variant':10s} {'method':7s} {'filter':16s} n   R@1   R@5   R@10  R@20  ans@5")
    for s in summary:
        print(f"{s['variant']:10s} {s['method']:7s} {s['filter']:16s} {s['n']:<3d} "
              + " ".join(f"{s[f'recall@{k}']:.2f} " for k in (1, 5, 10, 20))
              + f" {s['answer@5'] if s['answer@5'] is not None else '-'}")


if __name__ == "__main__":
    main()
