"""Search over corpus chunks: BM25 (keywords), dense (embeddings), or hybrid.

    from search import Index
    index = Index.load()                       # reads data/index/chunks.jsonl
    hits = index.search("JPM net interest income Q3 2026", k=5, method="hybrid")

- BM25: exact words and numbers. Numbers are normalised like the citation
  scorer (27,036 -> 27036) so a figure in the query matches the table cell.
- Dense: BAAI/bge-small-en-v1.5 sentence embeddings, cosine similarity.
  Embeddings are cached in data/index/ and rebuilt when the chunks change.
- Hybrid: reciprocal rank fusion (RRF) of the two rankings.

Filters are applied BEFORE ranking: `tickers` keeps only those banks,
`exclude_doc_ids` removes documents (removed-evidence questions, spec A1).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from chunker import CHUNKER_VERSION, CHUNKS_PATH, INDEX_DIR, Chunk, read_chunks
from scoring import normalize

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
# bge v1.5 recommends this instruction on short retrieval queries (not on passages)
QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "
RRF_K = 60            # standard constant from Cormack et al. (2009)
CANDIDATES = 200      # depth of each ranking fed into RRF

_TOKEN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")
STOPWORDS = set("""a an and are as at be by did do does for from had has have how in
is it its of on or per than that the their this to was were what which while who
with""".split())


def tokenize(text: str) -> list[str]:
    """Lower-case words and numbers after citation-style normalisation."""
    return [t for t in _TOKEN.findall(normalize(text)) if t not in STOPWORDS]


COMPANY_NAMES = {
    "JPM": "JPMorgan Chase", "WFC": "Wells Fargo", "BAC": "Bank of America",
    "PNC": "PNC Financial Services", "KEY": "KeyCorp", "RF": "Regions Financial",
    "MTB": "M&T Bank",
    "C": "Citigroup", "GS": "Goldman Sachs", "MS": "Morgan Stanley",
    "HBAN": "Huntington Bancshares", "SCHW": "Charles Schwab",
}
DOC_LABELS = {
    "release": "earnings release", "supplement": "financial supplement",
    "deck": "earnings presentation slides", "10q": "Form 10-Q quarterly report",
}
ORDINAL = {1: "first", 2: "second", 3: "third", 4: "fourth"}
QUARTER_END = {1: "March 31", 2: "June 30", 3: "September 30", 4: "December 31"}


def context_header(chunk: Chunk) -> str:
    """Which bank, document and quarter a chunk comes from, in the ways filings
    and questions write it ("Q3 2026", "3Q26", "third quarter 2026",
    "September 30, 2026"). Tables rarely name the bank or the quarter, so
    without this a JPM Q2 table and a JPM Q3 table look the same to search.
    Indexed only: the text shown to a model is the chunk text."""
    year, q = int(chunk.quarter[:4]), int(chunk.quarter[-1])
    return " ".join([
        COMPANY_NAMES.get(chunk.ticker, chunk.ticker), chunk.ticker,
        DOC_LABELS.get(chunk.doc_type, chunk.doc_type),
        f"Q{q} {year}", f"{q}Q{year % 100:02d}", f"{ORDINAL[q]} quarter {year}",
        f"{QUARTER_END[q]}, {year}",
    ])


def index_text(chunk: Chunk) -> str:
    """What gets indexed: context header, section title, chunk text."""
    return "\n".join(p for p in (context_header(chunk), chunk.section, chunk.text) if p)


def rrf(rankings: list[list[int]], k: int = RRF_K) -> dict[int, float]:
    """Reciprocal rank fusion: score(d) = sum over rankings of 1 / (k + rank)."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, idx in enumerate(ranking, start=1):
            scores[idx] = scores.get(idx, 0.0) + 1.0 / (k + rank)
    return scores


@dataclass
class Hit:
    chunk: Chunk
    score: float
    rank: int


