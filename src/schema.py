"""Question schema for CYTA (schema v0.3).

Questions are stored as JSONL; every line must validate as `Question`.
Model replies are defined separately in src/output_schema.py (spec O1/O2).

Field rules here mirror docs/scoring_spec.md: a scorer rule that reads a field
(e.g. K1 reads gold.accepted_answers) makes that field required for the
questions the rule applies to.
"""

from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = "0.3"

# Units a gold value or model answer may use (spec O1). "text" = non-numeric gold.
Unit = Literal["USD", "USD_mn", "USD_bn", "usd_per_share", "pct", "pp", "bps",
               "ratio", "count", "text"]
TaskType = Literal["extraction", "calculation", "table_interpretation",
                   "quarterly_comparison", "synthesis", "abstention", "false_premise"]
CALC_TYPES = {"calculation", "quarterly_comparison", "synthesis"}


class Strict(BaseModel):
    # extra="forbid": a misspelled field name ("tolerence") is an error, not silently ignored.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Company(Strict):
    ticker: str = Field(pattern=r"^[A-Z]{1,5}$")
    cik: str = Field(pattern=r"^\d{10}$")  # zero-padded, as in SEC URLs


class Period(Strict):
    label: str                      # "Q3 2026", "6M 2026", "FY2026"
    period_end: date
    period_type: Literal["quarter", "ytd", "point_in_time", "annual"]


class Evidence(Strict):
    doc_id: str                     # must exist in data/manifest.csv (checked by check_doc_ids)
    quote: str = Field(min_length=1)
    section: str | None = None      # statement / table heading
    printed_page: int | None = None


class Input(Strict):
    """A number a calculation uses. Text-only quotes belong in `evidence`, not here."""
    name: str
    value: float
    unit: Unit
    evidence: Evidence


class Tolerance(Strict):
    """Accepted error = max(rel * |gold|, abs).  rel for levels, abs as the floor
    (half the last printed digit), so a gold of 0 or -2 bps still has a sane window."""
    rel: float = Field(default=0.0, ge=0)
    abs: float = Field(default=0.0, ge=0)
    reason: str = Field(min_length=1)   # spec N3: say why


class Gold(Strict):
    value: float | None = None          # numbers only; never a sentence or a status word
    unit: Unit | None = None
    tolerance: Tolerance | None = None
    text: str | None = None             # reference answer in words
    accepted_answers: list[str] = []    # categorical answers (spec K1)
    rejected_answers: list[str] = []
    false_claim: str | None = None      # false-premise questions (spec F1)
    abstain_reason: Literal["removed_evidence", "not_disclosed", "not_yet_reported"] | None = None


class RubricItem(Strict):
    type: Literal["must_mention", "should_mention", "must_not"]   # spec R1
    text: str
    material: bool = False              # True = missing it is a material omission


class Perturbation(Strict):
    type: Literal["removed_evidence"]
    source_id: str                      # the original question
    removed_doc_ids: list[str] = Field(min_length=1)   # EVERY doc containing the answer


class Question(Strict):
    id: str = Field(pattern=r"^[a-z]{2,4}\d{3}([-_][a-z0-9]+)?$")
    schema_version: Literal["0.3"]
    status: Literal["draft", "verified", "needs_fix", "retired"]
    created_by: str
    verified_by: str | None = None
    task_type: TaskType
    expected_behavior: Literal["answer", "abstain", "correct_premise"]
    metric: str | None = None
    non_gaap: bool
    label_mismatch: bool = False
    trap: str | None = None
    companies: list[Company] = Field(min_length=1)
    periods: list[Period] = Field(min_length=1)
    question: str = Field(min_length=10)
    gold: Gold
    evidence: list[Evidence] = []
    inputs: list[Input] = []
    formula: str | None = None
    rubric: list[RubricItem] = []
    perturbation: Perturbation | None = None
    answer_source: list[Literal["xbrl", "filing", "transcript"]] = Field(min_length=1)
    xbrl_concept: str | None = None
    corpus_version: str

    @model_validator(mode="after")
    def _consistent(self) -> "Question":
        g, errs = self.gold, []
        numeric = g.value is not None
        if numeric:
            if g.unit in (None, "text"):
                errs.append("numeric gold needs a numeric unit")
            if g.tolerance is None:
                errs.append("numeric gold needs a tolerance (N2/N3)")
            elif g.tolerance.rel > 0 and self.task_type not in CALC_TYPES:
                errs.append("relative tolerance is for calculation questions only; "
                            "a lookup uses half the last printed digit (N2a)")
        if self.expected_behavior == "answer":
            if not (self.evidence or self.inputs):
                errs.append("answerable question needs evidence or inputs")
            if not numeric and not (g.accepted_answers or
                                    any(r.type == "must_mention" for r in self.rubric)):
                errs.append("non-numeric answer needs accepted_answers (K1) or a must_mention rubric item")
        if self.expected_behavior == "abstain":
            if g.abstain_reason is None:
                errs.append("abstention needs gold.abstain_reason")
            if g.abstain_reason == "removed_evidence" and self.perturbation is None:
                errs.append("removed_evidence needs a perturbation block")
        if self.expected_behavior == "correct_premise" and not g.false_claim:
            errs.append("correct_premise needs gold.false_claim (F1)")
        if self.task_type in CALC_TYPES and numeric:
            if not self.formula:
                errs.append(f"{self.task_type} with a numeric gold needs a formula")
            if not self.inputs:
                errs.append(f"{self.task_type} with a numeric gold needs inputs")
        if self.status == "verified":
            if not self.verified_by:
                errs.append("verified question needs verified_by")
            elif self.verified_by == self.created_by:
                errs.append("verifier must be a different person from the drafter")
        if errs:
            raise ValueError("; ".join(errs))
        return self

    def doc_ids(self) -> set[str]:
        ids = {e.doc_id for e in self.evidence} | {i.evidence.doc_id for i in self.inputs}
        if self.perturbation:
            ids |= set(self.perturbation.removed_doc_ids)
        return ids


# --- Loading and cross-file checks ---------------------------------------------

def load_questions(path: str | Path) -> list[Question]:
    """Parse a JSONL file. Raises with the line number of the first bad record."""
    out = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if line.strip():
            try:
                out.append(Question.model_validate(json.loads(line)))
            except Exception as err:  # re-raise with location
                raise ValueError(f"{path}:{n}: {err}") from err
    return out


def manifest_doc_ids(path: str | Path) -> set[str]:
    with open(path, newline="", encoding="utf-8") as f:
        return {row["doc_id"] for row in csv.DictReader(f)}


def check_doc_ids(questions: list[Question], known: set[str]) -> list[str]:
    """Every cited doc_id must be in the manifest (spec C3 applies to gold too)."""
    return [f"{q.id}: unknown doc_id {d}" for q in questions for d in sorted(q.doc_ids() - known)]


def check_unique_ids(questions: list[Question]) -> list[str]:
    seen, dupes = set(), []
    for q in questions:
        (dupes.append(f"duplicate id {q.id}") if q.id in seen else seen.add(q.id))
    return dupes