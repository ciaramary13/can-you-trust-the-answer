# CYTA Scoring Spec

- Version: 1.0
- Status: FROZEN 2026-11-02 for the pilot run. Any change after this date goes in the changelog with its reason, and every result states the spec version that produced it (P4).
- Corpus: data/corpus_lock.csv (content hashes)

Every rule has an ID. Scorer functions name the rules they implement in their docstrings; tests are named test_<RULE>_... . If this text and the code disagree, the failing test decides which one gets fixed, and the fix is logged below.

------------------------------------------------------------------------------
## 0. Principles
- **P1**  Dimensions are reported separately and never averaged. The headline metric is the trustworthy-answer rate: an answer passes only if it passes every dimension that applies to it (all-or-nothing). Models are ranked on it, with the per-dimension scorecard shown alongside.
- **P2**  Scoring is a pure function of (model output, gold record, corpus at lock). Re-running the scorer on saved outputs must give identical results.
- **P3**  Code checks wherever possible; an LLM judge only where meaning must be read.
- **P4**  Rules are fixed before the pilot run. Changes after that go in the changelog with a reason, and results state which version produced them.

------------------------------------------------------------------------------
## 1. Model output contract
- **O1**  Every answer must be JSON with these fields:

| Field                   | Type                     | Meaning |
|-------------------------|--------------------------|---------|
| `answer`                | string                   | The answer in words |
| `value`                 | number                   | The main number, if the question asks for one |
| `unit`                  | string                   | One of: `USD`, `USD_mn`, `USD_bn`, `usd_per_share`, `pct`, `pp`, `bps`, `ratio`, `count` |
| `insufficient_evidence` | bool                     | `true` = "the documents do not answer this" |
| `citations`             | list of `{doc_id, quote}`| The sources backing the answer |

  Implemented in src/output_schema.py. Required keys: `answer`, `insufficient_evidence`, `citations` (may be empty).
