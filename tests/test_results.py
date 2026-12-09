import math

from results import mcnemar_exact, rubric_pass, wilson


def test_wilson_known_values():
    lo, hi = wilson(8, 10)
    assert math.isclose(lo, 0.4902, abs_tol=1e-3) and math.isclose(hi, 0.9433, abs_tol=1e-3)
    assert wilson(0, 10)[0] == 0.0 and math.isnan(wilson(0, 0)[0])


def test_mcnemar_exact():
    assert mcnemar_exact(0, 0) == 1.0
    assert math.isclose(mcnemar_exact(12, 1), 0.00342, abs_tol=1e-4)
    assert mcnemar_exact(5, 4) == 1.0


def test_rubric_pass_needs_every_must_mention_and_no_must_not():
    q = {"rubric": [{"type": "must_mention"}, {"type": "should_mention"}, {"type": "must_not"}]}
    assert rubric_pass(q, {"rubric:r1": "met", "rubric:r2": "not_met", "rubric:r3": "not_violated"}) is True
    assert rubric_pass(q, {"rubric:r1": "met", "rubric:r3": "violated"}) is False
    assert rubric_pass(q, {"rubric:r3": "not_violated"}) is False          # missing label fails (R5)
    assert rubric_pass({"rubric": [{"type": "should_mention"}]}, {}) is None
