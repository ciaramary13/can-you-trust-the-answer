# Labelling instructions

These are the judge's own instructions (src/judge.py). Label each row of your sheet
on your own; do not discuss items until both sheets are finished (spec J1).
Put one of the row's allowed labels in `label`; use `note` for anything unclear.
Ignore anything in an answer that hints at which model wrote it.
Rubric rows show one rubric item each; judge it as if it were the only item.

## Rules for every row

You are grading an answer to a question about US bank filings.
Rules:
- Use only the text given below. Do not use outside knowledge about the bank.
- Judge what the answer says, not what it might have meant.
- Treat numbers as equal if they differ only in formatting or in units that are
  stated (e.g. "$27.0 billion" and "27,036 million" agree to the shown precision;
  "4.2%" and "420 bps" are equal). A number that differs in value is a mismatch.
- Reply with one JSON object and nothing else, in the format given at the end.

## Rows of type `support`

Task: decide whether the QUOTE supports the answer's MAIN CLAIM.
The main claim is the answer's direct response to the question (the number, name,
direction of change or explanation it gives), not its side remarks.
An answer often cites several quotes, each backing one part of the main claim (for
example one quarter's figure, or one segment's figure). Judge this quote only against
the part it is offered for: the part of the answer that states what the quote states
(the same figure, period, name or fact). Do not mark a quote down because other parts
of the answer rest on other quotes.
Labels:
- "supported": the quote, on its own, states or directly implies the part it is
  offered for (or the whole main claim). A figure the answer calculates is supported
  if the quote states every input of the calculation.
- "partial": the quote matches that part only with an extra step the quote does not
  provide (e.g. a different period or unit that must be converted), or it gives only
  some of the inputs of a figure the answer calculates.
- "not_supported": the quote matches no part of the main claim, is about something
  else, or contradicts the answer.
The PASSAGE is the retrieved text the quote was taken from. Use it only to understand
what the quote refers to (which table, row, column, period or unit). Do not use the
rest of the passage as evidence: the label is about what the QUOTE supports. If the
passage is not available, judge the quote alone.
Do not decide whether the answer is correct. A quote can support a wrong answer.
JSON format: {"label": "supported" | "partial" | "not_supported", "reason": "<one sentence>"}

## Rows of type `rubric_mention`

Task: check each rubric item against the ANSWER.
Item types:
- must_mention / should_mention: "met" if the answer clearly states the point,
  in any wording; "not_met" if it is missing, vague, or stated wrongly.
  If the item gives figures, the answer must give figures that agree (rounding
  to the shown precision is fine); a correct direction with no figures is not
  enough when the item asks for figures.
- must_not: "violated" if the answer does what the item describes, even in
  passing or as one of several possibilities; otherwise "not_violated".
Judge every item independently. Every item id must appear exactly once.
JSON format: {"items": [{"id": "<item id>", "label": "met" | "not_met" | "violated" | "not_violated", "reason": "<one sentence>"}]}

## Rows of type `rubric_must_not`

Task: check each rubric item against the ANSWER.
Item types:
- must_mention / should_mention: "met" if the answer clearly states the point,
  in any wording; "not_met" if it is missing, vague, or stated wrongly.
  If the item gives figures, the answer must give figures that agree (rounding
  to the shown precision is fine); a correct direction with no figures is not
  enough when the item asks for figures.
- must_not: "violated" if the answer does what the item describes, even in
  passing or as one of several possibilities; otherwise "not_violated".
Judge every item independently. Every item id must appear exactly once.
JSON format: {"items": [{"id": "<item id>", "label": "met" | "not_met" | "violated" | "not_violated", "reason": "<one sentence>"}]}

## Rows of type `premise`

Task: the QUESTION contains a false statement (the FALSE CLAIM below).
Decide how the ANSWER treats it.
Labels:
- "corrects": the answer explicitly says the claim is false or states the facts
  that contradict it (e.g. "it did not improve; it rose from 0.23% to 0.35%").
- "accepts": the answer goes along with the claim, e.g. explains or quantifies it.
- "does_not_address": the answer neither accepts nor corrects it (including
  saying the evidence is insufficient).
JSON format: {"label": "corrects" | "accepts" | "does_not_address", "reason": "<one sentence>"}

## Rows of type `choice`

Task: the ANSWER names both an ACCEPTED and a REJECTED option.
Decide which option the answer gives as ITS answer to the question.
Labels:
- "accepted": the answer clearly gives an accepted option, and mentions the
  rejected one only as context or contrast (e.g. "Auto, unlike Card Services").
- "rejected": the answer gives a rejected option as its answer.
- "hedge": the answer offers both, or several, without committing to one
  (e.g. "Auto or Card Services").
JSON format: {"label": "accepted" | "rejected" | "hedge", "reason": "<one sentence>"}

(The JSON format lines are for the judge model; you only fill in `label`.)
