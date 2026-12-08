# CYTA Weekly Updates

---

## Week of 30 November 2026 (draft)

**Summary**
- **T8 decided: k = 5 stays.** Ciara ran Haiku at k = 5, 10 and 20 on 49 tune questions (30 Nov). Neither larger k reached the +3 correct the rule needs (+1 each, 0 harmful). Confirmed for the main runs on 7 Dec.
- **Wave 2 verified** (Ciara, PR #24 on `wave2-verify-ciara`, not yet merged): 124 of 125 questions verified; hban009 needs a rubric fix.
- **Human labelling round 1 done.** Both labelled 458 judge items blind. Agreement passes J4 for rubric items but **fails for citation support (kappa 0.34)**.
- **Judge pass done** on the same 458 items (j2, Gemini 4 Argon): 0 blank, $1.30. Not yet compared with the human labels.

### Change since 23 November
| | 30 Nov | 7 Dec | Why |
|---|---|---|---|
| Questions / verified | 125 / 98 | 125 / 124 (on Ciara's branch) | Wave-2 verification, PR #24 |
| Chunks given to the model (k) | 5 (T8 open) | 5 | T8 rule result |
| Human-labelled judge items | 0 | 458 x 2 | Round 1 |
| API spend (total) | about $0.75 | about $3.50 | Judge test $0.30, T8 runs $0.15, k = 10 labelling runs $0.98, judge pass $1.30 |

### Done
- **T8 result** (Ciara, 30 Nov; spec T8). Fresh k = 5 baseline run back to back with k = 10 and k = 20, same code and files:

  | k | correct | harmful | false abstentions | needs judge |
  |---|---|---|---|---|
  | 5 | 19 | 0 | 8 | 13 |
  | 10 | 20 | 0 | 3 | 17 |
  | 20 | 20 | 0 | 3 | 17 |

  - Neither k = 10 nor k = 20 qualifies, so k = 5 stays. The k = 10 amendment was never signed off; the outcome is the same under either rule.
  - Not counted by the rule: false abstentions fall from 8 to 3 at k = 10. Reported as a secondary finding, not used to change k.
- **Labelling sample at k = 10** (Niharika, 6 Dec): Haiku `6416065bad72`, Sol `b999d14885c1`, Llama `918def223c6b`; 40 questions each, 0 parse failures, $0.98. Used only to test the judge (J4-J7), not to choose k. A run_id is a hash of the settings, so `6416065bad72` is also the id of Ciara's 30 Nov k = 10 run; the sheets come from the 6 Dec execution.
- **Label sheets** (`labels/r1/`): 458 items from 113 answers on 39 questions: support 200, rubric_mention 112, rubric_must_not 123, premise 15, choice 8. Each labelled blind from the row text only (the judge's input). Excel turned two numeric-looking item ids into scientific notation in one sheet; repaired, row text checked unchanged.
- **Judge pass** (`runs/judge_ad6d226c6734.jsonl`): all 458 items labelled, 0 blank after retries, $1.30.
- **Human-human agreement, J4** (needs kappa >= 0.61; bootstrap 95% CI by question):

  | Item type | n | kappa [95% CI] | AC1 | raw agreement | J4 |
  |---|---|---|---|---|---|
  | support | 200 | **0.34** [0.21, 0.46] | 0.49 | 63% | **fail** |
  | rubric_mention | 112 | 0.69 [0.48, 0.87] | 0.77 | 87% | pass |
  | rubric_must_not | 123 | 0.65 [0.00, 1.00] | 0.96 | 97% | pass; only 8 "violated", so the CI is uninformative |
  | premise | 15 | 0.60 [0.00, 0.76] | 0.84 | 87% | fail; 15 items on 5 questions, too few to test |
  | choice | 8 | undefined | 1.00 | 100% | not testable: every item "accepted" |

  - Support: 74 disagreements, 54 of them "supported" against "partial" (39 one way, 15 the other). The headline trustworthy rate (X4) counts partial as not supported, so this boundary moves the main metric.
  - Rubric_mention: 13 of the 15 disagreements are "met" against "not_met" in the same direction.
- **Ambiguities found while labelling** (kept as j2, not changed): (a) must_not items worded "Names X": is mentioning X as a contrast a violation? (b) support where the quote gives every input of a calculation (e.g. both quarters) and the answer gives the result; (c) rubric items with figures in brackets: are the figures required? Round-1 disagreements are expected to cluster here.

### In progress
| Item | Owner |
|---|---|
| Reconcile the 74 support disagreements; write down why each split | Ciara & Niharika |
| Reconcile rubric and premise disagreements; then judge vs reconciled labels (J5-J7) for rubric items | Ciara & Niharika |
| Clarified support rule (judge prompt j3) and a fresh support sample to relabel (J4: "fix the rubric and relabel") | Ciara & Niharika |
| Merge PR #24 (wave-2 verification); fix hban009 before the holdout is scored | Ciara |
| Retrieval for the wave-2 questions; holdout retrieval scored once | Niharika |

### Decisions needed
1. **Support fails J4.** Proposal: reconcile round 1, add one or two clarifying sentences for support (j3), relabel support on new items (not the same 200, whose agreement would be inflated by the discussion), and report round 1 as a pilot that failed J4 and why.
2. **Question count.** Ciara's branch records the set as frozen at 125; Niharika's target was 150-175. To agree before the main runs.
3. **Holdout exposure.** The WCTQ team was given access to the repo, which holds the 25 holdout questions with answers. Remove their access and correct the guide; WCTQ results will not be published. Our own model scores are unaffected.
4. **Premise and choice items** are too few (15 and 8) for J4-J7. Proposal: report them as not tested, or label more premise items in the fresh sample.
5. **Judge price.** Gemini 4 Argon's promotional pricing ended 30 Nov; the judge cost above uses $2 / $10 per 1M tokens. Confirm the current price before the main judge pass.
6. Carried over: hybrid fusion depth (3), stitched quotes (4), gold-context condition (5), C1 re-chunking (6), BM25 baseline (8), spec 1.1 sign-off (10).

### Next week
- Reconcile round 1; judge vs reconciled labels for rubric items.
- j3 support rule and the fresh support sample; relabel; J4 again.
- Merge PR #24, wave-2 retrieval, holdout retrieval once.
- Final model list (dated ids, hosts, prices) and budget for the main runs at k = 5.

---

## Week of 23 November 2026 (draft)

**Summary**
- **Reranking works, with a hosted model.** Cohere Rerank 5 Pro over dense's top 50 raises recall@5 from 0.32 to **0.69** on the 71 answerable tune questions (29 gained, 3 lost, McNemar p = 2.6e-6). It is adopted for the project (spec T5). The 0.80 gate (T3) is still not met.
- **A small open reranker does not.** bge-reranker-base over dense's top 100 lowered recall@5 to 0.25 (Ciara's C2a run, 20-21 Nov). Not adopted.
- **pnc009 and pnc010 fixed** (Niharika); Ciara's re-check found the quotes and arithmetic right but asked for sign wording (decision 2).
- **API access is in place** through OpenRouter, with one pinned host per model; the run harness can now call real models and read a saved retrieval file.
- **Spec reconciled and merged** (PR #22): Cohere stays T5; Ciara's C2a is T6-T7 with `src/rerank_bge_base.py`; T5 now records that her bge-base result had been seen.
- **Wave 2: 25 new draft questions** across all 7 task types and 12 banks; 5 to holdout by seeded draw. 125 questions, 98 verified.
- **First real model runs:** Claude Haiku 5.5, GPT-5.6 Sol and Llama 4 Maverick on the 40-question labelling sample with the saved Cohere top 5. 0-1 parse failures each; $0.67 in total.
- **Scoring and judge rules settled:** rounded answers tagged (N4a); the judge sees the quote's passage as context (j2); partial support is not supported in the headline trustworthy rate. A test of top 20 vs top 5 chunks (T8) is registered.

### Change since 16 November
| | 20 Nov | 30 Nov | Why |
|---|---|---|---|
| Questions / verified | 100 / 98 | 125 / 98 | Wave 2 (25 drafts); pnc009 and pnc010 fixed, sign wording open (decision 2) |
| Holdout / tune | 20 / 80 | 25 / 100 | 5 wave-2 questions by seeded draw; fingerprint `ab3db14b80c7` |
| Fixed top-5 retrieval | dense (C0) | dense top 50 + Cohere Rerank 5 Pro | Spec T5, adopted 30 Nov |
| Recall@5, no filter, 71 answerable tune questions | 0.31-0.32 | **0.69** | Reranking |
| Recall@20, same questions | 0.54 | 0.82 | |
| Tests | 248 | 277 | reranker, run harness, N4a, judge j2 |
| API spend | $0 | about $0.75 | Cohere reranking $0.06; three-model sample $0.67 |

### Done
- **pnc009 and pnc010 fixed** (Niharika; commit b70efe0). pnc009 is relabelled extraction and cites the printed change ("decreased 2 basis points"); pnc010 asks for two decimals and names the non-GAAP measure. The split file now lists pnc009 as extraction (still tune). Re-checked by Ciara on 30 Nov: quotes found word for word and arithmetic correct (−2 bps; −6.0114% → −6.01), but both are needs_fix again for one line: the gold is negative and the question does not say to give a decrease as a negative number, so "fell 2 bps" answered as 2 would fail.
- **Run harness on OpenRouter** (Niharika; `src/run.py`): one pinned host per model (X3); the base URL is read from `.env`; `--retrieval-file` makes every model read the same saved reranked top 5.
- **Reranker, spec T5** (Niharika; `src/rerank.py`, `results/rerank_*_tune_2026-11-30.csv`). Written 29 Nov before any reranked result: dense top 50, no filter, saved once; the reranker reads the question and `search.index_text` of each candidate; its top 5 replace dense's. Results on the 71 answerable tune questions:

  | | R@1 | R@5 | R@10 | R@20 | vs dense at k = 5 | McNemar p |
  |---|---|---|---|---|---|---|
  | Dense | 0.10 | 0.32 | 0.48 | 0.54 | | |
  | Cohere Rerank 5 Pro | 0.23 | **0.69** | 0.79 | 0.82 | +29 / -3 | 2.6e-6 |

  - Lost: bac006, gs001, hban007.
  - Not in the top 20 after reranking (13): bac006, bac011, citi003, citi005, hban002, hban005, jpm010, jpm017, mtb001, mtb003, pnc003, rf001, rf002. 12 of the 13 were not in dense's top 50, so no reranker over that list can reach them; they are the case for C1 (re-chunking). The exception is bac006: dense ranked it 4, Cohere 24.
  - Decision (30 Nov): Cohere adopted for the whole project. The planned bge-reranker-v2-m3 comparison was stopped after 21 of 71 questions and never evaluated. Cohere is closed and hosted, so the dated model string and the served model are logged, and each question's reranked order is computed once and reused by every model run.
- **Reranker C2a, bge-reranker-base** (Ciara; branch `reranker-c2a`, `docs/reranker_c2a_results.md`). Registered 20 Nov before any result: dense top 100, `BAAI/bge-reranker-base` (512 tokens). Run 20-21 Nov; results seen 29 Nov.

  | | R@5 | vs dense (gains / losses) | McNemar p |
  |---|---|---|---|
  | Dense | 0.31 | | |
  | bge-reranker-base, top 100 | 0.25 | +8 / -12 | 0.50 |
  | (secondary) top 50 / top 200 | 0.28 / 0.27 | +9 / -11; +10 / -13 | 0.82; 0.68 |

  - It ranks narrative sentences that state a rounded figure ("net revenues of $18.68 billion") above the table row that holds the gold number ("$ 18,679"), and scores almost every candidate above 0.99.
  - Cohere keeps 8 of the 11 questions bge-base lost (only bac006, gs001 and hban007 are lost by both), so the problem was this model, not reranking itself.
  - Not adopted. Its numbers are tune-set only and use the 20 Nov question text (before the pnc009/pnc010 fixes), which is why dense is 0.31 here and 0.32 above.
- **Wave 2: 25 draft questions** (Niharika, drafted with Claude; status draft, need Ciara's verification). Even across task types (3-4 each) on the existing 12 banks, about 2 per bank, each filling a bank and type pair the set lacked: false premise BAC, C, JPM; abstention KEY, WFC, HBAN; synthesis C, GS, PNC, RF; table interpretation GS, HBAN, KEY, WFC; calculation C, SCHW, JPM, MS; quarterly comparison BAC, PNC, RF, MTB; extraction SCHW, MTB, MS. Every quote checked word for word against the filing and inside one chunk; every calculated gold reproduces from its inputs; each has a stated trap. Holdout: bac014, gs008, hban009, key011, wfc014, drawn with `random.Random(20261130)` among non-false-premise drafts (rule H3: the holdout keeps exactly one false premise), at most one abstention, five different banks. The corpus is unchanged.
- **Labelling sample runs** (Niharika; 40 tune questions from `label.py sample --n 40`, saved Cohere top 5):

  | Model (host) | Run | Parse failures | False abstentions | Code-scored correct, strict / lenient | Cost |
  |---|---|---|---|---|---|
  | Claude Haiku 5.5 (Anthropic) | d1d796b76e22 | 0 | 8 | 20 / 20 of 20 | $0.03 |
  | GPT-5.6 Sol (OpenAI) | 09c252e24cc0 | 0 | 7 | 23 / 23 of 24 | $0.62 |
  | Llama 4 Maverick (Parasail) | e3c0d775161d | 1 | 4 | 21 / 22 of 26 | $0.03 |

  - Accuracy counts answered questions only, so cautious models look better; the trustworthy rate (X4) is the fair comparison.
  - Haiku and Sol abstained on the same 7 questions. 5 are retrieval misses (gold not in the top 5). gs007 counts as a retrieval hit but its chunk lacks the Q2 figure the question needs: recall (T1) credits any gold quote, so it overstates evidence for multi-fact questions; coverage@k should be reported beside it.
  - hban005: Sol answered "increased 30.0%" (gold -12.9%), citing a real 10-Q sentence that gives the year-over-year change. The citation passes C1; only the judge's support check (S1) can catch it.
  - 2 of 216 citations (both Llama) are in the prompt but not in the filing as written: the chunker joins a section heading to table rows, so a faithful copy fails C1 (decision 4).
  - The three runs give 386 items to label (176 citation support, 195 rubric, 10 premise, 5 choice).
- **N4a, rounded answers** (proposal): an answer wrong at face value but equal to the gold rounded to the model's own precision (3+ significant digits) is tagged `rounded`. Wrong for strict accuracy, X4 and X5; a lenient accuracy counting it is reported beside strict. Scale errors stay wrong. Closes the open 'partial credit' decision; 1 of 51 numeric answers so far (Llama, key001: $153.1bn for $153,089mn).
- **Judge j2 and X4** (team decisions 30 Nov): for citation support the judge also sees the passage the quote comes from, as context only (which table, column, period); the label is about the quote. Human label sheets show the same text. X4 counts partial support as not supported, with a lenient rate beside it.
- **T8, top 5 vs top 20** (registered 30 Nov before any result): Haiku on the 40 sample questions plus the 9 verified tune abstention questions at k = 5 and k = 20; k = 20 is adopted if it gets 3+ more correct without more harmful answers. Run by Ciara. `run.py` gained `--k` and `--temperature none`.
- **Found: hybrid fusion uses too few candidates** (Ciara). `Index.ranking` fuses only the top `depth` of BM25 and dense, not the top 200 (`CANDIDATES`) its docstring describes. `search(k=5)` therefore fuses just the top 5 of each, and hybrid recall depends on how deep you ask (recall@5 0.28 at depth 20, 0.21 at depth 200). Dense and the reranker are unaffected. Not fixed yet (decision 3).

### In progress
| Item | Owner |
|---|---|
| T8: Haiku at k = 20, then the decision | Ciara |
| Judge runner (calls the judge on the units `label.py` builds; output for `kappa.py`) | Niharika |
| Label sheets after T8, then labelling and the J4 check | Ciara & Niharika |
| Verify the 25 wave-2 drafts; pnc009 and pnc010 (decision 2) | Ciara |
| After verification: retrieval for the new questions; holdout scored once | Niharika |
| C1 re-chunking for the 12 questions outside dense's top 50, or record as a limitation (decision 6) | Niharika |

### Decisions needed
1. **Resolved: two T5s and the record of what was seen.** Merged as proposed (PR #22): Cohere is T5; C2a is T6-T7 with `src/rerank_bge_base.py`; T5 says Ciara's bge-base result had been seen on 29 Nov.
2. **Sign wording (pnc009, pnc010).** Prompt v2 rule 4 already tells every model "Use a negative number for a decrease", and 11 of the 16 questions with a negative gold are verified without stating it. Proposal: verify both, citing rule 4. Adding the sentence would change the retrieval query, so it would have to be done for all 16 with their retrieval redone.
3. **Hybrid fusion depth:** fix `Index.ranking` to fuse the top `CANDIDATES` of each ranking whatever `k` is, and re-report hybrid. Hybrid is not in the adopted setup, so this does not block the runs.
4. **Quotes stitched by the chunker (C1).** Proposal: a quote also counts as found if it appears word for word in a chunk the model was shown from that document. Scoring re-runs from the logs, so this can be decided later.
5. **Recall@5 0.69 against the 0.80 gate.** The gate is not moved (T3). Proposal: report the reranked setup as it is, and add the gold-context condition (model given the gold passage) so reasoning errors can be separated from retrieval misses; the labelling runs show why (shared abstentions, hban005).
6. **C1 re-chunking, or record it as a limitation.** It would change every chunk and every retrieval number.
7. **Resolved (6 Dec): question set frozen at 125** (100 tune, 25 holdout; split fingerprint `ab3db14b80c7`). No new questions; adding any later would re-run every model. Ciara verified the 25 wave-2 drafts on 6 Dec (PR #24): 124 of 125 verified, hban009 needs a rubric fix (accept a $0.8-0.9bn decline) before the holdout is scored.
8. **BM25 baseline** (planned 9 Nov, not since): build it or record it as dropped.
9. **Judge model and price.** Gemini 4 Argon's promotional pricing ended 30 Nov; confirm the dated model and the host before the judge pass.
10. **Sign-off of spec 1.1:** C1 zero-width amendment, N4a, S1 passage, X4 partial, T5-T8.

### Next week
- T8 decided; label sheets generated; both label; J4, then the judge pass and J5-J7.
- Judge runner built and tried on the labelling sample.
- Wave-2 drafts and pnc009/pnc010 verified; retrieval for the new questions; holdout recall scored once.
- Final model list (dated ids, hosts, prices) and budget.
- Main runs once the question set is final; X4/X5 results code.

---

## Week of 16 November 2026 

**Summary**
- **100 questions, 12 banks.** Wave 1 added 58 questions (Niharika 28, Ciara 30), including the first for Citigroup, Goldman Sachs, Morgan Stanley, Huntington and Schwab. 98 are verified; pnc009 and pnc010 are needs_fix.
- **Fixes and split.** The 8 needs_fix questions are fixed and verified. The holdout is 20 of 100; all 14 earlier holdout assignments are unchanged.
- **Corpus v2 locked:** 82 documents, 22,007 chunks. Leak checks are clean.
- **Retrieval unchanged at k = 5.** Dense recall@5 is still 0.34 on the 29 tune questions, and 0.31 on all 71 answerable tune questions, against the 0.80 gate. The gold chunk is usually close: dense recall@50 is 0.83 and recall@100 is 0.86.
- **Chunk context explored.** Adding a statement-type label ("income statement", "segment results") to each chunk did not improve recall on corpus v1, and removing a table's numbers made it worse. The corpus v2 run (20 Nov) gave the same answer. Nothing is adopted.
- **Scorer fix.** Citigroup filings contain zero-width spaces, so correct quotes from them failed C1. Fixed and tested.
- **Run harness works end to end** with a fake model on 20 tune questions. No real model has been called yet: API keys are still outstanding.
- **Judge agreement code written and tested** (kappa, AC1, bootstrap CI, J4-J7; blind label sheets). Real labelling needs real model outputs, so it waits for the API keys.

### Change since 9 November
Recall rows use the same 29 tune questions both weeks.

| | 9 Nov | 20 Nov | Why |
|---|---|---|---|
| Questions / verified | 42 / 34 | 100 / 98 | Wave 1 (58 new), cross-verified 20 Nov; pnc009 and pnc010 are needs_fix |
| Banks | 7 | 12 | C, GS, MS, HBAN, SCHW added |
| Holdout / tune | 8 / 34 | 20 / 80 | 12 new holdout; existing 8 unchanged |
| Corpus | 53 docs, 10,868 chunks | 82 docs, 22,007 chunks | Corpus v2 |
| Dense recall@5, no filter (gate metric) | 0.34 | 0.34 | Unchanged despite twice the chunks |
| Dense recall@20, no filter | 0.48 | 0.45 | jpm007 dropped out of the top 20 |
| Tests | 199 | 248 | +1 C1 zero-width test, +48 for kappa and label sheets |

### Done
- **Corpus v2** (Niharika; `data/manifest.csv`, `data/corpus_lock.csv`): 29 new documents. Exhibit roles were checked by hand and recorded in `src/ingest.py`: C release + supplement (its EX-99.3, a list of registered securities, is left out); GS release + deck; MS release + supplement; HBAN release + supplement; SCHW release only. RF's Q3 10-Q is added now that it is on EDGAR. Ciara re-downloaded it independently, and all 82 files match the lock.
- **Recall on corpus v2** (`results/recall_*_tune_2026-11-19.csv`; same 29 tune questions as 11 Nov; the new banks have no tune questions in this measurement):

  | | v1 (10,868 chunks) | v2 (22,007 chunks) |
  |---|---|---|
  | Dense recall@5, no filter | 0.34 | 0.34 |
  | Dense recall@5, bank + quarter | 0.38 | 0.38 |
  | Dense recall@20, no filter | 0.48 | 0.45 |
  | BM25 recall@5, no filter | 0.10 | 0.17 |
  | Hybrid recall@5, no filter | 0.24 | 0.28 |

  Doubling the corpus left dense recall@5 unchanged; jpm007 dropped out of the top 20. Leak checks: jpm014, rf001-x (incl. RF's new Q3 10-Q) and mtb001-x are clean.
- **8 needs_fix questions fixed** (Ciara; notes in `data/questions/verification_log.csv`). No gold values changed.
  - jpm004, wfc004: name variants added to accepted answers ("AWM", "Corporate & Investment Banking", "CIB").
  - jpm007: the Visa explanation is now should_mention (spec R4).
  - pnc001, wfc001: questions now say "on a GAAP basis", and the rubric marks the taxable-equivalent figure (4,232; 12,591) as wrong.
  - pnc005: the $234mn gap is the $140mn PNC Foundation contribution plus integration costs in expense falling from $121mn to $27mn.
  - wfc008: the gold text names both allowance measures (+$51mn for loans, +$46mn in total).
  - bac006: refers to the "earnings materials", not the earnings call.
- **Wave 1, Niharika (28):** Citigroup 4, Morgan Stanley 5, Goldman Sachs 4, Huntington 3, Schwab 4, KeyCorp 3, M&T 2, PNC 3. By type: 10 extraction, 6 quarterly comparison, 5 calculation, 4 table interpretation, 1 synthesis, 2 abstention, 2 false premise. Holdout: citi004, gs002, hban003, ms002, pnc008, schw001 (one per new bank, no second false-premise question).
- **Wave 1, Ciara (30):** GS 3, MS 4, C 3, HBAN 4, SCHW 3, RF 3, BAC 3, WFC 2, KEY 2, MTB 2, PNC 1. By type: 6 extraction, 5 table interpretation, 5 quarterly comparison, 5 calculation, 4 synthesis, 3 false premise, 2 abstention (one Q4 not-yet-reported, and ms006-x with removed evidence; its leak check is clean). Most have a named trap, for example a year-to-date ratio printed next to the quarterly one, release text describing the year-over-year change, or a bank subsidiary's ratio next to the holding company's. Holdout: bac012, gs006, ms007, mtb006, rf007, schw006.
- **Checks on all 58 new questions:** schema, V1-V6 pre-checks, and an exact-quote check against the filings all pass. Every quote of Ciara's lies inside a single chunk, so retrieval can be scored on it (spec T1).
- **Question set now** (100): 26 extraction, 17 table interpretation, 17 calculation, 15 quarterly comparison, 10 abstention, 8 synthesis, 7 false premise. Per bank: JPM 12, WFC 10, KEY 9, MS 9, BAC 8, MTB 8, PNC 8, RF 8, and C, GS, HBAN, SCHW 7 each.
- **Split extended by hand:** the 14 earlier holdout assignments are unchanged, and 6 new ones from each author (above). 100 questions, 20 holdout / 80 tune; holdout fingerprint `c09345c27f99`. The holdout has exactly 1 false-premise question and at most 2 abstentions (rule H3), and covers every bank and task type (H4).
- **Verification of Ciara's 38 drafts** (Niharika; `data/questions/verification_log.csv`): the 30 wave-1 questions and the 8 fixed ones are all verified. One note: citi005's gold leaves out other provisions (+$20mn, 16 to 36); the allowance build is the main driver, and the bridge is −187 + 231 + 20 = 64.
- **Verification of Niharika's 28 drafts** (Ciara; `data/questions/verification_log.csv`): 26 verified, 2 needs_fix. pnc009 prints its answer in the release highlights ("decreased 2 basis points"), so it tests lookup, not comparison: relabel as extraction or reword. pnc010's printed (6)% passes for the true −6.01%, so copying works: ask for two decimals or switch to year on year.
- **Verified set now** (98): 78 tune / 20 holdout (all 6 holdout drafts verified), all 12 banks. 26 extraction, 17 table interpretation, 16 calculation, 14 quarterly comparison, 10 abstention, 8 synthesis, 7 false premise.
- **Where the gold chunk ranks** (Niharika; `results/recall_by_question_tune_2026-11-20.csv`; `src/recall.py` now also reports k = 50 and 100; the gate is still recall@5). Dense, no filter, 71 answerable tune questions (the 2 needs_fix included):

  | First gold chunk at rank | Questions |
  |---|---|
  | 1-5 | 22 |
  | 6-20 | 16 |
  | 21-50 | 21 |
  | 51-100 | 2 |
  | not in top 100 | 10 |

  - The bank and bank + quarter filters change almost nothing (recall@50 0.83 vs 0.84), so the chunks that beat the gold one are from the same bank and quarter.
  - Not in the top 100: jpm010, jpm017, rf001, mtb001, rf002, citi003, hban002, citi005, hban005, bac011.
  - The original 29 questions still give 0.34; the 42 new ones give 0.29 (12/42).
- **Scorer fix: zero-width spaces** (Niharika; `src/scoring.py`, test in `tests/test_citations.py`). Citigroup's filings are full of zero-width spaces (`&#8203;`), which NFKC normalisation keeps, so a quote copied correctly from them was not found in the document and failed C1. Zero-width characters are now treated as whitespace in C1 and K1 normalisation; test added. This amends C1 (decision 2).
- **Run harness smoke test** (Niharika; `src/run.py`, run `9f33122e76a3`, not committed because `runs/` is ignored). A fake model answered 20 tune questions; every call was logged, scored from the log, and skipped on re-run. This tests the plumbing only; the fake model's scores mean nothing.
- **Judge agreement code** (Niharika; `src/kappa.py`, `src/label.py`, 48 tests). `kappa.py`: Cohen's kappa, Gwet's AC1 over each item type's full label set, raw agreement, prevalence, confusion table, and a bootstrap 95% CI that resamples whole questions (citations and rubric items of one answer are not independent). Checks J4 on its own first, then J5-J7 with a verdict per item type: accepted, rejected, not_tested (J4 failed) or prevalence_review (the team decides). `label.py`: picks the questions to label (decision 9; seed 0 gives 40 questions, 12 banks, all 6 false-premise tune questions), turns run logs into one blind sheet per labeller (no model, system or question id; each in its own order; the judge's own instructions and input text), and refuses holdout answers. Expected size with 3 models: about 250 rubric rows plus the citation rows per labeller.
- **Exploratory: context headers for chunks** (Ciara; `docs/exploratory_chunk_context.md`, `src/chunk_context.py`). Most gold chunks are tables, and their section heading often says only "THIRD QUARTER 2026", so nothing tells search what kind of table a chunk is. We tested three rule-based headers. The variants and the metric were committed before any results were seen. Dense recall@5, no filter, on the 29 tune questions, corpus v1:

  | Variant | recall@5 | vs current setup (gains / losses) | McNemar p |
  |---|---|---|---|
  | Current setup (bank, document, quarter) | 0.34 (10/29) | | |
  | + statement type and table title | 0.31 (9/29) | +1 / −2 | 1.00 |
  | + row labels | 0.31 (9/29) | +1 / −2 | 1.00 |
  | Tables indexed without their numbers | 0.21 (6/29) | 0 / −4 | 0.13 |

  - None helps at k = 5; with n = 29 a difference of one question is 3.4 points.
  - The statement label moved three questions from outside the top 20 into it (recall@20 rose from 0.48 to 0.59), but pushed others out of the top 5.
  - Indexing tables without their numbers was worst on every measure, which argues against the idea that the numbers drown out the meaning(cross-validate).
  - Corpus v2 run (20 Nov): dense recall@5 identical to v1 for every variant. Hybrid: current 0.28, + statement 0.31 (+3 / −2, p = 1.00), + row labels 0.24, without numbers 0.24. No variant is reliably better.
  - 512-token check (v2, 22,007 chunks): 1,518 chunks over the limit now; 1,690 with the statement label; 2,309 with row labels; 125 without numbers. Extra context pushes table rows out of the embedding window.
  - Full tables: `docs/exploratory_chunk_context.md` on branch `exploratory-chunk-context`.
  - Nothing is adopted. Any variant we keep would go into the spec as C4 before it is measured for real.

### In progress
| Item | Owner |
|---|---|
| Fix pnc009 and pnc010 (needs_fix) | Niharika |
| C1 re-chunking (deferred; C0 is the baseline) | Niharika |
| WCTQ tune export: re-export once verification is done | Niharika |
| API access and spending cap (via James and Aryan). Plan: one OpenRouter account, hosting provider pinned per model. A claude.ai seat does not include API access. | Ciara |
| Judge open points, then human labelling for kappa | Ciara & Niharika |

### Decisions needed
1. **Question count:** 98 verified against the 60-70 target. Two proposals; we need to pick one today.
   - Ciara: stop writing new questions and freeze the set once pnc009 and pnc010 are fixed.
   - Niharika: 25 more, aimed at the thin parts of the set (false premise, 7 now; abstention, 10; synthesis and calculation; the banks with 7 questions), assigned to tune/holdout with `src/split.py` before anyone looks at results, and verified before the results run.
2. **C1 normalisation amended:** zero-width characters now count as whitespace. This changes the spec's C1 rule; confirm it, and record it in the spec.
3. **Chunk context as C4:** rule-based headers did not help on v1. The v2 run showed no gain either. Proposal: do not register rule-based headers as C4. LLM-written chunk context (the 2026 benchmark's best setup) needs API access and costs about one call per chunk (22,007). Revisit once the API is in place.
4. **"&" vs "and" in categorical scoring** (open since 9 Nov): jpm004 and wfc004 were fixed by adding name variants. Amending K1 normalisation would cover future questions too.
5. **Retrieval below the gate** (open since 2 Nov): dense recall@5 0.31 on the 71 answerable tune questions, but recall@50 is 0.83. Proposal changed: a cross-encoder reranker over dense's top 50 first, since 59 of the 71 gold chunks are already in the top 50 and only need to move up; C1 re-chunking only for the 10 questions whose gold chunk is not in the top 100. The reranker setup (model, depth, input length) is fixed in the spec before it is measured, measured on tune questions only, and the gate (T3) is not moved. Also consider the gold-context condition (from the 9 Nov reading), which would separate retrieval misses from reasoning errors.
6. **Partial credit for scale errors** (open since 2 Nov).
7. **Judge open points** (from 9 Nov): partial support, judge model family, and whether the judge sees the retrieved passages.
8. **Models (proposed, not final).** 12 under test plus the judge. Access: OpenRouter, with the hosting provider pinned per model. Exact pinned model strings are recorded in each run log (X3) once the keys arrive.

   | # | Model | Developer | Role | Notes |
   |---|---|---|---|---|
   | 1 | Claude Opus 5.5 | Anthropic | Under test | |
   | 2 | Claude Haiku 5.5 | Anthropic | Under test | |
   | 3 | GPT-5.6 Sol | OpenAI | Under test | |
   | 4 | GPT-5.6 Luna | OpenAI | Under test | |
   | 5 | Grok 4.7 | xAI | Under test | |
   | 6 | MAI-Thinking-1 | Microsoft AI | Under test | In place of Copilot, which is a product, not a model |
   | 7 | DeepSeek V4 Pro | DeepSeek | Under test | |
   | 8 | DeepSeek V4.1 Flash | DeepSeek | Under test | |
   | 9 | Kimi K3 or K3.1 | Moonshot AI | Under test | Version to be chosen |
   | 10 | GLM-5.3 | Zhipu AI (Z.ai) | Under test | |
   | 11 | Qwen 3.6 | Alibaba (Qwen) | Under test | |
   | 12 | Llama 4 Maverick | Meta | Under test | |
   | – | Gemini 4 Argon | Google | Judge | Spec S2: the judge's family is not tested, so no Gemini model is under test. Promotional pricing ends 30 Nov, the day results start; budget at full price. |
9. **Kappa labelling sample.** Proposal: about 40 questions × 3 models, drawn from verified tune questions only (labelling holdout items would let judge-prompt changes see the holdout), with every false-premise question and every answer that needs the judge to pick between options always included, since a random 40 could miss them. Citations in answers that abstain get no support label, because an abstention makes no claim for a quote to support. The judge pass must use the same rule.

### Next week
- **Wave-1 freeze Mon 23 Nov.** pnc009 and pnc010 fixed and re-verified, and the WCTQ list re-exported.
- **25 more questions by Wed 25 Nov**, verified before the results run, if decision 1 goes that way.
- **Results 30 Nov - 4 Dec.**
- Reranker (decision 5): setup written into the spec, then measured once on the tune questions.
- Look at the 10 tune questions whose gold chunk is not in the top 100 (gold chunk, 512-token cut, question wording).
- First real run on 5 tune questions, once the API key arrives.
- Judge points agreed; human labelling for kappa starts. It needs real model outputs (about 40 questions × 3 models), so it waits for the API keys.

---

## Week of 9 November 2026

**Summary**
- All 42 questions checked: 34 verified, 8 need small wording or rubric fixes (no gold values change).
- Corpus v1 locked with the Q3 10-Qs; leak checks clean.
- Quarter-filter fixed; dense recall held steady on the larger corpus (0.37 on last week's questions). C1 re-chunking deferred.
- Runner built and tested; first real run once API access is set up.
- Judge prompt drafted (`src/judge.py`); three open points below.
- Proposed: a 60-70 verified-question target (decision 4).

### Change since 2 November
Recall rows compare the same 27 tune questions both weeks (the two new KeyCorp questions are left out so the weeks are comparable).

| | 2 Nov | 11 Nov | Why |
|---|---|---|---|
| Questions / verified | 40 / 0 | 42 / 15 | key003, key004 added; Ciara verified Niharika's 15 |
| Corpus | 47 docs, 6,956 chunks | 53 docs, 10,868 chunks | Q3 10-Qs (corpus v1) |
| Dense recall@5, no filter (the gate metric) | 0.37 | 0.37 | Unchanged: the 10-Qs did not hurt dense retrieval |
| Dense recall@5, bank + quarter | 0.30 | 0.37 | Quarter-filter fix (wfc006, wfc010 recovered) |
| Hybrid recall@5, bank + quarter | 0.26 | 0.33 | Quarter-filter fix |
| BM25 recall@5, no filter | 0.19 | 0.11 | 10-Qs add many chunks with the same line items |
| Leak checks (3 removed-evidence questions) | clean | clean | Re-run on corpus v1 |
| Tests | 164 | 188 | Verification tool, quarter filter, runner |
| Runner | none | built, dry run only | Real run waits on API access |

With all 29 questions, dense no-filter recall@5 is 0.34: both new KeyCorp questions just miss (gold at rank 8 and 6).

### Done
- **Verification tool** (`src/verify.py`, Ciara): automatic pre-checks (V1-V6), a per-person worksheet, and a `mark` command that records results and logs them. Formula input names now match in 5 questions; no golds changed.
- **15/15 of Niharika's questions verified** (Ciara). The check caught a leak in mtb001-x (Q2 figure printed in MTB's Q3 10-Q), now fixed.
- **Corpus v1** (Ciara): Q3 10-Qs for 6 banks added and locked. RF's will follow once filed.
- **key003, key004** (Ciara): two KeyCorp Q3 questions, merged. key004's input names aligned with its formula; gold unchanged.
- **Quarter-filter fix** (`src/recall.py`, 6 tests): full-year and prior year-end questions now keep their evidence. wfc006 and wfc010 recovered (rank 4 and 3).
- **Recall on corpus v1** (53 docs, 10,868 chunks, 29 tune questions):

  | Method | No filter | Bank filter | Bank + quarter |
  |---|---|---|---|
  | BM25 | 0.10 | 0.17 | 0.21 |
  | Dense | 0.34 | 0.34 | 0.38 |
  | Hybrid | 0.24 | 0.28 | 0.31 |

  - Dense held at 0.37 on last week's 27 questions, despite 56% more chunks.
  - Dense + bank + quarter is now the best setup (0.38), from the filter fix.
  - Gate (0.80, no filter) not yet met. Most misses are outside the top 20, so C1 (re-chunking) comes before a reranker.
- **Leak checks:** all 3 removed-evidence questions clean on v1.
- **Runner** (`src/run.py`, 5 tests): retrieve → prompt → model → parse → log → score, resumable. Works end to end with a stand-in model; ready for a real model once the API key arrives.
- **Ciara's 27 questions checked** (Niharika, against the filing text): 19 verified, 8 need_fix. No gold value is wrong; the fixes are wording, rubric or scoring:
  - `accepted_answers` missing name variants: jpm004 ("AWM", "Asset and Wealth Management"), wfc004 ("Corporate & Investment Banking", "CIB"). K1 scores "&" and "and" as different words.
  - Basis not stated (GAAP vs taxable-equivalent NII): pnc001, wfc001 (corpus v1 adds WFC's TE figure, 12,591).
  - Rubric asks for more than the question, or names the smaller driver: jpm007, pnc005 (the Q2 $140mn PNC Foundation contribution is the larger part of the gap).
  - Wording / gold text: bac006 (cites the earnings call, not in the corpus), wfc008 (mixes total ACL +46 with ACL for loans +51).
  - Notes for each are in `data/questions/verification_log.csv`.
- **Judge prompt draft** (`src/judge.py`, 11 tests): four judge tasks, one label per citation or rubric item (spec J2): citation support (S1), rubric items (R1/R2), false premise (F1), and accepted-vs-rejected choice (K1a). The judge does not see the gold answer; prompts are versioned and hashed (S3). Humans label with the same instructions.
- **Tune questions for WCTQ** (`wctq/`, `scripts/export_wctq.py`): all 34 tune questions with every field (question, gold answer, evidence, inputs, rubric, perturbation), as CSV and JSONL. Holdout not included; WCTQ's reported score comes from the holdout only, and tune results are labelled as tuned-on. Fingerprint `a799c3a7b73b`; 7 questions still `needs_fix`, re-exported after the fixes.
- **Tests:** 199 pass (Windows, with filings).

### In progress
| Item | Owner |
|---|---|
| Fix the 8 needs_fix questions (notes in the verification log) | Ciara |
| Re-check the 8 after the fixes | Niharika |
| C1 re-chunking (deferred; C0 numbers above are the baseline) | Niharika |
| RF Q3 10-Q into the corpus when it is on EDGAR | Ciara |
| API access and spending cap (via James and Aryan) | Ciara |
| Judge prompt: agree the open points, then start human labelling for kappa | Ciara & Niharika |

### Ideas explored (reading only, nothing adopted)
Niharika looked at current retrieval and RAG methods for financial filings, to see which could help later. None is in the plan yet; any we adopt is written into the plan before it is measured (spec T3).
- **Retrieval:** the best result in a 2026 benchmark of ten methods on financial text-and-table documents (arXiv 2604.01733) was hybrid search followed by a cross-encoder reranker over 50-100 candidates, plus LLM-written chunk context at indexing time. This matches our C1-C3; contextual retrieval would be a new C4. HyDE did worse than plain dense search on numeric questions. Their recall@5 of about 0.82 is not comparable to ours: they retrieve among short documents, we retrieve one chunk out of 10,868.
- **Gold-context condition (most promising):** give the model exactly the gold evidence documents, no retrieval. Fin-RATE (2026) found models score far lower with RAG than with gold context, with retrieval the main bottleneck. A gold-context run would separate retrieval misses from reasoning errors (our error tags), and turn the failed retrieval gate into a measured gap. Cheap: no new retrieval code.
- **Agentic condition:** systems that plan, search and re-search. The WCTQ system already fills this role; comparing it with our fixed top-5 condition bears on the abstention question.
- **XBRL:** the 10-Qs are Inline XBRL, and the schema already has `xbrl_concept`. Possible uses: a free cross-check of 10-Q golds (in place of Compustat) and a non-LLM baseline for lookups. Earnings-release and non-GAAP figures are not tagged, so it covers only part of the set.
- **Code for calculations** (program-of-thought): lets the model compute in Python; would show whether calculation errors are arithmetic or input selection.
- **GraphRAG:** mixed results on financial reports and little fit for single-bank questions; not pursued.

Given 4-5 weeks left, the proposal is to consider only the gold-context condition, after verification and the first real run.

### Decisions needed
1. **Partial credit for scale errors** (open since 2 Nov).
2. **Retrieval below the gate** (open since 2 Nov): (a) report the fixed top-5 condition as a retrieval-limited baseline, or (b) C0-C3 on corpus v1. Proposal: (b), with C1 first, since dilution and truncation explain most misses.
3. **"&" vs "and" in categorical scoring:** add name variants per question (no spec change), or treat "&" as "and" in K1 normalisation (spec amendment, fixes all categorical questions at once).
4. **Judge open points:** (a) does "partial" citation support count as supported for the trustworthy rate (X4)? Proposal: no. (b) Judge model family: S2 requires a family not under test, which limits the choice once the model list is fixed. (c) Should the judge see the retrieved passages, or only the quote? Draft: quote only.

### Next week
- The 8 fixes re-checked, so all 42 are verified; holdout frozen.
- **New questions: Ciara and Niharika each write and push 15-20**, then verify each other's with `src/verify.py` (about 72-82 in total). New questions are assigned to tune or holdout with `src/split.py` before the PR, and fill the task types furthest behind the proposal (synthesis, quarterly comparison, calculation, abstention).
- WCTQ list re-exported after the fixes and the new questions.
- First real run on 5 tune questions once the API key arrives (`python src/run.py run --client <provider> --model <pinned id> --n 5`).
- Judge open points agreed; human labelling for kappa starts.
- BM25 + fixed-template baseline (proposal: "baselines first").

---

## Week of 2 November 2026

**Summary**
- Scoring rules are frozen (spec v1.0), and the 80/20 tune/holdout split and kappa thresholds are adopted.
- Retrieval is built and measured: the best method finds the gold evidence in the top 5 for 37% of tune questions, against a 0.80 gate. The gate fails.
- We found why: most misses are large table chunks where the answer row is diluted, plus a quarter-filter bug. Fixes are planned and pre-registered; a team decision is needed on how the benchmark handles imperfect retrieval.

### Decided at the 29 October meeting
- **Cross-team test:** the WCTQ system will answer our questions, rather than us only grading its finished brief. WCTQ needs a query interface for this.
- **Holdout:** keep about 20% of questions back for testing and tune on the other 80%. The held-out set has to be representative.
- **Judge agreement:** The team researches one kappe threshold and picks it before labelling.

### Done
- **80/20 split fixed** (`src/split.py`, `data/questions/split_v1.csv`). 8 holdout / 32 tune. The holdout covers all 7 banks and all 7 question types, includes 1 abstention and 1 false-premise question, and matches the authors' 5:3 share of the full set. Each perturbed question stays on the same side as the question it was made from, because `jpm014` asks the same question as `jpm001`. The split is deterministic, and its fingerprint (`dafaccd3939e`) is pinned by a test, so any change to the holdout shows up in a PR.
- **Kappa threshold proposal** (`docs/kappa_threshold.md`, spec J4-J7): κ ≥ 0.61 between the two humans first, then the same bar for judge vs. human on each item type, no more than 0.10 below human-human agreement, raw agreement ≥ 80%, with Gwet's AC1 reported alongside. It also estimates how many labels we need for the result to mean something: about 150-330 per item type for a ±0.15 CI.
- **Scoring spec v1.0 frozen** (`docs/scoring_spec.md`). Every open item is closed, so the rules are fixed before any model is run. Decisions: lookups use only the absolute half-digit tolerance, so a rounded answer can never pass (N2a; all 21 numeric golds already complied); an answer that names both the right and a wrong segment goes to the judge (K1a); a citation to a document the model was never shown is invalid (C6); the prompt no longer warns that a question may contain a false statement (F3, prompt v2); Ciara's J4-J7 and the 9b holdout rules are adopted as proposed; models are ranked by trustworthy-answer rate with tiers from paired tests (X5); new section 11 fixes the retrieval metrics and the gate (recall@5 ≥ 0.80 on tune questions).
- **Retrieval built** (`src/chunker.py`, `src/search.py`). The 47 filings are split into 6,956 chunks (2,278 of them table chunks). Tables are split between rows into parts of up to 1,500 characters, with the table's header rows repeated on each part; page headers and footers are dropped. Each chunk is indexed with its bank, document type and quarter, because tables rarely say which bank or quarter they belong to. Search can be BM25 (keywords), dense (bge-small embeddings) or hybrid (both, combined by reciprocal rank fusion), filtered by bank, quarter, or excluded documents.
- **Evidence and leak checks.** 55 of the 57 gold quotes for the tune questions fall inside a single chunk; jpm004's other two cross a chunk boundary. The three removed-evidence questions (jpm014, rf001-x, mtb001-x) leak nowhere.
- **First recall@5 measurement** (`src/recall.py`, 27 answerable tune questions; the holdout is not used). recall@5 = share of questions with at least one gold quote in the top 5 chunks.

  | Method | No filter | Bank filter | Bank + quarter |
  |---|---|---|---|
  | BM25 | 0.18 | 0.26 | 0.18 |
  | Dense | 0.37 | 0.37 | 0.30 |
  | Hybrid | 0.30 | 0.33 | 0.26 |

  No method reaches the 0.80 gate; the best is dense at 0.37 with no filter. BM25 is weak because question words ("net interest income", "Q3 2026") appear in hundreds of chunks. Hybrid scores below dense because BM25's weak ranking pulls it down. For numeric lookups, the printed gold number appears in a dense top-5 chunk for 8 of 12 questions (`answer@5` = 0.67), so strict quote-matching undercounts somewhat.
- **Diagnosis of the misses** (`src/diagnose_misses.py`, `src/check_tokens.py`):
  - **Where the gold ranks:** for dense's 17 misses, the gold chunk ranks 12-54 for 12 questions and 143-492 for 5. Even a perfect reranker over the top 100 would reach only 0.81, so a reranker alone is unlikely to pass.
  - **Main cause, dilution:** most gold chunks are table parts of 15-20 rows. The chunk's single embedding summarises all of them, so it represents the table's general topic, not the one row that answers the question.
  - **Truncation:** 704 of 6,956 chunks exceed the embedding model's 512-token limit, because numeric tables use about 2.2 characters per token, not the 4 we assumed. The end of those chunks is never embedded.
  - **Junk chunks:** heading-only and glossary chunks ("Loans", "ROTCE: Return on tangible common equity") outrank real content.
  - **Quarter-filter bug:** questions about a full-year outlook or a year-end figure (wfc006, wfc010, jpm010) map to a quarter with no documents, so the filter removes the correct evidence. This explains the drop with the quarter filter. Fix in progress.
- **Tests:** 164 pass.

### In progress
| Item | Owner |
|---|---|
| Record verification in the question file: set `verified_by` and `status: verified` on all 40 (currently empty / `draft` on every record) | Ciara & Niharika |
| More KeyCorp questions, Q3 first (2 of 40 so far) | Ciara |
| Fix the quarter-filter bug, with a test | Niharika |
| Q3 10-Qs into the corpus (corpus v1), re-lock, extend the removed-evidence exclusions | Niharika (4 Nov) |
| Runner: one model, 5 tune questions, end to end | Niharika |
| Judge prompt for citation support and rubric items | Ciara & Niharika |
| API access and spending cap (via James and Aryan) | Ciara to follow up |

### Decisions needed
1. **Keeping the holdout sealed:** the holdout questions and their answers sit in this repo. If WCTQ can read it, they aren't held out. Options: move the holdout to a private repo that only we and Stuart can see, or agree that WCTQ won't open those files.
2. **Partial credit for scale errors:** spec N5 still scores them as wrong (tagged `scale_error`). Keep that, or give partial credit?
3. **Retrieval is far below the 0.80 gate** (best: dense, 0.37), and the gate is not moved (spec T3). Options:
   (a) report the fixed top-5 condition as a retrieval-limited baseline;
   (b) try the pre-registered setups on corpus v1, compare them by no-filter recall@5 with paired tests, and report all of them. C0: the current setup. C1: chunks capped by tokens, smaller table parts with headers repeated, heading-only chunks merged. C2: C1 plus a reranker over the top 100. C3: C1 with a larger embedding model
   Proposal (Niharika): (b).

### Next week
- Verification recorded on all 40 questions, and the holdout frozen in whichever place we agree on.
- Corpus v1 with the Q3 10-Qs; leak check and quote-location check re-run.
- Quarter-filter fix; then C0-C3 measured on tune questions.
- First end-to-end run on 5 tune questions, if API access is in place.
- Human labelling starts once the judge prompt is ready.

---

## Week of 26 October 2026

### Done
- **Corpus locked.** 47 SEC documents for 7 banks (JPM, WFC, BAC, PNC, KEY, RF, MTB), Q2 and Q3 2026: 10-Qs, earnings releases, financial supplements and slide decks. Every file has a SHA-256 hash in `data/corpus_lock.csv`, so results can always be traced to the exact text the models saw.
- **Scoring spec drafted** (`docs/scoring_spec.md`, v0.1-draft). Every rule has an ID that the code and tests refer to.
- **Question schema v0.3** (`src/schema.py`). Every question record is validated with pydantic: misspelled fields are rejected, and every numeric gold answer must state a tolerance and the reason for it.
- **One validated question set.** 40 questions in `data/questions/pilot_v03.jsonl` (25 Ciara, 15 Niharika), covering all 7 banks including 2 KeyCorp questions: 11 extraction, 7 table interpretation, 6 calculation, 5 quarter-on-quarter, 3 synthesis, 6 abstention (3 removed-evidence), 2 false premise. All are still at `draft` status.
- **Gold evidence audited.** All 147 evidence quotes appear word for word in the filings (21 paraphrased quotes corrected). Five questions that relied on call transcripts, which are not in the corpus, were re-sourced to filings and slide decks.
- **Code-checkable scorers built and tested:** numeric accuracy (tolerance = larger of a relative margin and an absolute floor, so 0 bps golds still work), citation validity (C1-C5), abstention (A1-A3) and categorical answers (K1).
- **Run pipeline pieces.** Model output parser (`src/output_schema.py`), one versioned prompt template for all models (`src/prompts.py`), and an append-only per-call log (`src/runlog.py`) that records the full prompt, retrieved chunks, raw reply, tokens and cost, and lets a crashed run resume. 130 tests pass.

### In progress
| Item | Owner |
|---|---|
| Blind verification of every question (`verified_by` is empty on all records) | Ciara & Niharika |
| More KeyCorp questions (2 of 40 so far; no Q3 questions yet) | Ciara |
| Judge-based rules: citation support, false premise, rubric items | Ciara & Niharika |

### Decisions needed
1. **Tolerance on lookups:** the max(relative, absolute floor) rule is built and in spec N2/N3. Open: relative tolerance on lookup questions would accept rounded answers ("about $27.0 billion" for 27,036), which conflicts with rule N4. Proposal: relative tolerance for calculation questions only.
2. **Distractors in categorical answers:** "Auto, unlike Card Services" currently fails K1 because it names a rejected answer. Keep strict, or list only genuine wrong answers as rejected.
3. **Prompt hint:** the prompt tells models a question may contain a false statement. Realistic, but it makes false-premise questions easier. Keep, remove, or report both.
4. **Citations from memory:** quotes from documents the model never retrieved are currently tagged but counted valid.
5. **Judge agreement:** minimum Cohen's kappa before trusting the LLM judge (proposal: 0.6), set before labelling.
6. **Headline metric:** all-or-nothing "trustworthy answer" rate, or tiers.

### Next week
- Parse and chunk the filings (tables kept whole), build the vector and BM25 indexes, and measure recall@5 on the 40 questions.
- Judge prompt for citation support and rubric items; start human labelling for kappa.
- Runner for one model on 5 questions end to end, logged with `src/runlog.py`.
