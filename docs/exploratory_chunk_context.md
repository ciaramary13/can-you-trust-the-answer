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

## Results

(To be filled in when the run finishes.)
