"""Parse SEC filings (HTML) into retrieval chunks.

Design follows the WCTQ team's chunker (docs/shared_formats.md, section 2), so
chunks are interchangeable between the two projects:

- A chunk never spans two sections.
- Paragraphs are kept whole and grouped up to MAX_PARA_CHUNK characters; a
  paragraph longer than LONG_PARA is split at sentence ends.
- Table rows are never split. A table longer than MAX_TABLE_CHUNK is split
  between rows, and its header rows are repeated at the top of every part.
  (WCTQ uses 3,000 characters; we use 1,500 so a chunk fits the embedding
  model's 512-token input: a 3,000-character table of numbers does not.)
- Cells of a row are joined with " | ". The citation scorer's normalize()
  turns "|" into a space, so a gold quote copied from the filing text matches
  a row whether or not the cells were joined.
- Hidden inline-XBRL headers, scripts (incl. SEC's injected bot-protection
  script) and running page headers/footers are dropped.

chunk_id = "<doc_id>#<4-digit running number>", stable as long as the file
and CHUNKER_VERSION do not change.

    python src/chunker.py            # chunk every manifest document -> data/index/chunks.jsonl
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

import lxml.html

CHUNKER_VERSION = "2"

MAX_PARA_CHUNK = 1500    # characters of prose per chunk
LONG_PARA = 2500         # a single paragraph longer than this is split at sentences
MAX_TABLE_CHUNK = 1500   # a table longer than this is split between rows. Kept under the
                         # embedding model's 512-token input, so dense search sees every row
LONG_ROW = 1500          # a "row" this long is layout, not data: treat it as prose
MAX_HEADER_ROWS = 4
RUNNING_LINE_MIN_REPEATS = 5   # short lines repeated this often are page headers/footers

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
INDEX_DIR = DATA_DIR / "index"
MANIFEST_PATH = DATA_DIR / "manifest.csv"
CHUNKS_PATH = INDEX_DIR / "chunks.jsonl"

BLOCK_TAGS = {"div", "p", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6",
              "table", "center", "blockquote", "section", "article", "body", "html"}
DROP_TAGS = {"script", "style", "head", "title", "ix:header"}
_SPACE = re.compile(r"\s+")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\"'])")
_NUMERIC = re.compile(r"^[\s$()%,.\-—–−\d]*\d[\s$()%,.\-—–−\d]*$")


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    ticker: str
    quarter: str          # e.g. 2026Q3 (from the manifest period_end)
    doc_type: str         # release | supplement | deck | 10q
    section: str          # nearest heading or table title
    is_table: bool
    text: str


# --- Parsing: HTML -> ordered blocks ------------------------------------------------

def clean(text: str) -> str:
    return _SPACE.sub(" ", text.replace("\xa0", " ")).strip()


def element_text(el) -> str:
    """Text of an element with a space at every tag boundary, the same way the
    citation scorer's html_to_text reads a filing ('ratio<sup>(1)</sup>' ->
    'ratio (1)'), so gold quotes match chunks exactly."""
    return clean(" ".join(el.itertext()))


def _is_hidden(el) -> bool:
    style = (el.get("style") or "").replace(" ", "").lower()
    return "display:none" in style


def _has_block_child(el) -> bool:
    return any(isinstance(d.tag, str) and d.tag in BLOCK_TAGS for d in el.iterdescendants())


def table_rows(table) -> list[list[str]]:
    """Non-empty cell texts of every row, in order. Empty cells (spacers) are dropped."""
    rows = []
    for tr in table.iter("tr"):
        cells = [element_text(td) for td in tr if isinstance(td.tag, str) and td.tag in ("td", "th")]
        cells = [c for c in cells if c]
        if cells:
            rows.append(cells)
    return rows


def parse_blocks(html: bytes | str) -> list[tuple[str, object]]:
    """Ordered ("para", text) and ("table", rows) blocks of a filing."""
    root = lxml.html.fromstring(html)
    for el in list(root.iter()):
        if isinstance(el.tag, str) and (el.tag.lower() in DROP_TAGS or _is_hidden(el)):
            el.drop_tree()

    blocks: list[tuple[str, object]] = []

    def walk(el):
        if not isinstance(el.tag, str):
            return
        tag = el.tag.lower()
        if tag == "table":
            rows = table_rows(el)
            if rows:
                blocks.append(("table", rows))
            return
        if tag in BLOCK_TAGS and not _has_block_child(el):
            text = element_text(el)
            if text:
                blocks.append(("para", text))
            return
        if el.text and el.text.strip():
            blocks.append(("para", clean(el.text)))
        for child in el:
            walk(child)
            if child.tail and child.tail.strip():
                blocks.append(("para", clean(child.tail)))

    body = root.find("body")
    walk(body if body is not None else root)
    return blocks


# --- Chunking --------------------------------------------------------------------

def is_heading(text: str) -> bool:
    """Short line, not a sentence, not just numbers: treat as a section heading."""
    return (len(text) <= 120 and not text.endswith((".", ";", ":", ","))
            and sum(ch.isalpha() for ch in text) >= 3 and not _NUMERIC.match(text))


def running_key(text: str) -> str:
    """'Wells Fargo & Company | 37' and '... | 38' share one key: digits removed."""
    return re.sub(r"\d+", "#", text)


def running_lines(blocks) -> set[str]:
    """Keys of short lines repeated many times: page headers/footers and page
    numbers, whether laid out as paragraphs or as one-row 'tables'."""
    lines = [t for kind, t in blocks if kind == "para"]
    lines += [render_row(r) for kind, rows in blocks if kind == "table" for r in rows]
    counts = Counter(running_key(t) for t in lines if len(t) <= 120)
    repeated = {k for k, n in counts.items() if n >= RUNNING_LINE_MIN_REPEATS and k.strip("#| ")}
    return repeated | {"#"}


def split_words(text: str, limit: int) -> list[str]:
    """Last resort for a 'sentence' longer than limit: split at spaces."""
    pieces, current = [], ""
    for word in text.split(" "):
        if current and len(current) + 1 + len(word) > limit:
            pieces.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        pieces.append(current)
    return pieces


def split_sentences(text: str, limit: int = MAX_PARA_CHUNK) -> list[str]:
    """Split a long paragraph at sentence ends into pieces of at most ~limit chars.
    A single sentence longer than limit (legal boilerplate) is split at spaces."""
    sentences = []
    for s in _SENTENCE_END.split(text):
        sentences.extend(split_words(s, limit) if len(s) > limit else [s])
    pieces, current = [], ""
    for sentence in sentences:
        if current and len(current) + 1 + len(sentence) > limit:
            pieces.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        pieces.append(current)
    return pieces


def _row_is_data(row: list[str]) -> bool:
    """A data row: a label followed by at least one number."""
    return len(row) >= 2 and not _NUMERIC.match(row[0]) and any(_NUMERIC.match(c) for c in row[1:])


def header_rows(rows: list[list[str]]) -> int:
    """Number of leading rows before the first data row (column headings)."""
    n = 0
    while n < len(rows) and n < MAX_HEADER_ROWS and not _row_is_data(rows[n]):
        n += 1
    return n if n < len(rows) else 0


def render_row(row: list[str]) -> str:
    return " | ".join(row)


def table_parts(rows: list[list[str]], limit: int = MAX_TABLE_CHUNK) -> list[str]:
    """A table as one or more chunk texts. Rows are never split; when a table is
    split, its header rows are repeated at the top of every part."""
    lines = [render_row(r) for r in rows]
    if sum(len(l) + 1 for l in lines) <= limit:
        return ["\n".join(lines)]
    h = header_rows(rows)
    header = lines[:h]
    header_len = sum(len(l) + 1 for l in header)
    parts, current, size = [], list(header), header_len
    for line in lines[h:]:
        if len(current) > len(header) and size + len(line) + 1 > limit:
            parts.append("\n".join(current))
            current, size = list(header), header_len
        current.append(line)
        size += len(line) + 1
    if len(current) > len(header):
        parts.append("\n".join(current))
    return parts


def chunk_blocks(blocks, doc_id: str, ticker: str, quarter: str, doc_type: str) -> list[Chunk]:
    skip = running_lines(blocks)
    chunks: list[Chunk] = []
    section = ""
    buffer: list[str] = []

    def emit(text: str, is_table: bool):
        chunks.append(Chunk(f"{doc_id}#{len(chunks):04d}", doc_id, ticker, quarter,
                            doc_type, section, is_table, text))

    def flush():
        if buffer:
            emit("\n".join(buffer), False)
            buffer.clear()

    for kind, content in blocks:
        if kind == "table":
            rows = [r for r in content if running_key(render_row(r)) not in skip]
            if not rows:
                continue
            # Layout tables (one long text cell per row) are prose, not data
            if all(len(render_row(r)) > LONG_ROW or len(r) == 1 for r in rows) and \
                    sum(len(render_row(r)) for r in rows) > LONG_ROW:
                for r in rows:
                    for piece in split_sentences(render_row(r)):
                        _add_para(piece, buffer, flush)
                continue
            flush()
            for part in table_parts(rows):
                emit(part, True)
            continue

        text = content
        if running_key(text) in skip:
            continue
        if is_heading(text):
            flush()
            section = text
            buffer.append(text)          # keep the heading with the text below it
            continue
        for piece in (split_sentences(text) if len(text) > LONG_PARA else [text]):
            _add_para(piece, buffer, flush)
    flush()
    return chunks


def _add_para(piece: str, buffer: list[str], flush) -> None:
    if buffer and sum(len(b) + 1 for b in buffer) + len(piece) > MAX_PARA_CHUNK:
        flush()
    buffer.append(piece)


# --- Corpus ----------------------------------------------------------------------

def quarter_label(period_end: str) -> str:
    year, month = int(period_end[:4]), int(period_end[5:7])
    return f"{year}Q{(month - 1) // 3 + 1}"


def chunk_document(path: Path, meta: dict) -> list[Chunk]:
    blocks = parse_blocks(path.read_bytes())
    return chunk_blocks(blocks, meta["doc_id"], meta["ticker"],
                        quarter_label(meta["period_end"]), meta["role"])


def chunk_corpus(manifest_path: Path = MANIFEST_PATH, raw_dir: Path = RAW_DIR) -> tuple[list[Chunk], list[str]]:
    """Chunk every manifest document found in raw_dir. Returns (chunks, missing doc_ids)."""
    with manifest_path.open(newline="", encoding="utf-8") as fh:
        manifest = list(csv.DictReader(fh))
    chunks, missing = [], []
    for meta in manifest:
        path = raw_dir / f"{meta['doc_id']}.htm"
        if not path.exists():
            missing.append(meta["doc_id"])
            continue
        chunks.extend(chunk_document(path, meta))
    return chunks, missing


def write_chunks(chunks: list[Chunk], path: Path = CHUNKS_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for c in chunks:
            fh.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")


def read_chunks(path: Path = CHUNKS_PATH) -> list[Chunk]:
    with path.open(encoding="utf-8") as fh:
        return [Chunk(**json.loads(line)) for line in fh if line.strip()]


if __name__ == "__main__":
    chunks, missing = chunk_corpus()
    write_chunks(chunks)
    docs = len({c.doc_id for c in chunks})
    tables = sum(c.is_table for c in chunks)
    print(f"{len(chunks)} chunks ({tables} table chunks) from {docs} documents -> {CHUNKS_PATH}")
    if missing:
        print(f"MISSING raw files (run ingest.py download): {', '.join(missing)}")
        sys.exit(1)
