# CYTA Weekly Updates

Newest week first. Each entry: what got done, what's in progress, what we need decided, and what's next.

---

## Week of 26 October 2026

### Done
- **Corpus locked.** 47 SEC documents for 7 banks (JPM, WFC, BAC, PNC, KEY, RF, MTB), Q2 and Q3 2026: 10-Qs, earnings releases, financial supplements and slide decks. Every file has a SHA-256 hash in `data/corpus_lock.csv`, so results can always be traced to the exact text the models saw.
- **Scoring spec drafted** (`docs/scoring_spec.md`, v0.1-draft). Rules for output format, numeric accuracy, citations, abstention, false premise, rubric items, judge validation and reporting, each with an ID that the code and tests refer to.
- **Numeric scorer built and tested.** Unit conversion, tolerance checks, and separate labels for scale errors (e.g. answering in billions when the filing prints millions) and missing answers.
- **Model output format built** (`src/output_schema.py`, this week). Every model answer is checked against one JSON format before scoring. Malformed answers are recorded as parse failures and kept in the results rather than dropped. 70 tests pass across the codebase.
- **Question schema v0.3** (`src/schema.py`, with 13 tests). Every question record is validated with pydantic: misspelled fields are rejected, and every numeric gold answer must state a tolerance and the reason for it.
- **One question file:** 40 questions in `data/questions/pilot_v03.jsonl` (25 Ciara, 15 Niharika), all validated against schema v0.3. Extraction 11, table interpretation 7, calculation 6, abstention 6, quarter-on-quarter comparison 5, synthesis 3, false premise 2. They cover all 7 banks, including 2 KeyCorp questions. All are still at `draft` status.

### In progress
| Item | Owner |
|---|---|
| Tolerance rule (see decision 1): built on branch `schema-v03`, not yet merged; spec rules N2/N3 still describe the old rule | Niharika |
| More KeyCorp questions (only 2 of 40 so far) | Ciara |
| Code rules for evaluation (citations, abstention, overall trustworthy score) | Ciara & Niharika |

### Decisions needed
1. **Tolerance:** pure relative tolerance fails for values at or near zero (one question has a gold answer of 0 bps). Proposal: accept an answer within the larger of a relative margin and a small absolute floor. This is now what the question schema expects (`tolerance.rel` and `tolerance.abs`), and Niharika's scorer change implements it. It needs sign-off before it is merged and written into the spec.
2. **Citations from memory:** should a correct quote count if the model never retrieved that document?
3. **Judge agreement:** the minimum Cohen's kappa we accept before trusting the LLM judge, set before labelling starts.
4. **Headline metric:** keep the all-or-nothing "trustworthy answer" rate, or rank models in tiers.

### Next week
- Merge the tolerance change and update spec rules N2/N3 to match.
- Citation-validity and abstention scorers (spec sections 4 and 6), which need no further decisions.
- Second-person verification of each question (`verified_by` is currently empty on all records).
