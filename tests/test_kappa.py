"""Judge agreement statistics and J4-J7 checks (src/kappa.py). Rule names from
spec section 9 and docs/kappa_threshold.md; K1-K6 are kappa.py's design choices."""

from typing import get_args

import pytest

import kappa
from judge import ChoiceVerdict, PremiseVerdict, RubricItemVerdict, SupportVerdict
from kappa import (LABEL_SETS, agreement_stats, bootstrap_ci, check_humans, cohen_kappa,
                   confusion_table, evaluate_item_type, format_report, gwet_ac1, prevalence,
                   raw_agreement, read_labels)

YN = ["y", "n"]


def table(yy, yn, ny, nn, y="y", n="n"):
    """Two label lists with the given 2x2 counts (first rater, second rater)."""
    a = [y] * yy + [y] * yn + [n] * ny + [n] * nn
    b = [y] * yy + [n] * yn + [y] * ny + [n] * nn
    return a, b


def ids(n):
    return [f"i{k:03d}" for k in range(n)]


def as_map(labels):
    return dict(zip(ids(len(labels)), labels))


# --- label sets are the judge's ---------------------------------------------------

def test_label_sets_match_judge_py():
    def literals(model):
        return set(get_args(model.model_fields["label"].annotation))
    assert set(LABEL_SETS["support"]) == literals(SupportVerdict)
    assert set(LABEL_SETS["premise"]) == literals(PremiseVerdict)
    assert set(LABEL_SETS["choice"]) == literals(ChoiceVerdict)
    assert set(LABEL_SETS["rubric_mention"]) | set(LABEL_SETS["rubric_must_not"]) == literals(RubricItemVerdict)


# --- statistics against hand-computed values --------------------------------------

def test_kappa_and_ac1_textbook_2x2():
    # po = 0.70; pe(kappa) = .5*.6 + .5*.4 = .50 -> kappa 0.40
    # pi_y = .55; pe(AC1) = 2*.55*.45 = .495 -> AC1 = .205/.505
    a, b = table(20, 5, 10, 15)
    assert cohen_kappa(a, b, YN) == pytest.approx(0.40)
    assert gwet_ac1(a, b, YN) == pytest.approx(0.205 / 0.505)
    assert raw_agreement(a, b) == pytest.approx(0.70)


def test_perfect_agreement():
    a, b = table(30, 0, 0, 20)
    assert cohen_kappa(a, b, YN) == pytest.approx(1.0)
    assert gwet_ac1(a, b, YN) == pytest.approx(1.0)


def test_K1_kappa_undefined_when_both_use_one_label():
    a, b = table(40, 0, 0, 0)
    assert cohen_kappa(a, b, YN) is None          # not 0, not 1
    assert gwet_ac1(a, b, YN) == pytest.approx(1.0)


def test_prevalence_paradox_low_kappa_high_ac1():
    # 91% agreement on a 95% majority label: kappa ~0.13, AC1 ~0.90
    a, b = table(90, 5, 4, 1)
    assert raw_agreement(a, b) == pytest.approx(0.91)
    assert cohen_kappa(a, b, YN) == pytest.approx((0.91 - 0.896) / 0.104)
    assert gwet_ac1(a, b, YN) > 0.85


def test_ac1_uses_full_label_set_kappa_does_not():
    a, b = table(30, 5, 5, 10, y="supported", n="not_supported")
    two = ["supported", "not_supported"]
    three = LABEL_SETS["support"]
    assert cohen_kappa(a, b, two) == pytest.approx(cohen_kappa(a, b, three))
    assert gwet_ac1(a, b, two) != pytest.approx(gwet_ac1(a, b, three))


def test_K2_unknown_label_raises():
    with pytest.raises(ValueError, match="outside"):
        cohen_kappa(["y", "maybe"], ["y", "n"], YN)


def test_unequal_lengths_raise():
    with pytest.raises(ValueError, match="unequal"):
        cohen_kappa(["y"], ["y", "n"], YN)
    with pytest.raises(ValueError, match="unequal"):
        raw_agreement(["y"], [])


def test_confusion_table_and_prevalence():
    a, b = table(20, 5, 10, 15)
    t = confusion_table(a, b, YN)
    assert t == {"y": {"y": 20, "n": 5}, "n": {"y": 10, "n": 15}}
    p = prevalence(a, b, YN)
    assert p["pooled_share"] == {"y": pytest.approx(0.55), "n": pytest.approx(0.45)}
    assert p["majority_share"] == pytest.approx(0.55)
    assert p["first_counts"] == {"y": 25, "n": 25}


