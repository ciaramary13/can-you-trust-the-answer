"""Tests for src/scoring.py, section 2 (numeric). Test names start with the
spec rule they pin down. Gold values are from the draft question set."""

import pytest

from scoring import convert, score_numeric, within

# jpm001: JPM Q3 2026 net interest income, printed in $ millions
NII = dict(gold_value=27036, gold_unit="USD_mn", abs_tol=0.5)


def label(value, unit, **gold):
    return score_numeric(value, unit, **gold)["label"]


# --- N1: unit conversion ---------------------------------------------------------

def test_N1_convert_within_a_group():
    assert convert(27.036, "USD_bn", "USD_mn") == pytest.approx(27036)
    assert convert(27_036_000_000, "USD", "USD_mn") == pytest.approx(27036)
    assert convert(-0.02, "pct", "bps") == pytest.approx(-2)
    assert convert(0.0285, "ratio", "pct") == pytest.approx(2.85)


def test_N1_units_are_case_insensitive():
    assert convert(1, "usd_BN", "usd_mn") == pytest.approx(1000)


def test_N1_cannot_convert_across_groups():
    assert convert(2.85, "pct", "USD_mn") is None
    assert convert(2.85, "furlongs", "pct") is None


def test_N1_same_number_in_other_units_is_correct():
    assert label(27036, "USD_mn", **NII) == "correct"
    assert label(27.036, "USD_bn", **NII) == "correct"
    assert label(27_036_000_000, "USD", **NII) == "correct"


def test_N1_wrong_kind_of_unit_is_wrong_value():
    r = score_numeric(27036, "pct", **NII)
    assert r["label"] == "wrong_value" and "not convertible" in r["reason"]


def test_N1_missing_unit_is_wrong_value():
    r = score_numeric(27036, None, **NII)
    assert r["label"] == "wrong_value" and r["reason"] == "unit missing"


def test_N1_unknown_gold_unit_is_a_gold_bug_not_a_model_error():
    with pytest.raises(ValueError):
        score_numeric(1, "pct", gold_value=1, gold_unit="percent", abs_tol=0)


# --- N2: lookup tolerance = half the last printed digit --------------------------

def test_N2_inside_and_on_the_boundary():
    assert label(27036.4, "USD_mn", **NII) == "correct"
    assert label(27036.5, "USD_mn", **NII) == "correct"      # exactly half a digit


def test_N2_one_printed_digit_off_is_wrong():
    assert label(27037, "USD_mn", **NII) == "wrong_value"


def test_N2_eps_to_the_cent():
    eps = dict(gold_value=1.08, gold_unit="usd_per_share", abs_tol=0.005)
    assert label(1.084, "usd_per_share", **eps) == "correct"
    assert label(1.09, "usd_per_share", **eps) == "wrong_value"


# --- N3: calculation tolerance set per question ----------------------------------

def test_N3_calculation_accepts_rounding_of_printed_inputs():
    # jpm009: coverage change -3.76 bps; from ratios rounded to 1.70% and 1.66%
    # an analyst gets -4 bps, which the +/-0.5 tolerance accepts
    cov = dict(gold_value=-3.8, gold_unit="bps", abs_tol=0.5)
    assert label(-3.76, "bps", **cov) == "correct"
    assert label(-4, "bps", **cov) == "correct"
    assert label(-0.04, "pct", **cov) == "correct"           # same answer in pct


def test_N3_tolerance_is_the_larger_of_rel_and_abs():
    assert within(101, 100, rel_tol=0.01) and not within(102, 100, rel_tol=0.01)
    assert within(100.4, 100, rel_tol=0.001, abs_tol=0.5)    # abs floor (0.5) > rel (0.1)
    assert within(100.9, 100, rel_tol=0.01, abs_tol=0.5)     # rel (1.0) > abs floor


def test_N3_relative_alone_fails_near_zero_so_abs_floor_is_needed():
    # wfc002 (gold 0 bps) and pnc002-style (gold -2 bps): rel alone is exact-match
    assert not within(0.4, 0, rel_tol=0.005)
    assert within(0.4, 0, rel_tol=0.005, abs_tol=0.5)
    assert within(-2.4, -2, rel_tol=0.005, abs_tol=0.5) and not within(-2.6, -2, rel_tol=0.005, abs_tol=0.5)