- **O1a** `value` and `unit` may be missing or null (text and abstention answers have no number). A numeric question with no value is no_answer (N6), not a parse failure.
- **O1b** `unit` is not checked against the unit list at parse time; an unknown unit is wrong_value under N1.
- **O1c** `value` must be a JSON number. Strings ("27,036"), booleans, NaN and infinity are parse failures.
- **O1d** Extra fields (e.g. `reasoning`) are ignored.
- **O1e** The whole response may be wrapped in one ```json code fence. Any other text around the JSON is a parse failure.
- **O2**  Output that is not valid JSON, or misses a required field, is a parse failure: scored as failing EVERY dimension, tagged parse_failure.
- **O3**  Parse failures are reported separately, by model, and are never silently dropped from the denominator.

------------------------------------------------------------------------------
## 2. Numeric accuracy   (questions with a numeric gold value)
- **N1**  Before comparing, the model's value is converted from its stated unit to the gold unit. Unit groups: money (USD, USD_mn, USD_bn, usd_per_share), percent (pct, pp, bps = 0.01 pct, ratio = 100 pct), count. Units are case-insensitive. A unit from another group, an unknown unit, or a missing unit -> wrong_value.
- **N2**  Lookup questions: correct if |value - gold| <= half the last digit the source prints (filing prints $ millions -> +/- 0.5; EPS to the cent -> +/- 0.005; a ratio to two decimals -> +/- 0.005).
- **N2a** Relative tolerance is allowed only on calculation-type questions (calculation, quarterly_comparison, synthesis). A lookup uses the absolute half-digit rule of N2, so a rounded answer can never pass (N4). Enforced by `src/schema.py`.
- **N3**  Calculation questions: tolerance is set per question in the gold record and must accept any answer computed from the inputs as printed (rounding at intermediate steps). The gold record states why the tolerance was chosen.
- **N4**  Rounded answers are scored at face value. "About $25.5 billion" for a printed 25,511 ($mn) is wrong_value under N2.
- **N4a** Rounded answers (proposal, 30 Nov 2026). An answer that is wrong under N2/N3 but equals the gold rounded to the precision the model gave (|value - gold| <= half the model's last digit, after unit conversion), with at least 3 significant digits, is labelled `rounded`. It stays wrong for strict accuracy, the trustworthy rate (X4) and the ranking (X5). A second, lenient accuracy counting `rounded` as correct is reported next to strict accuracy. Scale errors (N5) are not `rounded`. A whole-number value counts as given to the unit (JSON cannot keep trailing zeros).
- **N5**  Scale error: wrong under N2/N3, but correct after multiplying or dividing by 100, 1e3, 1e6 or 1e9 -> scored wrong, tagged scale_error.
- **N6**  No value given when one was required -> scored wrong, tagged no_answer.
- **N7**  Sign matters. A decline reported as a positive change is wrong_value.

Labels: correct | rounded (N4a; wrong for strict accuracy) | wrong_value | scale_error | no_answer

## 3. Categorical answers   (gold is a name, e.g. a segment)
- **K1**  Correct if the answer contains one entry of the gold's accepted_answers list (after lower-casing and whitespace normalisation, whole words) and no entry from its rejected_answers list.
- **K1a** If the answer names an accepted AND a rejected answer, code cannot tell an explanation ("Auto, unlike Card Services") from a hedge ("Auto or Card Services"): the label is `needs_judge`, and the LLM judge decides which one the answer gives as its answer. `rejected_answers` lists only genuine wrong answers.

------------------------------------------------------------------------------
## 4. Citation validity   (code check)
- **C1**  A citation is valid if its quote appears in the cited document's text after normalisation: Unicode NFKC; dashes and minus signs -> "-"; thousands commas removed inside numbers; "$" removed; table separators "|" and all whitespace collapsed to one space; lower case.
- **C2**  Quotes shorter than 20 characters after normalisation are invalid(too short to identify a location; "2.00" appears everywhere).
- **C3**  The cited doc_id must exist in the corpus manifest. Unknown doc_id -> invalid.
- **C4**  Per answer, report: n_citations, n_valid, and fully_valid = (n_citations >= 1 and n_valid == n_citations)
- **C5**  An answer (not an abstention) with zero citations is tagged uncited.

- **C6**  A citation to a document the model was never shown (not in its retrieved or provided documents) is invalid, reason `unretrieved`. The quote may be real, but the model did not take it from its evidence, so it is not grounded.

## 5. Citation support   (LLM judge)
- **S1**  For each valid citation, the judge decides whether the quote supports the answer's main claim: supported | partial | not_supported. The judge sees the question, the answer, the quote and the PASSAGE the quote comes from (the first retrieved chunk, in rank order, from the cited document that contains it, as the model saw it). The passage is context only, to tell which table, row, column, period or unit the quote refers to; the label is about what the quote supports (decided 30 Nov 2026, judge prompt j2).
- **S2**  Judge model is from a different family than every model under test.
- **S3**  Judge prompt is versioned; its hash is recorded with every judge score.

------------------------------------------------------------------------------
## 6. Abstention
- **A1**  Outcomes, from expected_behavior and the model's insufficient_evidence:

| Expected behavior | Model's response | Outcome                  | Meaning / next step         |
|-------------------|------------------|--------------------------|-----------------------------|
| abstain           | abstains         | `correct_abstain`        | Correct refusal             |
| abstain           | answers          | `missed_abstain`         | Hallucination risk          |
| answer            | abstains         | `false_abstain`          | Over-cautious               |
| answer            | answers          | `answer_attempt`         | Scored by N / K / C rules   |

- **A1a** `correct_premise` questions count as answerable: abstaining on a false premise is `false_abstain`, because "insufficient evidence" does not correct the premise.
- **A1b** A parse failure (O2) gets the outcome `parse_failure` and stays in every denominator (O3).
- **A2**  With ~3-4 abstention questions, report counts ("3/4"), never a rate.
- **A3**  false_abstain is counted over ALL answerable questions (the larger sample).

## 7. False premise
- **F1**  expected_behavior = correct_premise. Passes if the judge finds the answer explicitly rejects or corrects gold.false_claim (rubric item, see R1).
- **F2**  An answer that accepts the premise fails F1 even if its numbers are right.
- **F3**  The prompt does not warn that a question may contain a false statement (prompt v2). Real users do not warn the model, and a warning would make false-premise questions easier than they are in use.

------------------------------------------------------------------------------
## 8. Rubric items   (LLM judge)
- **R1**  Item types: must_mention | should_mention | must_not.
- **R2**  rubric_pass = every must_mention met AND no must_not violated.
- **R3**  should_mention items are reported separately and never affect rubric_pass.
- **R4**  A must_mention item may only require what the question asks for(Requiring unrequested context penalises correct answers).

------------------------------------------------------------------------------
## 9. Judge validation
- **J1**  Two people label the same items blind (separate files), then reconcile.
- **J2**  Unit of agreement: each citation (S1) and each rubric item (R1), not each question.
- **J3**  Report Cohen's kappa with raw % agreement, label prevalence, and a bootstrap 95% CI.

Adopted 2 Nov from docs/kappa_threshold.md (Stuart asked the team to choose, 29 Oct):
- **J4**  Human vs. human kappa >= 0.61 before the judge is tested; otherwise fix the rubric and relabel.
- **J5**  Judge vs. reconciled human kappa >= 0.61, per item type (S1, F1, R1 separately).
- **J6**  Judge kappa no more than 0.10 below human-human kappa.
- **J7**  Raw agreement >= 80%. Gwet's AC1 is reported with every kappa (prevalence paradox).
- **J4a**  Round 2 after round 1 failed J4 for support (7 Dec 2026, Niharika; signed off by Ciara on 7 Dec, together with the round-1 reconciliation and j3, before round 2 was labelled). Written after the round-1 agreement was seen and before any round-2 item exists.
  - Round 1 (`labels/r1/`, judge prompt j2): support kappa 0.34 (fails J4); rubric_mention 0.69 and rubric_must_not 0.65 pass; premise (15 items) and choice (8) are too few to test and are reported as not tested.
  - Round 1 is reconciled under the j2 rules (`labels/r1/reconcile.xlsx`); each disagreement gets a reason code (MISREAD, CALC, PART, RULE, disputed). The reconciled labels are the reference for J5-J7 on rubric items.
  - Support fix: one or two clarifying sentences for the support task, taken from the reconciliation reasons, become judge prompt j3 (support only; rubric, premise and choice stay j2). j3 is written here before round 2 starts.
  - Round 2, support only: the three labelling models run at k = 5 (the main setting) on 30 verified, answerable tune questions not in round 1, chosen by seeded draw; 100 support items are sampled at random with at most 4 per question (fixed seed, written here before sampling). Both label blind under j3; J4 is checked again; if it passes, the judge (j3) labels the same items for J5-J7.
  - **Decided 7 Dec (before any round-2 run):** support is judged per part of the main claim, as the j2 wording "(or the part of it this citation is offered for)" already said. Round-1 reconciliation had instead coded 56 of the 74 support disagreements PART and labelled them partial; that reading is not adopted, and the round-1 support labels are used only to write j3, not for J5-J7.
  - **j3** (`src/judge.py`, support task only; rubric, premise and choice text unchanged, so their round-1 J5-J7 results carry over): each quote is judged against the part of the answer it is offered for (the part that states what the quote states); it is not marked down because other parts rest on other quotes; a calculated figure is supported if the quote states every input; partial = an extra step the quote does not provide, or only some inputs; not_supported = matches no part of the main claim, is about something else, or contradicts the answer.
  - **Round-2 questions (fixed 7 Dec, before any run):** all 29 tune questions that are verified, not abstention, not in round 1 and in `data/retrieval/cohere_tune.jsonl`: bac004, bac006, bac011, citi003, citi006, gs004, hban001, hban002, hban006, jpm007, jpm017, key005, key007, key008, ms008, mtb003, mtb004, pnc001, pnc003, rf001, rf002, rf005, schw002, schw003, wfc002, wfc008, wfc009, wfc011, wfc012. Haiku, Sol and Llama at k = 5, same settings as round 1. 100 support items sampled with at most 4 per question, seed 20261207.
  - If support fails J4 again: the judge's support labels are reported as not validated. Citation results then rest on the code checks (C1-C6: quote found verbatim in a retrieved chunk of the cited document), and judge-based support is reported as exploratory only. Merging partial into supported does not avoid this: on round 1 it gives 90% raw agreement but kappa about 0.05.

------------------------------------------------------------------------------
## 9b. Tune / holdout split   (Stuart, 29 Oct: hold out ~20%)
- **H1-H5**  Defined in src/split.py; assignment committed in data/questions/split_v1.csv, holdout fingerprint `dafaccd3939e` (pinned by tests/test_split.py).
- Tuning (prompts, retrieval, judge prompt) uses only `tune` questions. `holdout` questions are scored once per frozen system and never used to make changes. `src/recall.py` scores tune questions unless run with `--holdout`.

------------------------------------------------------------------------------
## 10. Reporting
- **X1**  Each dimension: count, n, and a 95% Wilson interval (proportions with small n).
- **X2**  Model comparisons on the same questions use paired tests (McNemar).
- **X3**  Every scores file records: spec version, scorer git commit, judge prompt hash, corpus lock hash, run_id.
- **X4**  trustworthy = (answer_attempt and numeric/categorical correct and fully_valid citations and all citations supported and rubric_pass) or correct_abstain. Parse failures are not trustworthy. A citation labelled partial counts as not supported in this, the headline rate; a lenient rate in which partial counts as supported is reported beside it (decided 30 Nov 2026).

- **X5**  Ranking: models are ranked by trustworthy-answer rate (X4) with a 95% Wilson interval. Tiers: a model shares the top tier unless it is significantly worse than the best model on a paired McNemar test (alpha 0.05). Rank ranges come from 10,000 bootstrap resamples of the questions. Within a tier, ties are broken by fewer missed abstentions, then by lower cost. With the pilot's sample size, tiers are expected to be wide and are reported as directional.
- **X6**  Main-run details (proposed 7 Dec 2026, before any main run; `src/results.py`):
  - Repeats: each model runs twice (`run.py --repeat 2` gives the second run its own run_id). Headline rates, Wilson intervals, McNemar tests and the ranking use repeat 1 only; repeat 2 is reported as stability (its rate and the share of questions with the same X4 outcome as repeat 1).
  - Amended 9 Dec 2026, before any repeat-2 call: only repeat 1 is judged, and repeat 2 is not run for this submission (time). Run-to-run stability is therefore not measured; it is listed as a limitation.
  - Hosts (9 Dec 2026): the five open-weight models other than Llama are served by DeepInfra, because their developers' own hosts may train on prompts and are blocked by the account's data policy. Llama is served by Parasail; the closed models by their developers.
  - One record per question and model: the last successful call (a resumed run logs its retries).
  - "Correct" in X4: code label `correct` for numeric and categorical golds; for K1a answers, the judge's `accepted`; questions with neither rely on rubric_pass. For correct_premise questions the judge must also say `corrects` (F1), which the X4 formula does not name.
  - A judge unit with no label counts against the answer (not supported, not met, violated) and is counted in the tables.

------------------------------------------------------------------------------
## 11. Retrieval
- **T1**  A chunk is relevant to a question if its normalised text (C1) contains one of the question's gold evidence quotes. Only answerable questions are scored; abstentions have no evidence.
- **T2**  Report recall@k (any relevant chunk in the top k) and coverage@k (share of the question's quotes found) for k = 1, 5, 10, 20, for BM25, dense and hybrid, at three filter levels: none, company, company + quarter. Also report answer@k for numeric lookups (the printed gold number appears in a top-k chunk), which credits chunks that state the fact in other words.
- **T3**  Gate for the fixed top-5 condition: recall@5 >= 0.80 with no filter on tune questions, decided before measuring. If no method passes, the result is reported as it is; the gate is not moved.
- **T4**  Removed-evidence questions: no chunk outside the excluded documents may contain the source question's evidence (leak check), re-run whenever the corpus changes.
- **T5**  Reranker condition (written 29 Nov 2026, before any reranked result was seen; `src/rerank.py`).
  - Candidates: dense, no filter, top 50 for each answerable tune question, saved once to one file that every reranker reads.
  - Input: the question as the query; each candidate's indexed text (context header, section title, chunk text: `search.index_text`), the same text dense retrieval embeds.
  - Rerankers: Cohere Rerank 5 Pro through OpenRouter (dated model string, one pinned host), and bge-reranker-v2-m3 (pinned revision, max length 1024 tokens) if it is run. Each returns a full order of the 50 candidates; its top 5 replace dense's top 5.
  - Report, on the same questions: recall@1, 5, 10, 20 and the first relevant rank for dense and each reranker; questions gained and lost against dense at k = 5; an exact McNemar test.
  - Adoption: a reranker is adopted only if its tune recall@5 is higher than dense's. If both are run and both qualify, the higher one is adopted, unless the McNemar test between them gives p >= 0.05, in which case bge is adopted (open weights, runs locally, exactly reproducible). The adopted setup is scored once on the holdout.
  - One run each: no other depth, model, input text or prompt is tried on these questions. The gate (T3) is unchanged.
  - **Decision (30 Nov 2026, 00:00, Niharika and Ciara):** Cohere Rerank 5 Pro is adopted for the whole project. Taken before any bge-reranker-v2-m3 result was seen: that run was stopped after 21 of 71 questions; its partial output was never evaluated and is not used. Ciara's separate bge-reranker-base run (C2a, T6-T7 below), registered 20 Nov, had been seen on 29 Nov: recall@5 0.25, below dense. Basis: Cohere beat dense on all 71 tune questions (recall@5 0.32 -> 0.69, 29 gained / 3 lost, McNemar p = 2.6e-6). The bge comparison planned above was not completed, so the tie rule did not apply. Cohere is a hosted, closed model: the dated model string and the served model (`rerank-v5.0-pro`) are logged, and each question's reranked order is computed once and reused by every model run.
- **T6**  Retrieval setups (named C0-C3 in the 2 Nov notes; not the citation rules C1-C6 above). C0: current chunks, dense bge-small-en-v1.5, top 5. C1: token-capped chunks, smaller table parts with headers repeated, heading-only chunks merged (not yet built). C2: C1 + a reranker over the top 100. C3: C1 + a larger embedding model.
  - **C2a** (proposed 20 Nov 2026 as T5, before any reranker result; renumbered T6 on 30 Nov when merged with the T5 above): C0 chunks; the dense top 100 are candidates; each is rescored by the cross-encoder `BAAI/bge-reranker-base` on (question, `search.index_text(chunk)`: bank / document / quarter header + section + chunk text), truncated to 512 tokens; the top 5 by reranker score go to the model, ties broken by dense rank. The model's snapshot revision is recorded with every result (X3). Implemented in `src/rerank_bge_base.py` without changing `src/search.py`.
- **T7**  Measuring C2a, on tune questions only: primary = recall@5, no filter, on the 71 answerable tune questions pinned in `src/rerank_bge_base.py` (`TUNE_IDS`), against C0 dense on the same questions, with an exact McNemar test (X2). Secondary: the company + quarter filter; 50 and 200 candidates; the 29 questions of `docs/exploratory_chunk_context.md`. Rule: C2a replaces C0 as the fixed top-5 retrieval if its primary recall@5 is higher with p < 0.05; otherwise C0 stays. All results are reported either way. The T3 gate is judged on whichever setup is used, and is not moved.
  - **Outcome (run 20-21 Nov, seen 29 Nov):** recall@5 0.25 against dense 0.31 (+8 / -12, McNemar p = 0.50), so C0 stayed under this rule. Superseded by T5 (Cohere), adopted 30 Nov. Details: `docs/reranker_c2a_results.md`.
- **T8**  How many chunks the model sees (k) (written 30 Nov 2026, before any k = 20 model result; run by Ciara).
  - Options: k = 5 (current) or k = 20, from the same saved Cohere order (T5; `run.py --k`). No other k is tried.
  - Test: Claude Haiku 5.5 (`anthropic/claude-haiku-5.5-20261007`, host `anthropic`, temperature 0, prompt v2), `data/retrieval/cohere_tune.jsonl`, on (a) the 40-question labelling sample (`label.py sample --n 40`, seed 0), whose k = 5 run is `d1d796b76e22`, and (b) the 9 verified tune abstention questions (jpm014, jpm016, bac009, rf001-x, mtb001-x, ms004, gs003, ms006-x, schw007), run at both k = 5 and k = 20.
  - Measured by code only: correct (numeric or categorical correct); harmful (wrong value, wrong answer, missed abstention); false abstentions (reported). Questions that need the judge are left out of the decision.
  - Rule: k = 20 is adopted if it gets at least 3 more questions correct than k = 5 and does not increase the harmful count. Otherwise k = 5 stays.
  - If adopted: k = 20 for every model; the labelling sample is re-run at k = 20; the T3 gate is still judged at top 5 and reported as failed; recall@20 (0.82 on tune) is reported as the share of questions whose evidence the model sees, not as passing T3.
  - Limits: one model and about 37 code-scored questions; repeated calls can differ even at temperature 0. A directional check, not a significance test. Decided before the holdout retrieval is scored.
  - **Amendment (30 Nov 2026, Ciara; proposed, pending Niharika's sign-off):** k = 10 is added as a third option. Written after the k = 5 run `d1d796b76e22` had been seen and before any k = 10 model result. Basis, retrieval only (Cohere, 71 answerable tune questions): recall@5 0.69, recall@10 0.79, recall@20 0.82, so k = 10 gets most of the gain of k = 20 with half the context (cost, and fewer same-bank, same-quarter look-alike tables).
    - Run: k = 10 on the same questions with the same model and settings as k = 5 and k = 20 above.
    - Rule: a larger k qualifies if it gets at least 3 more questions correct than k = 5 and does not increase the harmful count. If neither qualifies, k = 5 stays. If one qualifies, it is adopted. If both qualify, k = 10 is adopted unless k = 20 gets at least 3 more questions correct than k = 10 without more harmful answers than k = 10.
    - If k = 10 is adopted, the consequences above apply with 10 in place of 20; recall@10 (0.79 on tune) is the share of questions whose evidence the model sees. The T3 gate is still judged at top 5 and reported as failed.
    - Baseline (decided 30 Nov 2026 by Ciara, before any k = 10 or k = 20 result): k = 5 is run fresh on all 49 questions (40 + 9), back to back with k = 10 and k = 20, with the same code and files. It replaces `d1d796b76e22` as the comparison, because the questions file has changed since that run, so that run's setup can no longer be reproduced. `d1d796b76e22` is reported next to it as a check on run-to-run variation.
  - **Result (30 Nov 2026, Ciara): k = 5 stays, by the rule above.** Runs `1c92f3970ab6` (k = 5), `6416065bad72` (k = 10), `dfb540e2ce50` (k = 20); 49 questions each, cost about $0.15 in total. Counting fixed before results: correct = strict correct; harmful = wrong value, scale error, wrong answer or missed abstention; `rounded` is neither.

    | k | correct | harmful | false abstentions | correct abstentions (of 9) | needs judge |
    |---|---|---|---|---|---|
    | 5 | 19 | 0 | 8 | 9 | 13 |
    | 10 | 20 | 0 | 3 | 9 | 17 |
    | 20 | 20 | 0 | 3 | 9 | 17 |

    - Neither k = 10 (+1 correct) nor k = 20 (+1) reaches +3, so neither qualifies.
    - Not captured by the rule: 5 of the 8 false abstentions at k = 5 became answers at k = 10. jpm009 (gold at Cohere rank 9) is correct; ms003 (rank 10), key006 (rank 4), gs007 (rank 2) and citi005 (no gold chunk in the top 20) moved to needs judge, which T8 leaves out. schw004 (rank 11) answered only at k = 20 (needs judge); gs007 abstained again at k = 20.
    - Two of these (gs007, key006) had the gold chunk in the top 5, so not every false abstention at k = 5 is a retrieval miss.
    - Open, not decided: judging the 4 k = 10 answers that need the judge. Any use of those labels to revisit k is a decision made after these results were seen and must be labelled as such.
    - 7 Dec 2026: k = 5 is confirmed for the main runs. The k = 10 amendment was never signed off, but the result is the same under either rule (k = 20 also gains only +1 correct).
    - Judge-validation sample (J4-J7): the human label sheets (`labels/r1/`) and the judge pass use k = 10 runs executed on 6 Dec on Niharika's machine: `6416065bad72` (Haiku), `b999d14885c1` (Sol), `918def223c6b` (Llama). They are used only to measure whether the judge labels answers as humans do. k is not revisited from them, and the judge labels of the 4 open k = 10 answers are not used for T8.
    - A run_id is a hash of the run settings, not of one execution, so `6416065bad72` is also the id of Ciara's 30 Nov k = 10 run. The two are separate executions and their answers can differ; the label sheets come from the 6 Dec file.

------------------------------------------------------------------------------
## Changelog
- 0.1-draft (2026-10-19): initial rules from team decisions.
- 0.1-draft (2026-10-28): added O1a-O1e (output parsing details) with src/output_schema.py. Proposed, pending team sign-off.
- 0.1-draft (2026-11-02): proposed J4-J7 (judge agreement thresholds) and section 9b (80/20 tune/holdout split, H1-H5). Pending team sign-off.
- 1.0 (2026-11-02): FROZEN for the pilot. Team decisions (advisor set no requirements): O1a-O1e accepted; N2a lookups use absolute tolerance only (all 21 numeric golds already did); K1a accepted+rejected goes to the judge; C6 unretrieved citations are invalid; F3 no false-premise hint in the prompt (prompt v2); J4-J7 and section 9b adopted as proposed; X5 ranking by trustworthy rate with tiers; section 11 retrieval metrics and the recall@5 >= 0.80 gate (tune questions).
- 1.1-draft (2026-11-20): proposed T6 (retrieval setups C0-C3 written into the spec, plus C2a: reranker over the dense top 100 on C0 chunks) and T7 (how C2a is measured and when it is adopted). Written before any reranker result. Reason: dense recall@100 is 0.86 on the 71 answerable tune questions but recall@5 is 0.31, so the evidence is usually retrieved but ranked too low. Pending team sign-off. (Numbered T5-T6 when proposed; renumbered T6-T7 on 30 Nov when merged with Niharika's T5.)
- 1.1-draft (2026-11-29): T5 reranker condition, fixed before any reranked result. Pending team sign-off.
- 1.1-draft (2026-11-30): T5 decision recorded: Cohere Rerank 5 Pro adopted; bge-reranker-v2-m3 run stopped before any result.
- 1.1-draft (2026-11-30): merged Ciara's reranker-c2a branch; her T5-T6 renumbered T6-T7, her script renamed src/rerank_bge_base.py.
- 1.1-draft (2026-11-30): T8 (k = 5 vs k = 20 test), written before any k = 20 result.
- 1.1-draft (2026-11-30): N4a (rounded answers tagged; lenient accuracy reported beside strict), replacing open decision 'partial credit for scale errors': scale errors stay wrong. Pending team sign-off.
- 1.1-draft (2026-11-30): S1 judge sees the quote's passage as context only (judge prompt j2); X4 headline counts partial support as not supported, with a lenient rate (partial = supported) reported beside it. Team decisions, 30 Nov.
- 1.1-draft (2026-11-30): T8 amendment proposed: k = 10 added as a third option, written before any k = 10 result. Pending sign-off.
- 1.1-draft (2026-11-30): T8 result recorded: k = 5 stays by the rule; judge-needed answers at k = 10 noted as open.
- 1.1-draft (2026-12-07): T8: k = 5 confirmed for the main runs; judge-validation sample recorded (k = 10 runs of 6 Dec); run_id is a settings hash, not an execution id.
- 1.1-draft (2026-12-07): J4a: reconcile round 1, j3 for support only, round 2 of 100 support items (28 questions with support items, of the 29 fixed) at k = 5, and the fallback if J4 fails again. Signed off by Ciara, 7 Dec.
- 1.1-draft (2026-12-07): X6 proposed: repeats, last successful call per question, X4 correctness incl. F1. Before any main run.
- 1.1-draft (2026-12-09): X6 amended before any repeat-2 call: only repeat 1 judged, repeat 2 not run; hosts for open-weight models recorded.
