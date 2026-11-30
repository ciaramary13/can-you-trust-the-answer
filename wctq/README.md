# Tune questions for the WCTQ team

Exported 2026-11-30 from `data/questions/pilot_v03.jsonl` by `scripts/export_wctq.py`.
**100 tune questions**, list fingerprint `8e307209cabf` (changes whenever a question is added or edited).

## Files
- `tune_questions.jsonl`: one question per line, every field, exactly as in our question file.
- `tune_questions.csv`: the same records, one column per field. Nested fields (`gold`, `evidence`,
  `inputs`, `rubric`, `periods`, `companies`, `perturbation`) are JSON text inside the cell.

Field definitions: `src/schema.py` (question schema v0.3) and `docs/scoring_spec.md`.

## Ground rules
- These are the **tune** questions, with answers, for building and tuning your system.
  25 held-out questions are not shared; **the WCTQ score we report comes from the holdout only.**
  Any results on these tune questions are labelled as tuned-on, never compared as a test result.
- `status`: `verified` is final. `needs_fix` means the wording, rubric or accepted answers are being
  corrected (pnc009, pnc010); their gold values do not change. `draft` means the question has not been
  verified yet (bac013, citi008, citi009, citi010, gs009, hban008, jpm019, jpm020, key010, ms009, ms010, mtb008, mtb009, pnc012, pnc013, rf008, rf009, schw008, schw009, wfc013): **anything in it, including the gold answer, may still change.** Tune on
  verified questions only, or expect changes. We will re-export after verification.
- `perturbation.removed_doc_ids`: for removed-evidence questions, the documents the system must not use.
  The correct answer there is "insufficient evidence".

## Answer format (spec O1)
One JSON object per question:

```json
{"id": "bac004", "answer": "...", "value": null, "unit": null,
  "insufficient_evidence": false,
  "citations": [{"doc_id": "BAC-8K-2026Q3-EX993", "quote": "copied word for word, 20+ characters"}]}
```

- `value` and `unit` for numeric answers (units: USD, USD_mn, USD_bn, usd_per_share, pct, pp, bps, ratio, count).
- `doc_id` from our manifest (`data/manifest.csv`); its `wctq_doc_id` column maps your document ids to ours.
- Use only the corpus documents (`data/corpus_lock.csv`), not outside knowledge.

Contact: Niharika Madana, Ciara Wacker.