class Index:
    def __init__(self, chunks: list[Chunk], embed: bool = True, cache_dir: Path = INDEX_DIR):
        self.chunks = chunks
        self.bm25 = BM25Okapi([tokenize(index_text(c)) for c in chunks])
        self.tickers = np.array([c.ticker for c in chunks])
        self.doc_ids = np.array([c.doc_id for c in chunks])
        self.quarters = np.array([c.quarter for c in chunks])
        self.embeddings = None
        self.model = None
        if embed:
            self._load_embeddings(cache_dir)

    @classmethod
    def load(cls, path: Path = CHUNKS_PATH, embed: bool = True) -> "Index":
        return cls(read_chunks(path), embed=embed)

    # -- dense -------------------------------------------------------------------
    def corpus_key(self) -> str:
        h = hashlib.sha256(f"{EMBED_MODEL}|{CHUNKER_VERSION}".encode())
        for c in self.chunks:
            h.update(c.chunk_id.encode())
            h.update(index_text(c).encode())
        return h.hexdigest()[:16]

    def _load_embeddings(self, cache_dir: Path) -> None:
        from sentence_transformers import SentenceTransformer   # heavy import: only when needed
        self.model = SentenceTransformer(EMBED_MODEL)
        cache = cache_dir / f"embeddings_{self.corpus_key()}.npy"
        if cache.exists():
            self.embeddings = np.load(cache)
            return
        texts = [index_text(c) for c in self.chunks]
        self.embeddings = self.model.encode(texts, batch_size=64, normalize_embeddings=True,
                                            show_progress_bar=True).astype(np.float32)
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.save(cache, self.embeddings)

    # -- search ------------------------------------------------------------------
    def _mask(self, tickers, exclude_doc_ids, quarters=None) -> np.ndarray:
        mask = np.ones(len(self.chunks), dtype=bool)
        if tickers:
            mask &= np.isin(self.tickers, list(tickers))
        if quarters:
            mask &= np.isin(self.quarters, list(quarters))
        if exclude_doc_ids:
            mask &= ~np.isin(self.doc_ids, list(exclude_doc_ids))
        return mask

    def _rank_bm25(self, query: str, mask: np.ndarray, depth: int) -> list[int]:
        scores = np.asarray(self.bm25.get_scores(tokenize(query)), dtype=float)
        scores[~mask] = -np.inf
        order = np.argsort(-scores, kind="stable")
        return [int(i) for i in order[:depth] if np.isfinite(scores[i])]

    def _rank_dense(self, query: str, mask: np.ndarray, depth: int) -> list[int]:
        if self.embeddings is None:
            raise RuntimeError("Dense search needs embeddings: build the Index with embed=True")
        q = self.model.encode([QUERY_INSTRUCTION + query], normalize_embeddings=True)[0]
        scores = self.embeddings @ q
        scores[~mask] = -np.inf
        order = np.argsort(-scores, kind="stable")
        return [int(i) for i in order[:depth] if np.isfinite(scores[i])]

    def ranking(self, query: str, method: str = "hybrid", depth: int = CANDIDATES,
                tickers=None, exclude_doc_ids=None, quarters=None) -> list[tuple[int, float]]:
        """(chunk index, score) pairs, best first. Filters: tickers, quarters
        (e.g. {"2026Q3"}), exclude_doc_ids."""
        mask = self._mask(tickers, exclude_doc_ids, quarters)
        if method == "bm25":
            r = self._rank_bm25(query, mask, depth)
            return [(i, 1.0 / (n + 1)) for n, i in enumerate(r)]
        if method == "dense":
            r = self._rank_dense(query, mask, depth)
            return [(i, 1.0 / (n + 1)) for n, i in enumerate(r)]
        if method == "hybrid":
            fused = rrf([self._rank_bm25(query, mask, depth), self._rank_dense(query, mask, depth)])
            return sorted(fused.items(), key=lambda kv: -kv[1])[:depth]
        raise ValueError(f"unknown method {method!r}: use bm25, dense or hybrid")

    def search(self, query: str, k: int = 5, method: str = "hybrid",
               tickers=None, exclude_doc_ids=None, quarters=None) -> list[Hit]:
        ranked = self.ranking(query, method, max(k, 1), tickers, exclude_doc_ids, quarters)[:k]
        return [Hit(self.chunks[i], s, n) for n, (i, s) in enumerate(ranked, start=1)]


if __name__ == "__main__":
    import sys
    query = " ".join(sys.argv[1:]) or "net interest income third quarter 2026"
    index = Index.load()
    for h in index.search(query, k=5):
        print(f"{h.rank}. {h.chunk.chunk_id}  [{h.chunk.section[:50]}]\n   {h.chunk.text[:200]!r}")
