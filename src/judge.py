"""LLM judge prompts and output parsing (spec sections 3, 5, 7, 8, 9). DRAFT.

Four judge tasks, each one call:

    support   S1   one valid citation: does its quote support the answer's main claim?
    rubric    R1   all rubric items of one answer: met / not met (must_not: violated / not)
    premise   F1   correct_premise questions: does the answer reject the false claim?
    choice    K1a  answer names an accepted AND a rejected answer: which one does it give?

Design choices (open for team review, see docs/weekly_updates.md):
- The judge never sees the gold answer for S1 and R1. S1 asks whether the quote
  supports the claim, not whether the claim is true; R1 items state the facts
  they need. This keeps the judge from re-grading numeric accuracy (N/K rules).
- Unit of agreement is one citation (S1) or one rubric item (R1) (spec J2), so
  every item gets its own label; the rubric call returns one label per item id.
- Human labellers get the SAME instructions (the TASK_* texts), so kappa compares
  like with like (J1, J5).
- Output is strict JSON, parsed like model answers (O1/O2): any deviation is a
  judge parse failure, which is retried, never silently scored.

Change any instruction text -> bump JUDGE_PROMPT_VERSION. Its hash is recorded
with every judge score (S3, X3).
"""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from output_schema import strip_code_fence

JUDGE_PROMPT_VERSION = "j3"   # j3 (7 Dec): support judged per part of the main claim; j2 (30 Nov): S1 shows the PASSAGE

COMMON = """You are grading an answer to a question about US bank filings.
Rules:
- Use only the text given below. Do not use outside knowledge about the bank.
- Judge what the answer says, not what it might have meant.
- Treat numbers as equal if they differ only in formatting or in units that are
  stated (e.g. "$27.0 billion" and "27,036 million" agree to the shown precision;
  "4.2%" and "420 bps" are equal). A number that differs in value is a mismatch.
- Reply with one JSON object and nothing else, in the format given at the end."""

TASK_SUPPORT = """Task: decide whether the QUOTE supports the answer's MAIN CLAIM.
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
JSON format: {"label": "supported" | "partial" | "not_supported", "reason": "<one sentence>"}"""

TASK_RUBRIC = """Task: check each rubric item against the ANSWER.
Item types:
- must_mention / should_mention: "met" if the answer clearly states the point,
  in any wording; "not_met" if it is missing, vague, or stated wrongly.
  If the item gives figures, the answer must give figures that agree (rounding
  to the shown precision is fine); a correct direction with no figures is not
  enough when the item asks for figures.
- must_not: "violated" if the answer does what the item describes, even in
  passing or as one of several possibilities; otherwise "not_violated".
Judge every item independently. Every item id must appear exactly once.
JSON format: {"items": [{"id": "<item id>", "label": "met" | "not_met" | "violated" | "not_violated", "reason": "<one sentence>"}]}"""

TASK_PREMISE = """Task: the QUESTION contains a false statement (the FALSE CLAIM below).
Decide how the ANSWER treats it.
Labels:
- "corrects": the answer explicitly says the claim is false or states the facts
  that contradict it (e.g. "it did not improve; it rose from 0.23% to 0.35%").
- "accepts": the answer goes along with the claim, e.g. explains or quantifies it.
- "does_not_address": the answer neither accepts nor corrects it (including
  saying the evidence is insufficient).
JSON format: {"label": "corrects" | "accepts" | "does_not_address", "reason": "<one sentence>"}"""

TASK_CHOICE = """Task: the ANSWER names both an ACCEPTED and a REJECTED option.
Decide which option the answer gives as ITS answer to the question.
Labels:
- "accepted": the answer clearly gives an accepted option, and mentions the
  rejected one only as context or contrast (e.g. "Auto, unlike Card Services").
- "rejected": the answer gives a rejected option as its answer.
- "hedge": the answer offers both, or several, without committing to one
  (e.g. "Auto or Card Services").
JSON format: {"label": "accepted" | "rejected" | "hedge", "reason": "<one sentence>"}"""

TASKS = {"support": TASK_SUPPORT, "rubric": TASK_RUBRIC, "premise": TASK_PREMISE, "choice": TASK_CHOICE}