def test_empty_input_is_undefined_not_an_error():
    s = agreement_stats([], [], YN, n_boot=10)
    assert s["n"] == 0 and s["kappa"] is None and s["raw_agreement"] is None
    assert s["bootstrap"]["ci"]["kappa"] is None


# --- bootstrap --------------------------------------------------------------------

def test_bootstrap_is_reproducible_and_brackets_the_estimate():
    a, b = table(40, 6, 4, 30)
    r1 = bootstrap_ci(a, b, YN, n_boot=300, seed=7)
    r2 = bootstrap_ci(a, b, YN, n_boot=300, seed=7)
    assert r1 == r2
    lo, hi = r1["ci"]["kappa"]
    assert lo < cohen_kappa(a, b, YN) < hi


def test_K4_bootstrap_resamples_whole_clusters():
    a, b = table(40, 6, 4, 30)
    clusters = [f"q{k // 4}" for k in range(len(a))]     # 4 items per question
    r = bootstrap_ci(a, b, YN, clusters=clusters, n_boot=200)
    assert r["n_clusters"] == 20
    with pytest.raises(ValueError, match="clusters"):
        bootstrap_ci(a, b, YN, clusters=clusters[:-1])


def test_bootstrap_counts_undefined_replicates():
    a, b = table(19, 0, 0, 1)                   # many resamples contain only "y"
    r = bootstrap_ci(a, b, YN, n_boot=200)
    assert r["n_undefined"]["kappa"] > 0


# --- J4-J7 ------------------------------------------------------------------------

T = "rubric_must_not"
V, N = "violated", "not_violated"


