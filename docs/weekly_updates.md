# CYTA Weekly Updates

Newest week first. Each entry: what got done, what's in progress, what we need decided, and what's next.

---

## Week of 26 October 2026

### Done
- **Corpus locked.** 48 SEC documents for 7 banks (JPM, WFC, BAC, PNC, KEY, RF, MTB), Q2 and Q3 2026: 10-Qs, earnings releases, financial supplements and slide decks. Every file has a SHA-256 hash in `data/corpus_lock.csv`, so results can always be traced to the exact text the models saw.
- **Scoring spec drafted** (`docs/scoring_spec.md`, v0.1-draft). Every rule has an ID that the code and tests refer to.
- **One validated question set.** 40 questions in `data/questions/pilot_v03.jsonl`, all checked against a pydantic schema (`src/schema.py`, v0.3): 11 extraction, 7 table interpretation, 6 calculation, 5 quarter-on-quarter, 3 synthesis, 6 abstention (3 removed-evidence), 2 false premise. Ciara drafted 25; Niharika drafted 15 with AI assistance.
- **Gold evidence audited.** All 147 evidence quotes appear word for word in the filings (21 paraphrased quotes corrected). Five questions that relied on call transcripts, which are not in the corpus, were re-sourced to filings and slide decks.
- **Code-checkable scorers built and tested:** numeric accuracy (tolerance = larger of a relative margin and an absolute floor, so 0 bps golds still work), citation validity (C1-C5), abstention (A1-A3) and categorical answers (K1).
- **Run pipeline pieces.** Model output parser (`src/output_schema.py`), one versioned prompt template for all models (`src/prompts.py`), and an append-only per-call log (`src/runlog.py`) that records the full prompt, retrieved chunks, raw reply, tokens and cost, and lets a crashed run resume. 130 tests pass.

### Decisions needed
1. **Tolerance on lookups:** relative tolerance on lookup questions would accept rounded answers ("about $27.0 billion" for 27,036), which conflicts with rule N4. Proposal: relative tolerance for calculation questions only.
2. **Distractors in categorical answers:** "Auto, unlike Card Services" currently fails K1 because it names a rejected answer. Keep strict, or list only genuine wrong answers as rejected.
3. **Prompt hint:** the prompt tells models a question may contain a false statement. Realistic, but it makes false-premise questions easier. Keep, remove, or report both.
4. **Citations from memory:** quotes from documents the model never retrieved are currently tagged but counted valid.
5. **Judge agreement:** minimum Cohen's kappa before trusting the LLM judge (proposal: 0.6), set before labelling.
6. **Headline metric:** all-or-nothing "trustworthy answer" rate, or tiers.

### Next week
- Parse and chunk the filings (tables kept whole), build the vector and BM25 indexes, and measure recall@5 on the 40 questions.
- Judge prompt for citation support and rubric items; start human labelling for kappa.
- Runner for one model on 5 questions end to end, logged with `src/runlog.py`.