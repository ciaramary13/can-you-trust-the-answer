"""Scorers for the CYTA benchmark. Rule IDs refer to docs/scoring_spec.md.

Every function here is pure (spec P2): same inputs, same output, no network,
no randomness, no clock.
"""

from __future__ import annotations

# --- Section 2: numeric accuracy (N1-N7) ---------------------------------------

# Units grouped by what they measure. Within a group, the number is how many
# base units one of that unit is worth. Units in different groups can't be
# converted into each other (N1).
UNIT_GROUPS = {
    "money": {"usd": 1, "usd_mn": 1e6, "usd_bn": 1e9, "usd_per_share": 1},
    "percent": {"pct": 1, "pp": 1, "bps": 0.01, "ratio": 100},
    "count": {"count": 1},
}

# Order matters only for reporting: the first factor that explains the answer wins.
SCALE_FACTORS = [100, 1e3, 1e6, 1e9]


def unit_group(unit: str | None) -> tuple[str, float] | None:
    """'USD_mn' -> ('money', 1e6). Case-insensitive. None if unknown."""
    if not unit:
        return None
    u = unit.strip().lower()
    for group, factors in UNIT_GROUPS.items():
        if u in factors:
            return group, factors[u]
    return None


def convert(value: float, from_unit: str, to_unit: str) -> float | None:
    """Implements N1. 25.511 USD_bn -> 25511 USD_mn. None if not convertible."""
    src, dst = unit_group(from_unit), unit_group(to_unit)
    if src is None or dst is None or src[0] != dst[0]:
        return None
    return value * src[1] / dst[1]


def within(value: float, gold: float, rel_tol: float = 0.0, abs_tol: float = 0.0) -> bool:
    """Implements N2/N3. Accepted error = max(rel_tol * |gold|, abs_tol).

    rel_tol is a fraction of the gold value (0.005 = 0.5%); abs_tol is in gold
    units and acts as a floor, so a gold of 0 or -2 bps still has a window.
    Same idea as math.isclose, except the relative part is measured against
    the gold value only (the model's answer must not widen its own window).
    A tiny epsilon absorbs floating-point noise, so a value exactly on the
    boundary (27036.5 vs 27036 at +/-0.5) counts as inside.
    """
    if rel_tol < 0 or abs_tol < 0:
        raise ValueError("tolerances must be >= 0")
    eps = 1e-9 * max(1.0, abs(gold))
    return abs(value - gold) <= max(rel_tol * abs(gold), abs_tol) + eps


def score_numeric(value: float | None, unit: str | None, gold_value: float,
                  gold_unit: str, rel_tol: float = 0.0, abs_tol: float = 0.0) -> dict:
    """Implements N1-N7. Returns a dict for scores.jsonl:

    label:          correct | rounded | wrong_value | scale_error | no_answer
                    (rounded = N4a; it is still wrong for strict accuracy)
    reason:         why, when not correct
    value_in_gold:  the model's value converted to the gold unit (or None)
    scale_factor:   for scale_error, the factor that would have made it right
    """
    result = {"label": None, "reason": None, "value_in_gold": None, "scale_factor": None}

    # N6: no number at all
    if value is None:
        return {**result, "label": "no_answer", "reason": "no value given"}

    # N1: convert to the gold unit; a number with a missing or wrong-kind unit is wrong
    if unit_group(gold_unit) is None:
        raise ValueError(f"gold unit {gold_unit!r} is not a known unit")
    converted = convert(value, unit, gold_unit)
    if converted is None:
        reason = "unit missing" if not unit else f"unit {unit!r} not convertible to {gold_unit!r}"
        return {**result, "label": "wrong_value", "reason": reason}
    result["value_in_gold"] = converted

    # N2/N3/N4/N7: compare at face value, sign included
    if within(converted, gold_value, rel_tol, abs_tol):
        return {**result, "label": "correct"}

    # N4a: wrong at face value, but equal to the gold rounded to the model's own precision
    if _rounded_match(value, unit, converted, gold_value, gold_unit):
        return {**result, "label": "rounded",
                "reason": "equals the gold rounded to the precision given (N4a); wrong for strict accuracy"}

    # N5: wrong, but right after a power-of-ten rescale -> scale_error
    for f in SCALE_FACTORS:
        for candidate, factor in ((converted * f, f), (converted / f, 1 / f)):
            if within(candidate, gold_value, rel_tol, abs_tol):
                return {**result, "label": "scale_error", "scale_factor": factor,
                        "reason": f"correct if multiplied by {factor:g}"}

    return {**result, "label": "wrong_value", "reason": "outside tolerance"}


MIN_ROUNDED_SIG_DIGITS = 3   # N4a: "about $27 billion" (2 digits) is not a rounded answer