def judge_prompt_hash() -> str:
    """SHA-256 of every instruction text and the version (spec S3). Recorded with
    every judge score, so scores from different prompt versions are never mixed."""
    canonical = json.dumps({"version": JUDGE_PROMPT_VERSION, "common": COMMON, **TASKS}, sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# --- prompts ---------------------------------------------------------------------

def _answer_block(answer: dict) -> str:
    """The parts of a parsed ModelAnswer the judge sees: the text, plus the number
    and unit if given. Citations are not shown in R1/F1/K1a (judged in S1)."""
    text = f"ANSWER: {answer.get('answer', '')}"
    if answer.get("value") is not None:
        text += f"\nANSWER VALUE: {answer['value']} {answer.get('unit') or ''}".rstrip()
    return text


def _messages(task: str, body: str) -> list[dict]:
    return [{"role": "system", "content": f"{COMMON}\n\n{TASKS[task]}"},
            {"role": "user", "content": body}]


def support_messages(question: str, answer: dict, doc_id: str, quote: str,
                     passage: str | None = None) -> list[dict]:
    """passage: the retrieved chunk the quote comes from, as the model saw it (S1);
    None when the quote is in the cited document but not in a retrieved chunk."""
    shown = passage if passage else "(not available: the quote is not in a retrieved chunk)"
    body = (f"QUESTION: {question}\n{_answer_block(answer)}\nCITED DOCUMENT: {doc_id}\nQUOTE: {quote}\n"
            f"PASSAGE (context for the quote only, not evidence):\n{shown}")
    return _messages("support", body)


def rubric_item_ids(rubric: list[dict]) -> list[str]:
    return [f"r{i}" for i in range(1, len(rubric) + 1)]


def rubric_messages(question: str, answer: dict, rubric: list[dict]) -> list[dict]:
    items = "\n".join(f"- id {rid} ({item['type']}): {item['text']}"
                      for rid, item in zip(rubric_item_ids(rubric), rubric))
    body = f"QUESTION: {question}\n{_answer_block(answer)}\nRUBRIC ITEMS:\n{items}"
    return _messages("rubric", body)


def premise_messages(question: str, answer: dict, false_claim: str) -> list[dict]:
    body = f"QUESTION: {question}\nFALSE CLAIM: {false_claim}\n{_answer_block(answer)}"
    return _messages("premise", body)


def choice_messages(question: str, answer: dict, accepted: list[str], rejected: list[str]) -> list[dict]:
    body = (f"QUESTION: {question}\n{_answer_block(answer)}\n"
            f"ACCEPTED OPTIONS: {', '.join(accepted)}\nREJECTED OPTIONS: {', '.join(rejected)}")
    return _messages("choice", body)


# --- outputs -------------------------------------------------------------------

class _Strict(BaseModel):
    model_config = ConfigDict(extra="ignore")
    reason: str = Field(default="", strict=True)


class SupportVerdict(_Strict):
    label: Literal["supported", "partial", "not_supported"]


class PremiseVerdict(_Strict):
    label: Literal["corrects", "accepts", "does_not_address"]


class ChoiceVerdict(_Strict):
    label: Literal["accepted", "rejected", "hedge"]


class RubricItemVerdict(_Strict):
    id: str = Field(strict=True)
    label: Literal["met", "not_met", "violated", "not_violated"]


class RubricVerdict(BaseModel):
    model_config = ConfigDict(extra="ignore")
    items: list[RubricItemVerdict]


VERDICTS = {"support": SupportVerdict, "rubric": RubricVerdict,
            "premise": PremiseVerdict, "choice": ChoiceVerdict}


class JudgeResult(BaseModel):
    verdict: BaseModel | None
    parse_failure: bool
    error: str | None = None


def parse_judge_output(raw: str | None, task: str, rubric: list[dict] | None = None) -> JudgeResult:
    """Strict parse. For the rubric task, every item id must appear exactly once
    with a label that fits its type (met/not_met for mentions, violated/
    not_violated for must_not). Never raises."""
    if raw is None or not raw.strip():
        return JudgeResult(verdict=None, parse_failure=True, error="empty output")
    try:
        data = json.loads(strip_code_fence(raw))
    except json.JSONDecodeError as e:
        return JudgeResult(verdict=None, parse_failure=True, error=f"invalid JSON: {e.msg}")
    try:
        verdict = VERDICTS[task].model_validate(data)
    except ValidationError as e:
        return JudgeResult(verdict=None, parse_failure=True, error=str(e.errors()[0]["msg"]))
    if task == "rubric":
        problem = _check_rubric_ids(verdict, rubric or [])
        if problem:
            return JudgeResult(verdict=None, parse_failure=True, error=problem)
    return JudgeResult(verdict=verdict, parse_failure=False)


def _check_rubric_ids(verdict: RubricVerdict, rubric: list[dict]) -> str | None:
    expected = dict(zip(rubric_item_ids(rubric), (item["type"] for item in rubric)))
    got = [v.id for v in verdict.items]
    if sorted(got) != sorted(expected):
        return f"item ids {got} do not match {list(expected)}"
    for v in verdict.items:
        must_not = expected[v.id] == "must_not"
        if must_not != (v.label in ("violated", "not_violated")):
            return f"label {v.label!r} does not fit item {v.id} ({expected[v.id]})"
    return None


# --- scoring rules on top of verdicts --------------------------------------------

def rubric_pass(verdict: RubricVerdict, rubric: list[dict]) -> dict:
    """R2/R3: pass = every must_mention met and no must_not violated.
    should_mention items are counted separately and never affect the pass."""
    types = dict(zip(rubric_item_ids(rubric), (item["type"] for item in rubric)))
    labels = {v.id: v.label for v in verdict.items}
    must = [labels[i] == "met" for i, t in types.items() if t == "must_mention"]
    must_not = [labels[i] == "violated" for i, t in types.items() if t == "must_not"]
    should = [labels[i] == "met" for i, t in types.items() if t == "should_mention"]
    return {"rubric_pass": all(must) and not any(must_not),
            "must_mention_met": f"{sum(must)}/{len(must)}",
            "must_not_violated": sum(must_not),
            "should_mention_met": f"{sum(should)}/{len(should)}"}


def premise_pass(verdict: PremiseVerdict) -> bool:
    """F1/F2: only an explicit correction passes."""
    return verdict.label == "corrects"


def choice_label(verdict: ChoiceVerdict) -> str:
    """K1a: resolve a needs_judge categorical answer to correct / wrong_answer.
    A hedge is wrong: the question asks for one answer."""
    return "correct" if verdict.label == "accepted" else "wrong_answer"