def test_N3_negative_tolerance_raises():
    with pytest.raises(ValueError):
        within(1, 1, rel_tol=-0.1)


# --- N4: rounded answers are scored at face value --------------------------------

def test_N4_rounded_billions_is_wrong():
    assert label(27.0, "USD_bn", **NII) == "wrong_value"     # "about $27 billion"


def test_N4_a_relative_tolerance_on_lookups_would_accept_rounded_answers():
    # Why lookups keep abs only: 0.5% of 27,036 is +/-135, so "about $27.0 billion" passes.
    loose = {**NII, "rel_tol": 0.005}
    assert label(27.0, "USD_bn", **loose) == "correct"


# --- N5: scale errors --------------------------------------------------------------

def test_N5_right_digits_wrong_unit_label_is_scale_error():
    r = score_numeric(27036, "USD", **NII)                   # said dollars, meant millions
    assert r["label"] == "scale_error" and r["scale_factor"] == 1e6


def test_N5_percent_vs_fraction_is_scale_error():
    nim = dict(gold_value=2.94, gold_unit="pct", abs_tol=0.005)
    assert score_numeric(0.0294, "pct", **nim)["scale_factor"] == 100


def test_N5_bps_given_as_pct_number_is_scale_error():
    # pnc002: NIM change -2 bps; model writes -2 but labels it pct (= -200 bps)
    d = dict(gold_value=-2, gold_unit="bps", abs_tol=0)
    r = score_numeric(-2, "pct", **d)
    assert r["label"] == "scale_error" and r["scale_factor"] == pytest.approx(0.01)


def test_N5_genuinely_wrong_number_is_not_a_scale_error():
    assert label(25511, "USD_mn", **NII) == "wrong_value"    # Q2 figure, not Q3


# --- N6: no number ---------------------------------------------------------------

def test_N6_no_value_is_no_answer():
    assert label(None, "USD_mn", **NII) == "no_answer"


# --- N7: sign matters ------------------------------------------------------------

def test_N7_wrong_sign_is_wrong_value():
    d = dict(gold_value=-2, gold_unit="bps", abs_tol=0)
    assert label(2, "bps", **d) == "wrong_value"
    assert label(-2, "bps", **d) == "correct"


def test_N7_zero_change_scores_exactly():
    # wfc002: NIM unchanged, gold 0 bps with zero tolerance
    d = dict(gold_value=0, gold_unit="bps", abs_tol=0)
    assert label(0, "bps", **d) == "correct"
    assert label(0.0, "pct", **d) == "correct"
    assert label(-18, "bps", **d) == "wrong_value"           # the YoY trap


# --- N4a: rounded answers are tagged, still wrong for strict accuracy -------------

KEY_DEPOSITS = dict(gold_value=153089, gold_unit="USD_mn", abs_tol=0.5)


def test_N4a_rounded_to_the_models_precision_is_tagged_rounded():
    assert label(153.1, "USD_bn", **KEY_DEPOSITS) == "rounded"          # key001, Llama 4 Maverick
    assert label(153.0, "USD_bn", **KEY_DEPOSITS) == "rounded"          # "$153bn": given to the unit


def test_N4a_needs_three_significant_digits():
    assert label(27.0, "USD_bn", **NII) == "wrong_value"                # "about $27 billion"
    assert label(150.0, "USD_bn", **KEY_DEPOSITS) == "wrong_value"      # 150: two significant digits


def test_N4a_wrong_digit_or_sign_is_not_rounded():
    assert label(153.2, "USD_bn", **KEY_DEPOSITS) == "wrong_value"
    assert label(-153.1, "USD_bn", **KEY_DEPOSITS) == "wrong_value"


def test_N4a_correct_and_scale_errors_keep_their_labels():
    assert label(153089, "USD_mn", **KEY_DEPOSITS) == "correct"
    assert score_numeric(27036, "USD", **NII)["label"] == "scale_error"
