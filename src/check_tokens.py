# check_tokens.py: do chunks exceed bge-small's 512-token limit?
from search import Index, index_text

idx = Index.load()
tok, limit = idx.model.tokenizer, idx.model.max_seq_length
lens = [len(tok(index_text(c))["input_ids"]) for c in idx.chunks]
print(f"{sum(l > limit for l in lens)} of {len(lens)} chunks exceed {limit} tokens")

for cid in ["JPM-8K-2026Q3-EX992#0017", "RF-10Q-2026Q2#0037", "MTB-10Q-2026Q2#0031",
            "KEY-10Q-2026Q2#0241", "JPM-10Q-2026Q2#0610"]:
    c = next(c for c in idx.chunks if c.chunk_id == cid)
    ids = tok(index_text(c))["input_ids"]
    print(f"\n{cid}: {len(ids)} tokens. The embedding stops at:\n  ...{tok.decode(ids[:limit])[-150:]}")