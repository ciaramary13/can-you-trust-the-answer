# CYTA Weekly Updates

Newest week first. Each entry: what got done, what's in progress, what we need decided, and what's next.

---

## Week of 26 October 2026

### Done
- **Corpus locked.** 48 SEC documents for 7 banks (JPM, WFC, BAC, PNC, KEY, RF, MTB), Q2 and Q3 2026: 10-Qs, earnings releases, financial supplements and slide decks. Every file has a SHA-256 hash in `data/corpus_lock.csv`, so results can always be traced to the exact text the models saw.
- **Scoring spec drafted** (`docs/scoring_spec.md`, v0.1-draft). Rules for output format, numeric accuracy, citations, abstention, false premise, rubric items, judge validation and reporting, each with an ID that the code and tests refer to.
- **Numeric scorer built and tested.** Unit conversion, tolerance checks, and separate labels for scale errors (e.g. answering in billions when the filing prints millions) and missing answers.
- **Model output format built** (`src/output_schema.py`, this week). Every model answer is checked against one JSON format before scoring. Malformed answers are recorded as parse failures and kept in the results rather than dropped. 70 tests pass across the codebase.
- **Question set:** 26 drafted so far across extraction, calculation, table interpretation, quarter-on-quarter comparison, synthesis, abstention and false premise.

### In progress
| Item | Owner |
|---|---|
| Relative tolerance for all numeric questions | Ciara & Niharika |
| Upload the remaining 13 questions | Niharika |
| Merge the two question files into one schema, validated with pydantic | Niharika |
| KeyCorp questions (KEY documents are in the corpus; no KEY questions yet) | Ciara |
| Code rules for evaluation (citations, abstention, overall trustworthy score) | Ciara & Niharika |

### Decisions needed
1. **Tolerance:** pure relative tolerance fails for values at or near zero (one question has a gold answer of 0 bps). Proposal: accept an answer within the larger of a relative margin and a small absolute floor.
2. **Citations from memory:** should a correct quote count if the model never retrieved that document?
3. **Judge agreement:** the minimum Cohen's kappa we accept before trusting the LLM judge, set before labelling starts.
4. **Headline metric:** keep the all-or-nothing "trustworthy answer" rate, or rank models in tiers.

### Next week
- One canonical question file (~39 questions) that passes schema validation.
- Citation-validity and abstention scorers (spec sections 4 and 6), which need no further decisions.
- Second-person verification of each question (`verified_by` is currently empty on all records).