def humans_agree(n=100):
    labels = [V] * (n // 2) + [N] * (n - n // 2)
    m = as_map(labels)
    return m, dict(m), dict(m)          # first, second, reconciled


def judge_flipping(reconciled, flip_v, flip_n):
    """Judge = reconciled, with flip_v 'violated' and flip_n 'not_violated' items flipped."""
    j, fv, fn = {}, flip_v, flip_n
    for i, lab in reconciled.items():
        if lab == V and fv:
            j[i], fv = N, fv - 1
        elif lab == N and fn:
            j[i], fn = V, fn - 1
        else:
            j[i] = lab
    return j


def test_J4_human_check_alone():
    a, b, _ = humans_agree()
    r = check_humans(T, a, b, n_boot=50)
    assert r["checks"]["J4"]["status"] == "pass" and r["human_human"]["kappa"] == pytest.approx(1)


def test_accepted_when_J4_to_J7_hold():
    a, b, rec = humans_agree()
    r = evaluate_item_type(T, a, b, rec, judge_flipping(rec, 2, 2), n_boot=100)
    assert r["judge_vs_reconciled"]["kappa"] == pytest.approx(0.92)
    assert r["verdict"] == "accepted"
    assert all(c["status"] == "pass" for c in r["checks"].values())


def test_K5_J4_failure_means_judge_not_tested():
    a = as_map([V, N] * 25)
    b = as_map([V, V, N, N] * 12 + [V, N])        # about chance agreement
    rec = dict(a)
    r = evaluate_item_type(T, a, b, rec, dict(rec), n_boot=50)
    assert r["checks"]["J4"]["status"] == "fail"
    assert r["verdict"] == "not_tested"           # even though the judge matches perfectly


def test_J6_judge_too_far_below_humans():
    a, b, rec = humans_agree()
    r = evaluate_item_type(T, a, b, rec, judge_flipping(rec, 4, 3), n_boot=100)
    assert r["checks"]["J5"]["status"] == "pass"
    assert r["checks"]["J6"]["value"] == pytest.approx(1 - 0.86)
    assert r["checks"]["J6"]["status"] == "fail"
    assert r["verdict"] == "rejected"


def test_K6_prevalence_case_is_flagged_never_accepted():
    # reconciled: 95 not_violated / 5 violated; judge agrees on 91
    rec = as_map([N] * 95 + [V] * 5)
    judge = dict(rec)
    keys = list(rec)
    for k in keys[:5]:          # 5 N -> V
        judge[k] = V
    for k in keys[95:99]:       # 4 V -> N
        judge[k] = N
    r = evaluate_item_type(T, dict(rec), dict(rec), rec, judge, n_boot=100)
    jh = r["judge_vs_reconciled"]
    assert jh["raw_agreement"] == pytest.approx(0.91)
    assert jh["kappa"] < 0.61 and jh["ac1"] >= 0.61
    assert r["prevalence_flag"] and r["verdict"] == "prevalence_review"


def test_K3_unparsed_judge_outputs_excluded_but_reported():
    a, b, rec = humans_agree()
    judge = dict(rec)
    missing = list(judge)[:10]
    for k in missing:
        judge[k] = None
    r = evaluate_item_type(T, a, b, rec, judge, n_boot=50)
    jh = r["judge_vs_reconciled"]
    assert jh["n"] == 90 and jh["n_missing"] == 10 and jh["missing_ids"] == sorted(missing)
    assert jh["raw_agreement"] == pytest.approx(1.0)
    assert jh["agreement_missing_as_disagreement"] == pytest.approx(0.90)


def test_mismatched_item_sets_raise():
    a, b, rec = humans_agree(10)
    with pytest.raises(ValueError, match="different items"):
        check_humans(T, a, dict(list(b.items())[:-1]))
    with pytest.raises(ValueError, match="reconciled"):
        evaluate_item_type(T, a, b, dict(list(rec.items())[:-1]), rec, n_boot=10)
    with pytest.raises(ValueError, match="no human labelled"):
        evaluate_item_type(T, a, b, rec, {**rec, "extra": V}, n_boot=10)


def test_threshold_boundaries_are_inclusive():
    assert kappa._ge(0.61)(0.6099999999999999)
    assert not kappa._ge(0.61)(0.6099)


def test_small_item_types_are_flagged_underpowered():
    a, b, rec = humans_agree(18)                  # e.g. 6 false-premise questions x 3 models
    r = evaluate_item_type(T, a, b, rec, judge_flipping(rec, 1, 0), n_boot=200)
    assert r["underpowered"]


def test_report_contains_every_J3_number():
    a, b, rec = humans_agree()
    text = format_report(evaluate_item_type(T, a, b, rec, judge_flipping(rec, 2, 2), n_boot=50))
    for word in ("kappa", "AC1", "raw agreement", "prevalence", "confusion", "J4", "J5", "J6", "J7", "verdict"):
        assert word in text


# --- files and CLI ----------------------------------------------------------------

def write_sheet(path, rows):
    path.write_text("item_id,item_type,label\n" + "".join(f"{i},{t},{l}\n" for i, t, l in rows),
                    encoding="utf-8")


def test_read_labels_validates(tmp_path):
    p = tmp_path / "s.csv"
    write_sheet(p, [("a", "support", "supported"), ("b", "premise", "corrects")])
    assert read_labels(p) == {"support": {"a": "supported"}, "premise": {"b": "corrects"}}
    write_sheet(p, [("a", "support", "")])
    with pytest.raises(ValueError, match="no label"):
        read_labels(p)
    assert read_labels(p, allow_blank=True) == {"support": {"a": None}}
    write_sheet(p, [("a", "suport", "supported")])
    with pytest.raises(ValueError, match="unknown item_type"):
        read_labels(p)
    write_sheet(p, [("a", "support", "supported"), ("a", "support", "partial")])
    with pytest.raises(ValueError, match="twice"):
        read_labels(p)


def test_cli_human_stage_then_full(tmp_path, capsys):
    rows = [(f"i{k}", "support", "supported" if k % 3 else "partial") for k in range(30)]
    for name in ("a", "b", "rec"):
        write_sheet(tmp_path / f"{name}.csv", rows)
    write_sheet(tmp_path / "judge.csv", [(i, t, "" if i == "i1" else lab) for i, t, lab in rows])
    kappa.main(["--a", str(tmp_path / "a.csv"), "--b", str(tmp_path / "b.csv"), "--n-boot", "20"])
    out = capsys.readouterr().out
    assert "== support" in out and "J4 pass" in out and "J5" not in out
    kappa.main(["--a", str(tmp_path / "a.csv"), "--b", str(tmp_path / "b.csv"),
                "--reconciled", str(tmp_path / "rec.csv"), "--judge", str(tmp_path / "judge.csv"),
                "--n-boot", "20", "--json", str(tmp_path / "r.json")])
    out = capsys.readouterr().out
    assert "verdict: accepted" in out and "1 judge outputs unparsed" in out
    assert (tmp_path / "r.json").exists()
