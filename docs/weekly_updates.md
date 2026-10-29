# CYTA Weekly Updates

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