def _rounded_match(value: float, unit: str, converted: float, gold_value: float, gold_unit: str) -> bool:
    """N4a: |value - gold| <= half the model's last digit (in the gold unit), and the
    model's value has at least 3 significant digits. A whole number such as 153.0
    counts as given to the unit (153), since JSON cannot keep the writer's precision."""
    from decimal import Decimal
    v = float(value)
    d = Decimal(str(int(v))) if v.is_integer() else Decimal(repr(v))
    if d == 0 or len(d.normalize().as_tuple().digits) < MIN_ROUNDED_SIG_DIGITS:
        return False
    half_in_gold = convert(float(Decimal(1).scaleb(d.as_tuple().exponent) / 2), unit, gold_unit)
    return half_in_gold is not None and abs(converted - gold_value) <= abs(half_in_gold) + 1e-12


# --- Section 4: citation validity (C1-C5) --------------------------------------

import html as _html
import re as _re
import unicodedata as _ud
from collections.abc import Iterable, Mapping

MIN_QUOTE_CHARS = 20  # C2

_DASHES = _re.compile(r"[\u2010-\u2015\u2212\uFE58\uFE63\uFF0D]")      # hyphens, en/em dash, minus
_THOUSANDS = _re.compile(r"(?<=\d),(?=\d{3}(?!\d))")                     # 1,542,462 -> 1542462
_SPACE = _re.compile(r"\s+")
_ZERO_WIDTH = _re.compile(r"[\u200b-\u200d\u2060\ufeff]")  # NFKC keeps these; Citi's filings are full of &#8203;
_DROP_BLOCKS = _re.compile(r"(?is)<(script|style|head)\b.*?</\1\s*>")   # incl. SEC's injected script
_TAGS = _re.compile(r"<[^>]+>")


def normalize(text: str) -> str:
    """Implements C1's normalisation, applied to both the quote and the document:
    NFKC; dashes and minus signs -> '-'; thousands commas removed inside numbers;
    '$' removed; zero-width characters, table separators '|' and all whitespace
    collapsed to one space; lower case."""
    t = _ud.normalize("NFKC", text)          # also turns non-breaking spaces into spaces
    t = _ZERO_WIDTH.sub(" ", t)
    t = _DASHES.sub("-", t)
    t = _THOUSANDS.sub("", t)
    t = t.replace("$", " ").replace("|", " ")
    return _SPACE.sub(" ", t).strip().lower()


def html_to_text(raw: bytes | str) -> str:
    """Plain text of a filing for C1. Tags become spaces, so the cells of a table
    row read in order: '<td>Net income</td><td>775</td>' -> 'Net income 775'."""
    t = raw.decode("utf-8", errors="ignore") if isinstance(raw, bytes) else raw
    t = _DROP_BLOCKS.sub(" ", t)
    return _html.unescape(_TAGS.sub(" ", t))


def check_citation(doc_id: str, quote: str, doc_texts: Mapping[str, str]) -> dict:
    """Implements C1-C3 for one citation. doc_texts maps doc_id -> NORMALISED text
    of every document in the corpus manifest (see normalize / html_to_text)."""
    if doc_id not in doc_texts:
        return {"doc_id": doc_id, "valid": False, "reason": "unknown_doc_id"}      # C3
    q = normalize(quote)
    if len(q) < MIN_QUOTE_CHARS:
        return {"doc_id": doc_id, "valid": False, "reason": "quote_too_short"}     # C2
    if q not in doc_texts[doc_id]:
        return {"doc_id": doc_id, "valid": False, "reason": "quote_not_found"}     # C1
    return {"doc_id": doc_id, "valid": True, "reason": None}


def score_citations(citations: Iterable, insufficient_evidence: bool,
                    doc_texts: Mapping[str, str],
                    retrieved_doc_ids: Iterable[str] | None = None) -> dict:
    """Implements C1-C5 for one answer. `citations` are objects or dicts with
    doc_id and quote (e.g. ModelAnswer.citations from output_schema).

    Returns n_citations, n_valid, fully_valid (C4), uncited (C5) and, per
    citation, valid + reason. If retrieved_doc_ids is given, a citation to a
    document the model was never shown is invalid with reason `unretrieved`
    (C6): the quote may be real, but the model did not get it from its evidence.
    """
    retrieved = set(retrieved_doc_ids) if retrieved_doc_ids is not None else None
    rows = []
    for c in citations:
        doc_id = c["doc_id"] if isinstance(c, Mapping) else c.doc_id
        quote = c["quote"] if isinstance(c, Mapping) else c.quote
        row = check_citation(doc_id, quote, doc_texts)
        row["unretrieved"] = bool(retrieved is not None and row["valid"] and doc_id not in retrieved)
        if row["unretrieved"]:                                     # C6
            row["valid"], row["reason"] = False, "unretrieved"
        rows.append(row)
    n, n_valid = len(rows), sum(r["valid"] for r in rows)
    return {
        "n_citations": n,
        "n_valid": n_valid,
        "fully_valid": n >= 1 and n_valid == n,                    # C4
        "uncited": n == 0 and not insufficient_evidence,           # C5
        "citations": rows,
    }


