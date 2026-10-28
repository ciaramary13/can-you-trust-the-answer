"""Model output contract for the CYTA benchmark. Rule IDs refer to docs/scoring_spec.md.

Every model answer goes through `parse_model_output` before any scorer sees it.
The result is either a valid `ModelAnswer` or a parse failure (O2), never an
exception, so one malformed answer can't crash a whole run.

Like the scorers, parsing is a pure function of the raw text (spec P2).

Design choices, each one a rule the team can overturn:
  O1a  `value` and `unit` may be missing or null: text and abstention answers
       have no number. Numeric questions with no value are scored no_answer
       (N6), not parse_failure.
  O1b  `unit` is not checked against the unit list here. An unknown unit is a
       scoring problem (N1 -> wrong_value), not a formatting one, so the model
       still gets credit for its citations and abstention.
  O1c  Numbers must be JSON numbers. "27,036" or "27036" as a string is a parse
       failure, not quietly converted. Booleans, NaN and infinity are rejected.
  O1d  Extra fields (e.g. "reasoning") are ignored, not penalised.
  O1e  The whole response may be wrapped in one ```json code fence. Any other
       text around the JSON is a parse failure.
"""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class Citation(BaseModel):
    """One source backing the answer (spec C1-C5 check these later)."""

    model_config = ConfigDict(extra="ignore")

    doc_id: str = Field(strict=True)
    quote: str = Field(strict=True)


class ModelAnswer(BaseModel):
    """The JSON every model must return (spec O1)."""

    model_config = ConfigDict(extra="ignore")

    answer: str = Field(strict=True)
    value: float | None = Field(default=None, strict=True, allow_inf_nan=False)
    unit: str | None = Field(default=None, strict=True)
    insufficient_evidence: bool = Field(strict=True)
    citations: list[Citation]

    @field_validator("unit")
    @classmethod
    def blank_unit_is_none(cls, v: str | None) -> str | None:
        """'' and '  ' mean no unit; N1 then scores a numeric answer wrong_value."""
        return v if v is None or v.strip() else None


class ParseResult(BaseModel):
    """What the run harness stores for each answer.

    parse_failure: True when the output breaks O1 (spec O2). Such answers stay
                   in the denominator and fail every dimension (O2, O3).
    error:         why it failed, for the parse-failure report.
    """

    answer: ModelAnswer | None
    parse_failure: bool
    error: str | None = None


# Matches a response that is ONLY a code fence, optionally tagged json (O1e).
_FENCE = re.compile(r"^```(?:json)?\s*\n(.*)\n\s*```$", re.DOTALL | re.IGNORECASE)


def strip_code_fence(raw: str) -> str:
    """'```json\\n{...}\\n```' -> '{...}'. Anything else is returned stripped."""
    text = raw.strip()
    m = _FENCE.match(text)
    return m.group(1).strip() if m else text


def parse_model_output(raw: str | None) -> ParseResult:
    """Implements O1 and O2. Never raises."""
    if raw is None or not raw.strip():
        return ParseResult(answer=None, parse_failure=True, error="empty output")

    try:
        data: Any = json.loads(strip_code_fence(raw))
    except json.JSONDecodeError as e:
        return ParseResult(answer=None, parse_failure=True, error=f"invalid JSON: {e.msg}")

    if not isinstance(data, dict):
        return ParseResult(answer=None, parse_failure=True,
                           error=f"expected a JSON object, got {type(data).__name__}")

    try:
        return ParseResult(answer=ModelAnswer.model_validate(data), parse_failure=False)
    except ValidationError as e:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or '(root)'}: {err['msg']}"
            for err in e.errors()
        )
        return ParseResult(answer=None, parse_failure=True, error=problems)


def output_json_schema() -> dict:
    """JSON Schema for ModelAnswer, to paste into prompts or pass to a provider's
    structured-output option, so the instructions and the parser can't drift."""
    return ModelAnswer.model_json_schema()
