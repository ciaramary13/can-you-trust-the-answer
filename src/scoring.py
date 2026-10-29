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

    label:          correct | wrong_value | scale_error | no_answer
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

    # N5: wrong, but right after a power-of-ten rescale -> scale_error
    for f in SCALE_FACTORS:
        for candidate, factor in ((converted * f, f), (converted / f, 1 / f)):
            if within(candidate, gold_value, rel_tol, abs_tol):
                return {**result, "label": "scale_error", "scale_factor": factor,
                        "reason": f"correct if multiplied by {factor:g}"}

    return {**result, "label": "wrong_value", "reason": "outside tolerance"}


# --- Section 4: citation validity (C1-C5) --------------------------------------

import html as _html
import re as _re
import unicodedata as _ud
from collections.abc import Iterable, Mapping

MIN_QUOTE_CHARS = 20  # C2

_DASHES = _re.compile(r"[\u2010-\u2015\u2212\uFE58\uFE63\uFF0D]")      # hyphens, en/em dash, minus
_THOUSANDS = _re.compile(r"(?<=\d),(?=\d{3}(?!\d))")                     # 1,542,462 -> 1542462
_SPACE = _re.compile(r"\s+")
_DROP_BLOCKS = _re.compile(r"(?is)<(script|style|head)\b.*?</\1\s*>")   # incl. SEC's injected script
_TAGS = _re.compile(r"<[^>]+>")


def normalize(text: str) -> str:
    """Implements C1's normalisation, applied to both the quote and the document:
    NFKC; dashes and minus signs -> '-'; thousands commas removed inside numbers;
    '$' removed; table separators '|' and all whitespace collapsed to one space;
    lower case."""
    t = _ud.normalize("NFKC", text)          # also turns non-breaking spaces into spaces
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
    citation, valid + reason. If retrieved_doc_ids is given, valid citations to
    documents the model never retrieved are tagged `unretrieved` but still count
    as valid (spec OPEN ITEM under section 4: the team has not decided yet).
    """
    retrieved = set(retrieved_doc_ids) if retrieved_doc_ids is not None else None
    rows = []
    for c in citations:
        doc_id = c["doc_id"] if isinstance(c, Mapping) else c.doc_id
        quote = c["quote"] if isinstance(c, Mapping) else c.quote
        row = check_citation(doc_id, quote, doc_texts)
        row["unretrieved"] = bool(retrieved is not None and row["valid"] and doc_id not in retrieved)
        rows.append(row)
    n, n_valid = len(rows), sum(r["valid"] for r in rows)
    return {
        "n_citations": n,
        "n_valid": n_valid,
        "fully_valid": n >= 1 and n_valid == n,                    # C4
        "uncited": n == 0 and not insufficient_evidence,           # C5
        "citations": rows,
    }