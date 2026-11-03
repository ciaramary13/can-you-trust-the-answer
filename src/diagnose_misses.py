"""Why does dense retrieval miss? For each tune question that dense (no filter)
misses at k=5: the full rank of its best gold chunk, what that chunk looks like
to the index, and the top 3 chunks that beat it."""
import json

from recall import (QUESTIONS_PATH, ANSWERABLE, load_split, select_split,
                    gold_quotes, tickers_of, quarters_of, relevant_chunks)
from scoring import normalize
from search import Index, index_text

index = Index.load()
norm = [normalize(c.text) for c in index.chunks]
qs = [json.loads(l) for l in QUESTIONS_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
qs = select_split(qs, load_split(), "tune")          # tune only, never holdout

for q in qs:
    if q["expected_behavior"] not in ANSWERABLE:
        continue
    rel = relevant_chunks(gold_quotes(q), index.chunks, norm, tickers_of(q))
    gold = set().union(*rel.values())
    if not gold:
        print(f"\n== {q['id']}: no gold quote fits inside one chunk")
        continue
    ranked = [i for i, _ in index.ranking(q["question"], "dense", depth=len(index.chunks))]
    rank = {i: r for r, i in enumerate(ranked, start=1)}
    best = min(gold, key=lambda i: rank[i])
    if rank[best] <= 5:
        continue                                      # a hit, skip
    c = index.chunks[best]
    print(f"\n== {q['id']} ({q['task_type']})  best gold rank {rank[best]} of {len(ranked)}")
    print(f"Q: {q['question']}")
    print(f"gold {c.chunk_id}  table={c.is_table}  chunk quarter={c.quarter}  "
          f"question quarters={sorted(quarters_of(q))}  chars={len(c.text)}")
    print("  as indexed:", index_text(c)[:300].replace("\n", " | "))
    for i in ranked[:3]:
        print(f"  beaten by {index.chunks[i].chunk_id}:", index.chunks[i].text[:120].replace("\n", " | "))