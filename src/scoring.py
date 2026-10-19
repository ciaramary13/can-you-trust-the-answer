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


def within(value: float, gold: float, tol_type: str, tol_amount: float) -> bool:
    """Implements N2/N3. Tolerance is in gold units (abs) or a fraction (rel).

    A tiny epsilon absorbs floating-point noise, so a value exactly on the
    boundary (25511.5 vs 25511 at +/-0.5) counts as inside.
    """
    eps = 1e-9 * max(1.0, abs(gold))
    if tol_type == "abs":
        return abs(value - gold) <= tol_amount + eps
    if tol_type == "rel":
        return abs(value - gold) <= tol_amount * abs(gold) + eps
    raise ValueError(f"unknown tolerance type: {tol_type!r}")


def score_numeric(value: float | None, unit: str | None, gold_value: float,
                  gold_unit: str, tol_type: str, tol_amount: float) -> dict:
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
    if within(converted, gold_value, tol_type, tol_amount):
        return {**result, "label": "correct"}

    # N5: wrong, but right after a power-of-ten rescale -> scale_error
    for f in SCALE_FACTORS:
        for candidate, factor in ((converted * f, f), (converted / f, 1 / f)):
            if within(candidate, gold_value, tol_type, tol_amount):
                return {**result, "label": "scale_error", "scale_factor": factor,
                        "reason": f"correct if multiplied by {factor:g}"}

    return {**result, "label": "wrong_value", "reason": "outside tolerance"}