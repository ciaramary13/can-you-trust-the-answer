# Exploratory: richer context headers for chunks

- Status: **EXPLORATORY**. Nothing here is adopted. The chunker (`src/chunker.py`) and search (`src/search.py`) are unchanged.
- Script: `src/chunk_context.py`. It changes only the text that is *indexed*; the text shown to an answering model is still `chunk.text`.
- Written 13 Nov 2026, **before any results were seen**. The four variants and the metric below were fixed before the first run and are not changed after it.

## Why

Most gold chunks are table parts of 15-20 rows of numbers. Today each chunk is indexed with a header naming its bank, document type and quarter, plus `chunk.section` (the nearest heading). For tables that heading is often uninformative: the gold chunks for jpm004, jpm005 and jpm007 have the section "THIRD QUARTER 2026", and bac004's has "Supplemental Information". Nothing tells search what *kind* of table a chunk is ("this is in the income statement").

## Variants (deterministic, no LLM)

| Variant | Indexed text |
|---|---|
| `base` | Current setup: bank / document / quarter header + section + chunk text |
| `stmt` | `base` + a statement-type line (e.g. "Statement: income statement (statement of income, earnings)", "business segment results", "non-GAAP reconciliation"), from keyword rules on the section, table title and, failing those, the row labels; + the table title |
| `stmt_rows` | `stmt` + the table's row labels (line items, no numbers), placed **before** the chunk text so they fall inside the 512-token embedding window even when the numbers are cut off |
| `labels` | `stmt_rows`, but table chunks are indexed **without their numbers**. Tests the dilution diagnosis from 2 Nov: does the mass of numbers hurt the embedding? |

`stmt`, `stmt_rows` and `labels` also put "Statement: / Table: / Section: / Rows:" labels on each line. Prose chunks get the statement line and section only.

## Metric

- Recall@5 (spec T1/T2), **no filter**, for **dense** and **hybrid**, on the **29 answerable tune questions**. The holdout is not used (spec 9b).
- Company + quarter filtered recall@5 is also computed, as secondary.
- Each variant is compared with `base` **question by question**: which questions it gains and which it loses, with an exact McNemar test on the discordant pairs. With n = 29, one question is about 3.4 points of recall, so small differences are one or two questions.
- Token check: how many chunks exceed bge-small's 512-token input in each variant (`src/check_tokens.py`), because added context can push table rows past the limit.
- Question file: `data/questions/pilot_v03.jsonl` as of commit `50c6112` (the 8 needs_fix fixes; pnc001 and wfc001 now say "on a GAAP basis").

## Rules

- These numbers are for deciding what to try, not results. They are tune-set numbers from a small set, and the variants were designed after looking at the tune questions' gold chunks.
- Any variant we keep is written into the scoring spec as **C4** (alongside C0-C3) **before** it is measured for real on corpus v1 and compared by the pre-registered procedure. The 0.80 gate (T3) is not moved.

## Results (EXPLORATORY)

Two runs on the same 29 pre-registered tune questions (IDs pinned as `PREREG_IDS` in `src/chunk_context.py`, so the 30 wave-1 questions added since do not enter): corpus v1 (13-15 Nov) and corpus v2 (82 documents, 22,007 chunks; 20 Nov). The variants and the metric were not changed between the runs. McNemar is the exact two-sided test on the questions where a variant and base disagree.

### Recall@5, no filter (primary)

| Variant | Dense v1 | Dense v2 | Gains / losses vs base (dense, both runs) | p | Hybrid v1 | Hybrid v2 | Gains / losses vs base (hybrid v2) | p (v2) |
|---|---|---|---|---|---|---|---|---|
| `base` | 0.345 (10) | 0.345 (10) | | | 0.241 (7) | 0.276 (8) | | |
| `stmt` | 0.310 (9) | 0.310 (9) | +key003 / -jpm002, wfc006 | 1.00 | 0.207 (6) | 0.310 (9) | +jpm002, pnc005, wfc008 / -jpm010, wfc001 | 1.00 |
| `stmt_rows` | 0.310 (9) | 0.310 (9) | +key003 / -pnc001, wfc006 | 1.00 | 0.207 (6) | 0.241 (7) | +jpm002 / -jpm010, wfc001 | 1.00 |
| `labels` | 0.207 (6) | 0.207 (6) | none / -jpm002, pnc001, wfc006, wfc009 | 0.125 | 0.207 (6) | 0.241 (7) | +wfc008 / -jpm010, wfc010 | 1.00 |

Hybrid v1 gains and losses: `stmt` +jpm002 / -wfc001, wfc006; `stmt_rows` none / -wfc001; `labels` +wfc008 / -wfc001, wfc010 (all p = 1.00).

### Recall@5, company + quarter filter (secondary, v2)

| Variant | Dense | Hybrid |
|---|---|---|
| `base` | 0.379 | 0.310 |
| `stmt` | 0.310 (+1 / -3, p = 0.63) | 0.276 (+2 / -3, p = 1.00) |
| `stmt_rows` | 0.310 (+1 / -3, p = 0.63) | 0.241 (+1 / -3, p = 0.63) |
| `labels` | 0.207 (0 / -5, p = 0.06) | 0.276 (0 / -1, p = 1.00) |

### Chunks over the 512-token limit (corpus v2, `src/check_tokens.py` unchanged)

| Variant | Chunks over 512 (of 22,007) |
|---|---|
| `base` | 1,518 |
| `stmt` | 1,690 |
| `stmt_rows` | 2,309 |
| `labels` | 125 |

### What this says (exploratory)

- No variant beats `base` on dense recall@5 in either run; every difference is 1-4 questions, and no McNemar p is below 0.05. The dense results are identical on v1 and v2, probably because the 29 questions' gold chunks come from documents in both corpora.
- On hybrid v2, `stmt` is one question ahead of `base` (9 vs 8) but trades three gains for two losses (p = 1.00), and it was one question behind on v1. That is noise, not a gain.
- `stmt` moves some gold chunks from outside the top 20 into it (dense recall@20 0.45 to 0.55 on v2), but it does not get them into the top 5.
- Indexing tables without their numbers (`labels`) is the worst dense variant in both runs (4 losses, no gains). This argues against the idea that the numbers dilute the embedding.
- The extra context pushes more chunks past the 512-token window (`stmt_rows` +791 over `base`). The tail of those chunks is not embedded at all.
- Decision: **no variant goes into the spec as C4.** Chunk context is dropped as a retrieval fix for now. The misses are mostly questions whose gold chunk is outside the top 20 under every variant (jpm004, jpm007, jpm017, jpm018, key001, mtb001, mtb003, pnc003, rf001-rf003, wfc002); they need a different look (query wording, the gold chunk itself, or the 512-token cut).
