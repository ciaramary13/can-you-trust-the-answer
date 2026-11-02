# CYTA Weekly Updates

---

## Week of 2 November 2026

### Decided at the 29 October meeting
- **Cross-team test:** the WCTQ system will answer our questions, rather than us only grading its finished brief. WCTQ needs a query interface for this.
- **Holdout:** keep about 20% of questions back for testing and tune on the other 80%. The held-out set has to be representative.
- **Judge agreement:** Stuart did not set a kappa threshold. The team researches one and picks it before labelling.

### Done
- **80/20 split fixed** (`src/split.py`, `data/questions/split_v1.csv`). 8 holdout / 32 tune. The holdout covers all 7 banks and all 7 question types, includes 1 abstention and 1 false-premise question, and matches the authors' 5:3 share of the full set. Each perturbed question stays on the same side as the question it was made from, because `jpm014` asks the same question as `jpm001`. The split is deterministic, and its fingerprint (`dafaccd3939e`) is pinned by a test, so any change to the holdout shows up in a PR.
- **Kappa threshold proposal** (`docs/kappa_threshold.md`, spec J4-J7): κ ≥ 0.61 between the two humans first, then the same bar for judge vs. human on each item type, no more than 0.10 below human-human agreement, raw agreement ≥ 80%, with Gwet's AC1 reported alongside. It also estimates how many labels we need for the result to mean something: about 150-330 per item type for a ±0.15 CI.

### In progress
| Item | Owner |
|---|---|
| Blind second-person check of all 40 questions (`verified_by` still empty) | Ciara & Niharika |
| More KeyCorp questions, Q3 first (2 of 40 so far) | Ciara |
| Parse and chunk the filings, build the indexes, measure recall@5 | Niharika |
| Runner: one model, 5 tune questions, end to end | Niharika |
| Judge prompt for citation support and rubric items | Ciara & Niharika |
| API access and spending cap (via James and Aryan) | Ciara to follow up |

### Decisions needed
1. **Sign off on the holdout and kappa proposals** (spec 9b and J4-J7).
2. **Keeping the holdout sealed:** the holdout questions and their answers sit in this repo. If WCTQ can read it, they aren't held out. Options: move the holdout to a private repo that only we and Stuart can see, or agree that WCTQ won't open those files.
3. **Carried over:** relative tolerance on lookup questions (conflicts with rule N4), partial credit for scale errors (spec N5 still scores them as wrong), the prompt's false-premise hint, and the headline metric.

### Next week
- All 40 questions verified by a second person, and the holdout frozen in whichever place we agree on.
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