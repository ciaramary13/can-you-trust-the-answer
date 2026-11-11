# CYTA Weekly Updates

---

## Week of 9 November 2026

**Summary**
- Ciara built the verification tool, verified all 15 of Niharika's questions, added the Q3 10-Qs (corpus v1) and wrote two KeyCorp Q3 questions. 42 questions; 15 verified.
- The quarter-filter bug is fixed, and the runner is written and tested end to end with a stand-in model. A real run still waits on API access.
- Retrieval on corpus v1 is still far below the 0.80 gate (best: dense, 0.34). Dense held steady on the new 10-Qs; BM25 got worse. Leak checks are clean.
- At 42 questions we are at a third of the proposal's ~125. Decision 4 below proposes a smaller target.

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
- **Verification tool** (`src/verify.py`, Ciara). Automatic pre-checks V1-V6 (document exists, inputs printed in their quotes, formula reproduces the gold, and so on), a per-person worksheet and a `mark` command that records the result in the question file and in `data/questions/verification_log.csv`. Input names in bac003, jpm007, jpm009, pnc003 and wfc002 now match their formula variables; no gold values changed.
- **15/15 of Niharika's questions verified by Ciara.** One fix: mtb001-x leaked, because MTB's Q3 10-Q prints Q2 other income as a comparative column under a label the quote-based leak check did not match. MTB-10Q-2026Q3 was added to its removed documents.
- **Corpus v1** (Ciara): Q3 2026 10-Qs for BAC, JPM, KEY, MTB, PNC and WFC added and locked. RF's Q3 10-Q was not on EDGAR on 6 Nov and still needs adding. jpm014 excludes JPM-10Q-2026Q3.
- **KeyCorp Q3 questions key003 and key004** (Ciara, branch `keycorp-q3`, now merged into this week's branch). key004 failed pre-check V3 because its input names did not match the formula; renamed, share count kept in thousands as printed. Gold unchanged (formula gives 22.56; gold 22.57, tolerance 0.04). Both are still `draft` and need Niharika's check.
- **Quarter-filter fix** (`filter_quarters` in `src/recall.py`, 6 new tests). Only quarter and year-to-date periods inside the corpus filter by quarter. Full-year outlooks (wfc006, jpm010) and prior year-end comparatives (wfc010) now use the bank filter only, instead of a quarter with no documents. A test checks the real question file: no quarter filter may exclude every gold document. With the fix, wfc006 and wfc010 move from not found in the top 20 to rank 4 and 3 (dense, bank + quarter); jpm010 is still missed with or without the filter.
- **Recall on corpus v1** (`results/recall_*_tune_2026-11-11.csv`): 53 documents, 10,868 chunks (3,503 tables), 29 answerable tune questions (27 + key003, key004).

  | Method | No filter | Bank filter | Bank + quarter |
  |---|---|---|---|
  | BM25 | 0.10 | 0.17 | 0.21 |
  | Dense | 0.34 | 0.34 | 0.38 |
  | Hybrid | 0.24 | 0.28 | 0.31 |

  Gate: best no-filter recall@5 is dense at 0.34 → FAIL. On the same 27 questions as 2 Nov, dense no-filter recall@5 is unchanged at 0.37, so the six 10-Qs did not hurt dense retrieval; the lower headline comes from the two new KeyCorp questions, which both miss narrowly (gold at rank 8 and 6). Dense with bank + quarter rises from 0.30 to 0.37 on those 27, from the quarter fix. BM25 got worse on v1 (no filter 0.19 → 0.10): the 10-Qs repeat the same line items, so keyword search ranks more distractors above the gold. 15 of dense's 19 misses have no gold chunk in the top 20 at all, so a reranker over the current candidates cannot recover them; that supports doing C1 (re-chunking) before C2.
- **Leak checks re-run on corpus v1:** jpm014, rf001-x and mtb001-x leak nowhere.
- **Runner** (`src/run.py`, 5 tests). Fixed top-5 condition: one retriever and k = 5 for every model, no filter, removed documents excluded for removed-evidence questions. Clients for OpenAI-compatible endpoints and Anthropic, plus a stand-in model that runs the whole pipeline at no cost. Every call is logged with `src/runlog.py` and a crashed run resumes. `score` re-scores a log without calling a model: abstention (A1), numeric (N) or categorical (K), citation validity (C1-C6). Judge-based dimensions are left for the judge pass.
- **Tests:** 187 pass.

### In progress
| Item | Owner |
|---|---|
| Verify Ciara's 27 questions (worksheet: `python src/verify.py worksheet --by niha`) | Niharika |
| C1: token-capped chunks, smaller table parts, heading-only chunks merged; measure against C0 (corpus v1, 11 Nov) | Niharika |
| RF Q3 10-Q into the corpus when it is on EDGAR | Ciara |
| API access and spending cap (via James and Aryan) | Ciara |
| Judge prompt for citation support and rubric items | Ciara & Niharika |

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
1. **Holdout sealing** (open since 2 Nov): private repo, or an agreement that WCTQ won't open the holdout files.
2. **Partial credit for scale errors** (open since 2 Nov).
3. **Retrieval below the gate** (open since 2 Nov): (a) report the fixed top-5 condition as a retrieval-limited baseline, or (b) C0-C3 on corpus v1. Proposal: (b), with C1 first, since dilution and truncation explain most misses.
4. **Question target.** The proposal says ~125; we have 42 with 4-5 weeks left, and every question needs a second person to check it. Proposal: target 60-70 verified questions, filling the task types furthest from their proposal targets (synthesis 3/15, quarterly comparison 5/20, calculation 7/25, abstention 6/20), and say in the report that this is a pilot-sized set.
5. **Process for new questions:** new questions go through `src/split.py` (not appended to the split file by hand) and the V1-V6 pre-check before the PR. key003/key004 were appended by hand to tune, which is allowed under the 9b rules but moves the split off exactly 80/20.

### Next week
- All 42 questions verified, and the holdout frozen in the agreed place.
- C1 (token-capped chunks, smaller table parts) measured against the C0 numbers above, with a paired test.
- First real run on 5 tune questions once the API key arrives (`python src/run.py run --client <provider> --model <pinned id> --n 5`).
- Judge prompt drafted; human labelling for kappa starts.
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