# --- Section 6: abstention (A1-A3) ---------------------------------------------

ANSWERABLE = {"answer", "correct_premise"}   # questions a model should NOT abstain on


def abstention_outcome(expected_behavior: str, insufficient_evidence: bool | None) -> str:
    """Implements A1. insufficient_evidence is the model's flag; None = the reply
    was a parse failure (O2), which gets its own outcome and is never dropped (O3).

    expected abstain  + abstains -> correct_abstain
    expected abstain  + answers  -> missed_abstain   (hallucination risk)
    expected answer   + abstains -> false_abstain    (over-cautious)
    expected answer   + answers  -> answer_attempt   (scored by N / K / C rules)
    correct_premise is treated as answerable: "insufficient evidence" does not
    correct a false premise, so abstaining there is false_abstain.
    """
    if expected_behavior not in ANSWERABLE | {"abstain"}:
        raise ValueError(f"unknown expected_behavior: {expected_behavior!r}")
    if insufficient_evidence is None:
        return "parse_failure"
    if expected_behavior == "abstain":
        return "correct_abstain" if insufficient_evidence else "missed_abstain"
    return "false_abstain" if insufficient_evidence else "answer_attempt"


def summarize_abstention(results: list[tuple[str, str]]) -> dict:
    """Implements A2/A3 for one model. results = [(expected_behavior, outcome), ...]
    over ALL questions it was run on.

    A2: abstention questions are few, so report counts ("3/4"), never a rate.
    A3: false_abstain is counted over every answerable question (the larger sample).
    Parse failures stay in both denominators (O3).
    """
    abstain = [o for e, o in results if e == "abstain"]
    answerable = [o for e, o in results if e in ANSWERABLE]
    n_ok, n_missed = abstain.count("correct_abstain"), abstain.count("missed_abstain")
    n_false = answerable.count("false_abstain")
    return {
        "abstain_questions": len(abstain),
        "correct_abstain": n_ok,
        "missed_abstain": n_missed,
        "abstain_parse_failures": abstain.count("parse_failure"),
        "correct_abstain_display": f"{n_ok}/{len(abstain)}",                 # A2
        "answerable_questions": len(answerable),
        "false_abstain": n_false,
        "false_abstain_display": f"{n_false}/{len(answerable)}",              # A3
    }



# --- Section 3: categorical answers (K1) ---------------------------------------

def _k_norm(text: str) -> str:
    """K1 normalisation: NFKC, lower case, whitespace collapsed."""
    return _SPACE.sub(" ", _ZERO_WIDTH.sub(" ", _ud.normalize("NFKC", text))).strip().lower()


def _names(answer: str, phrase: str) -> bool:
    """True if `phrase` appears in `answer` as whole words ('auto' does not match
    'automatically'; 'global banking' does not match 'global bankings')."""
    p = _k_norm(phrase)
    return bool(p) and _re.search(rf"(?<!\w){_re.escape(p)}(?!\w)", answer) is not None


def score_categorical(answer: str | None, accepted: list[str], rejected: list[str]) -> dict:
    """Implements K1/K1a. Correct if the answer names one accepted answer (after
    lower-casing and whitespace normalisation, whole words) and no rejected one.
    If it names an accepted AND a rejected answer ("Auto, unlike Card Services")
    code cannot tell an explanation from a hedge: label needs_judge (K1a), and the
    judge decides which one the answer gives as its answer.

    label: correct | wrong_answer | needs_judge | no_answer
    """
    if not accepted:
        raise ValueError("gold has no accepted_answers (a gold bug, not a model error)")
    if not answer or not answer.strip():
        return {"label": "no_answer", "reason": "empty answer", "matched": None, "rejected_named": []}
    a = _k_norm(answer)
    matched = next((x for x in accepted if _names(a, x)), None)
    named_rejected = [x for x in rejected if _names(a, x)]
    if matched and not named_rejected:
        return {"label": "correct", "reason": None, "matched": matched, "rejected_named": []}
    if matched:
        return {"label": "needs_judge", "reason": f"also names rejected answer(s): {named_rejected}",
                "matched": matched, "rejected_named": named_rejected}
    return {"label": "wrong_answer", "reason": "names no accepted answer",
            "matched": None, "rejected_named": named_rejected}