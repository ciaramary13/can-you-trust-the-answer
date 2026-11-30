# Setup C2a (reranker over the dense top 100): results

- Registered in `docs/scoring_spec.md` T6-T7 (numbered T5-T6 when registered; renumbered 30 Nov when merged with the Cohere rule, T5) (1.1-draft, 20 Nov 2026), committed with `src/rerank.py` (renamed `src/rerank_bge_base.py` on merge) in 7303bcc **before any result**.
- Run 20-21 Nov 2026 on corpus v2 (82 documents, 22,007 chunks), tune questions only; holdout not used.
- Reranker: `BAAI/bge-reranker-base`, snapshot `2cfc18c9415c912f9d8155881c133215df768a70`; inputs (question, `search.index_text(chunk)`), 512 tokens.
- Files: `results/rerank_by_question_2026-11-21.csv`, `results/rerank_summary_2026-11-21.csv`.

## Decision (T7 rule)

C2a recall@5 is **lower** than C0 (0.25 vs 0.31, p = 0.50). **C0 stays** as the fixed top-5 retrieval. The T3 gate (0.80) is not met.

## Primary: recall@5, no filter, 71 registered tune questions

| Setup | R@1 | R@5 | R@10 | R@20 | vs C0 at k = 5 (gains / losses) | McNemar p |
|---|---|---|---|---|---|---|
| C0, dense | 0.10 | **0.31** (22/71) | 0.48 | 0.54 | | |
| C2a, rerank over top 100 | 0.06 | **0.25** (18/71) | 0.44 | 0.61 | +8 / -12 | 0.50 |

Gains: citi006, citi007, jpm001, key004, ms005, ms006, schw002, wfc012. Losses: bac006, bac010, citi001, citi002, gs001, gs007, hban001, hban007, jpm002, pnc001, pnc011, wfc001.

## Secondary

| | C0 | Rerank top 50 | Rerank top 100 (C2a) | Rerank top 200 |
|---|---|---|---|---|
| R@5, no filter, 71 questions | 0.31 | 0.28 (+9 / -11, p = 0.82) | 0.25 (+8 / -12, p = 0.50) | 0.27 (+10 / -13, p = 0.68) |
| R@5, company + quarter, 71 questions | 0.32 | 0.30 (+9 / -11, p = 0.82) | 0.25 (+7 / -12, p = 0.36) | 0.27 (+9 / -13, p = 0.52) |
| R@5, no filter, 29 questions of the chunk-context note | 0.34 | 0.31 (+2 / -3, p = 1.00) | 0.28 (+2 / -4, p = 0.69) | 0.28 (+3 / -5, p = 0.73) |
| answer@5, no filter, 24 numeric lookups | 0.79 | 0.79 | 0.75 | 0.75 |

## What went wrong (diagnostics run after the result; not part of the registered measurement)

- **11 questions are lost at every depth** (in C0's top 5, out of the top 5 under all three reranker depths): bac006, bac010, citi001, citi002, gs001, gs007, hban001, hban007, pnc001, pnc011, wfc001. Most are simple single-figure extractions that dense ranked 1-5; the reranker puts the gold chunk at 6-20 or lower.
- **The reranker prefers prose that states the answer over the source table.** In five losses checked by hand, it ranked narrative sentences first, for example gs001: "reported net revenues of $18.68 billion" (gold: the table row "$ 18,679"); hban001: "Net interest income was $2.1 billion" (gold: the table row "2,069"). T1 credits only the chunk with the gold quote, but this is not only a scoring artifact: answer@5 (any top-5 chunk that prints the gold number) does not improve either, because the prose figures are rounded.
- **One loss is the GAAP trap:** for pnc001 the reranker's first pick is the footnote on taxable-equivalent net interest income. wfc001 lost to ordinary narrative chunks, so this is not a general pattern.
- **It barely separates candidates.** For hban001, 42 of 50 candidates scored above 0.99 (sigmoid), and pnc001 and gs001 had 25-27 of 50. Adding candidates adds more prose chunks that edge out the table: gold rank gs001 11 / 12 / 14, gs007 9 / 11 / 16, hban001 7 / 16 / 18 at 50 / 100 / 200. Across questions the order is 50 > 200 > 100, so there is no steady depth trend.
- Likely cause (untested): a general-purpose passage reranker is trained to find text that reads like an answer, which favours narrative over number tables.

## Next

Off-the-shelf reranking is dropped. Retrieval next: C1 (re-chunk tables). The gold-context condition (model given the gold passage) is proposed so model evaluation is not blocked by the gate.
