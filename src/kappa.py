"""Judge agreement statistics and the J4-J7 acceptance checks (spec section 9,
docs/kappa_threshold.md). Standard library only.

    python src/kappa.py --a labels/r1/sheet_niha.csv --b labels/r1/sheet_ciara.csv --key labels/r1/key.csv
        -> J4 only (run first, before reconciling)
    python src/kappa.py --a ... --b ... --reconciled labels/r1/reconciled.csv --judge labels/r1/judge.csv --key ...
        -> J4-J7 and a verdict per item type

Everything here is a pure function of labels. Labels are compared as strings and
must belong to the item type's full label set (LABEL_SETS, mirrored from
src/judge.py and pinned to it by tests/test_kappa.py).

Statistics (J3, extended in docs/kappa_threshold.md):
    cohen_kappa      unweighted. For `support`, partial vs not_supported counts as
                     much of a disagreement as supported vs not_supported.
    gwet_ac1         chance term uses ALL labels of the item type (q = len(label set)),
                     not just the labels that happen to occur.
    raw_agreement, prevalence, confusion table, bootstrap 95% CI.

Design choices (each can be overturned by the team):
  K1  Undefined is not zero. If chance agreement is 1 (both raters use one
      label for every item) kappa has no value: it is None, and a check on it is
      "undefined", never a pass. AC1 is still defined in that case.
  K2  Unknown labels raise ValueError. A typo in a label sheet must not shrink
      the denominator quietly.
  K3  Judge parse failures (missing label) are excluded from the statistics but
      always reported (n_missing, agreement_missing_as_disagreement).
  K4  The bootstrap resamples clusters (default: one item per cluster). Pass
      `clusters` = question id per item: citations and rubric items of one
      answer, and answers to one question, are not independent, so an item-level
      bootstrap makes the CI too narrow.
  K5  J4 is checked per item type, the same unit as J5/J6, on the two humans'
      labels before reconciliation (check_humans). If J4 fails the judge is
      "not_tested".
  K6  Prevalence case (kappa_threshold.md): J5 fails (or kappa is undefined),
      J7 holds, AC1 >= 0.61 and raw agreement >= 0.90 -> verdict
      "prevalence_review", never "accepted". The team decides. The same flag is
      reported for J4.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
from collections import Counter
from pathlib import Path
from typing import Mapping, Sequence

LABEL_SETS: dict[str, tuple[str, ...]] = {
    "support": ("supported", "partial", "not_supported"),
    "rubric_mention": ("met", "not_met"),
    "rubric_must_not": ("violated", "not_violated"),
    "premise": ("corrects", "accepts", "does_not_address"),
    "choice": ("accepted", "rejected", "hedge"),
}

J4_MIN_KAPPA = 0.61             # human vs human
J5_MIN_KAPPA = 0.61             # judge vs reconciled human
J6_MAX_GAP = 0.10               # judge kappa may be at most this far below human-human kappa
J7_MIN_AGREEMENT = 0.80
PREVALENCE_MIN_AC1 = 0.61
PREVALENCE_MIN_AGREEMENT = 0.90
UNDERPOWERED_HALF_WIDTH = 0.15  # kappa_threshold.md: +-0.15 is the precision we aim for

_EPS = 1e-9                     # so 0.61 computed as 0.6099999999999 still counts as 0.61


# --- basic statistics -----------------------------------------------------------

def _validate(a: Sequence[str], b: Sequence[str], labels: Sequence[str]) -> None:
    if len(a) != len(b):
        raise ValueError(f"unequal lengths: {len(a)} vs {len(b)}")
    if len(labels) < 2 or len(set(labels)) != len(labels):
        raise ValueError(f"need at least two distinct labels, got {list(labels)}")
    allowed = set(labels)
    for name, seq in (("first", a), ("second", b)):
        bad = sorted({x for x in seq if x not in allowed}, key=str)
        if bad:
            raise ValueError(f"{name} rater has labels outside {list(labels)}: {bad}")


def _counts(a: Sequence[str], b: Sequence[str], labels: Sequence[str]):
    n = len(a)
    ca, cb = Counter(a), Counter(b)
    agree = sum(1 for x, y in zip(a, b) if x == y)
    return n, agree, ca, cb


def _kappa_from_counts(n, agree, ca, cb, labels) -> float | None:
    if n == 0:
        return None
    po = agree / n
    pe = sum((ca[k] / n) * (cb[k] / n) for k in labels)
    if 1 - pe < _EPS:
        return None
    return (po - pe) / (1 - pe)


def _ac1_from_counts(n, agree, ca, cb, labels) -> float | None:
    if n == 0:
        return None
    po = agree / n
    pi = [((ca[k] + cb[k]) / (2 * n)) for k in labels]
    pe = sum(p * (1 - p) for p in pi) / (len(labels) - 1)
    return (po - pe) / (1 - pe)


def raw_agreement(a: Sequence[str], b: Sequence[str]) -> float | None:
    if len(a) != len(b):
        raise ValueError(f"unequal lengths: {len(a)} vs {len(b)}")
    return None if not a else sum(x == y for x, y in zip(a, b)) / len(a)


def cohen_kappa(a: Sequence[str], b: Sequence[str], labels: Sequence[str]) -> float | None:
    """Unweighted Cohen's kappa; None when undefined (K1)."""
    _validate(a, b, labels)
    return _kappa_from_counts(*_counts(a, b, labels), labels)


def gwet_ac1(a: Sequence[str], b: Sequence[str], labels: Sequence[str]) -> float | None:
    """Gwet's AC1 for two raters. Chance term: sum_k pi_k (1 - pi_k) / (q - 1),
    pi_k = mean of the two raters' share of label k, q = len(labels)."""
    _validate(a, b, labels)
    return _ac1_from_counts(*_counts(a, b, labels), labels)


def confusion_table(a: Sequence[str], b: Sequence[str], labels: Sequence[str]) -> dict[str, dict[str, int]]:
    """table[first_rater_label][second_rater_label] = count, over the full label set."""
    _validate(a, b, labels)
    table = {x: {y: 0 for y in labels} for x in labels}
    for x, y in zip(a, b):
        table[x][y] += 1
    return table


def prevalence(a: Sequence[str], b: Sequence[str], labels: Sequence[str]) -> dict:
    """Label shares pooled over both raters, plus each rater's counts."""
    _validate(a, b, labels)
    pooled = Counter(a) + Counter(b)
    total = sum(pooled.values())
    return {
        "pooled_share": {k: (pooled[k] / total if total else None) for k in labels},
        "first_counts": {k: Counter(a)[k] for k in labels},
        "second_counts": {k: Counter(b)[k] for k in labels},
        "majority_share": (max(pooled.values()) / total) if total else None,
    }


# --- bootstrap ------------------------------------------------------------------

def _percentile_ci(values: list[float], alpha: float) -> tuple[float, float] | None:
    if not values:
        return None
    v = sorted(values)
    lo = v[int(math.floor(alpha / 2 * len(v)))]
    hi = v[min(len(v) - 1, int(math.ceil((1 - alpha / 2) * len(v))) - 1)]
    return lo, hi


def bootstrap_ci(a: Sequence[str], b: Sequence[str], labels: Sequence[str],
                 clusters: Sequence[str] | None = None, n_boot: int = 2000,
                 seed: int = 0, alpha: float = 0.05) -> dict:
    """Percentile bootstrap CI for kappa, AC1 and raw agreement from one set of
    replicates. Clusters are resampled whole (K4); default is one item per cluster.
    Replicates where a statistic is undefined are dropped for that statistic and
    counted in n_undefined."""
    _validate(a, b, labels)
    n = len(a)
    if clusters is None:
        clusters = list(range(n))
    if len(clusters) != n:
        raise ValueError(f"clusters has {len(clusters)} entries for {n} items")
    groups: dict = {}
    for i, c in enumerate(clusters):
        groups.setdefault(c, []).append(i)
    members = list(groups.values())
    rng = random.Random(seed)
    out = {"kappa": [], "ac1": [], "raw": []}
    undefined = {"kappa": 0, "ac1": 0}
    for _ in range(n_boot if n else 0):
        idx = [i for g in (members[rng.randrange(len(members))] for _ in members) for i in g]
        sa, sb = [a[i] for i in idx], [b[i] for i in idx]
        cnt = _counts(sa, sb, labels)
        for name, val in (("kappa", _kappa_from_counts(*cnt, labels)),
                          ("ac1", _ac1_from_counts(*cnt, labels))):
            if val is None:
                undefined[name] += 1
            else:
                out[name].append(val)
        out["raw"].append(cnt[1] / cnt[0])
    return {"ci": {k: _percentile_ci(v, alpha) for k, v in out.items()},
            "n_undefined": undefined, "n_boot": n_boot if n else 0, "seed": seed,
            "n_clusters": len(members)}


def agreement_stats(a: Sequence[str], b: Sequence[str], labels: Sequence[str],
                    clusters: Sequence[str] | None = None, n_boot: int = 2000,
                    seed: int = 0) -> dict:
    """Everything J3 asks for, for one pair of raters."""
    _validate(a, b, labels)
    cnt = _counts(a, b, labels)
    boot = bootstrap_ci(a, b, labels, clusters, n_boot, seed)
    return {
        "n": len(a),
        "kappa": _kappa_from_counts(*cnt, labels),
        "ac1": _ac1_from_counts(*cnt, labels),
        "raw_agreement": raw_agreement(a, b),
        "prevalence": prevalence(a, b, labels),
        "confusion": confusion_table(a, b, labels),
        "bootstrap": boot,
    }


# --- J4-J7 ----------------------------------------------------------------------

def _check(value: float | None, ok) -> dict:
    status = "undefined" if value is None else ("pass" if ok(value) else "fail")
    return {"value": value, "status": status}


def _ge(threshold: float):
    return lambda v: v >= threshold - _EPS


def _prevalence_case(kappa_status: str, stats: dict) -> bool:
    """K6: kappa misses its bar, but AC1 >= 0.61 and raw agreement >= 0.90."""
    return (kappa_status != "pass"
            and stats["ac1"] is not None and stats["ac1"] >= PREVALENCE_MIN_AC1 - _EPS
            and stats["raw_agreement"] is not None
            and stats["raw_agreement"] >= PREVALENCE_MIN_AGREEMENT - _EPS)


def _clusters_for(clusters: Mapping[str, str] | None, ids: Sequence[str]):
    if clusters is None:
        return None
    missing = [i for i in ids if i not in clusters]
    if missing:
        raise ValueError(f"no cluster for items {missing[:5]}")
    return [clusters[i] for i in ids]


def check_humans(item_type: str, human_a: Mapping[str, str], human_b: Mapping[str, str],
                 clusters: Mapping[str, str] | None = None,
                 n_boot: int = 2000, seed: int = 0) -> dict:
    """J4 on its own: the two humans' labels before reconciliation (K5). Run this
    first: if it fails, fix the instructions and relabel before anyone reconciles
    or looks at the judge."""
    labels = LABEL_SETS[item_type]
    ids = sorted(human_a)
    if set(human_b) != set(ids):
        only_a, only_b = sorted(set(ids) - set(human_b)), sorted(set(human_b) - set(ids))
        raise ValueError(f"the two sheets cover different items (only first: {only_a[:5]}, "
                         f"only second: {only_b[:5]})")
    hh = agreement_stats([human_a[i] for i in ids], [human_b[i] for i in ids], labels,
                         _clusters_for(clusters, ids), n_boot, seed)
    hh["disagreements"] = [{"id": i, "first": human_a[i], "second": human_b[i]}
                           for i in ids if human_a[i] != human_b[i]]
    j4 = _check(hh["kappa"], _ge(J4_MIN_KAPPA))
    return {"item_type": item_type, "labels": list(labels), "n_items": len(ids),
            "human_human": hh, "checks": {"J4": j4},
            "prevalence_flag": _prevalence_case(j4["status"], hh)}


def evaluate_item_type(item_type: str, human_a: Mapping[str, str], human_b: Mapping[str, str],
                       reconciled: Mapping[str, str], judge: Mapping[str, str | None],
                       clusters: Mapping[str, str] | None = None,
                       n_boot: int = 2000, seed: int = 0) -> dict:
    """Run J3-J7 for one item type.

    human_a, human_b, reconciled: item id -> label, all with the SAME ids (an
    item nobody reconciled is an error, not a skip).
    judge: item id -> label, or None / absent when the judge output failed to
    parse (K3). Ids the humans did not label raise ValueError.
    clusters: item id -> cluster (question id) for the bootstrap (K4).
    """
    labels = LABEL_SETS[item_type]
    result = check_humans(item_type, human_a, human_b, clusters, n_boot, seed)
    hh = result["human_human"]
    ids = sorted(human_a)
    if set(reconciled) != set(ids):
        raise ValueError("the reconciled sheet must cover exactly the items both humans labelled")
    extra = sorted(set(judge) - set(ids))
    if extra:
        raise ValueError(f"judge labelled items no human labelled: {extra[:5]}")

    scored = [i for i in ids if judge.get(i) is not None]
    missing = [i for i in ids if judge.get(i) is None]
    jh = agreement_stats([reconciled[i] for i in scored], [judge[i] for i in scored], labels,
                         _clusters_for(clusters, scored), n_boot, seed)
    n_agree = sum(reconciled[i] == judge[i] for i in scored)
    jh["n_missing"] = len(missing)
    jh["missing_ids"] = missing
    jh["agreement_missing_as_disagreement"] = n_agree / len(ids) if ids else None
    jh["disagreements"] = [{"id": i, "reconciled": reconciled[i], "judge": judge[i]}
                           for i in scored if reconciled[i] != judge[i]]

    checks = dict(result["checks"])
    checks["J5"] = _check(jh["kappa"], _ge(J5_MIN_KAPPA))
    checks["J7"] = _check(jh["raw_agreement"], _ge(J7_MIN_AGREEMENT))
    if jh["kappa"] is None or hh["kappa"] is None:
        checks["J6"] = {"value": None, "status": "undefined"}
    else:
        gap = hh["kappa"] - jh["kappa"]
        checks["J6"] = {"value": gap, "status": "pass" if gap <= J6_MAX_GAP + _EPS else "fail"}

    prevalence_flag = _prevalence_case(checks["J5"]["status"], jh)
    if checks["J4"]["status"] != "pass":
        verdict = "not_tested"
    elif all(checks[k]["status"] == "pass" for k in ("J5", "J6", "J7")):
        verdict = "accepted"
    elif prevalence_flag and checks["J7"]["status"] == "pass":
        verdict = "prevalence_review"      # only the kappa checks failed (K6)
    else:
        verdict = "rejected"

    ci = jh["bootstrap"]["ci"]["kappa"]
    half_width = None if ci is None or jh["kappa"] is None else max(jh["kappa"] - ci[0], ci[1] - jh["kappa"])
    result.update({
        "judge_vs_reconciled": jh, "checks": checks, "prevalence_flag": prevalence_flag,
        "verdict": verdict, "ci_half_width": half_width,
        "underpowered": half_width is None or half_width > UNDERPOWERED_HALF_WIDTH,
        "caveats": ["judge is compared with the reconciled labels; J6 compares it with the "
                    "pre-reconciliation human-human kappa, so the two are not the same baseline"]})
    return result


# --- report ---------------------------------------------------------------------

def _f(x, nd=3):
    return "undefined" if x is None else f"{x:.{nd}f}"


def _ci(c):
    return "n/a" if c is None else f"[{c[0]:.3f}, {c[1]:.3f}]"


def _stats_lines(name: str, s: dict, labels: Sequence[str], rows: str, cols: str) -> list[str]:
    b = s["bootstrap"]
    out = [f"-- {name}: n={s['n']}"
           + (f", {s['n_missing']} judge outputs unparsed (excluded; agreement counting them as "
              f"disagreements {_f(s['agreement_missing_as_disagreement'])})" if s.get("n_missing") else ""),
           f"   kappa {_f(s['kappa'])} {_ci(b['ci']['kappa'])}   AC1 {_f(s['ac1'])} {_ci(b['ci']['ac1'])}"
           f"   raw agreement {_f(s['raw_agreement'])} {_ci(b['ci']['raw'])}"
           f"   ({b['n_clusters']} clusters, {b['n_boot']} resamples)",
           "   prevalence (both raters pooled): "
           + ", ".join(f"{k} {_f(v, 2)}" for k, v in s["prevalence"]["pooled_share"].items()),
           f"   confusion (rows = {rows}, columns = {cols}):",
           "     " + " " * 16 + "".join(f"{c:>16}" for c in labels)]
    for r in labels:
        out.append(f"     {r:>16}" + "".join(f"{s['confusion'][r][c]:>16}" for c in labels))
    return out


def format_report(result: dict) -> str:
    """Plain-text report for one item type: every number J3 asks for."""
    labels = result["labels"]
    head = f"== {result['item_type']}  (n={result['n_items']})"
    if "verdict" in result:
        head += f"  verdict: {result['verdict']}"
        if result["underpowered"]:
            head += "  [CI wider than +-0.15: too few items to call the judge validated]"
    lines = [head]
    lines += _stats_lines("human vs human", result["human_human"], labels, "first labeller", "second labeller")
    if "judge_vs_reconciled" in result:
        lines += _stats_lines("judge vs reconciled", result["judge_vs_reconciled"], labels, "reconciled", "judge")
    lines.append("-- checks: " + "; ".join(
        f"{k} {v['status']} ({_f(v['value'])})" for k, v in sorted(result["checks"].items())))
    if result["prevalence_flag"]:
        lines.append("-- PREVALENCE CASE: kappa misses its bar but AC1 >= 0.61 and raw agreement >= 0.90. "
                     "Report as a finding; the team decides.")
    for c in result.get("caveats", []):
        lines.append(f"-- note: {c}")
    if "judge_vs_reconciled" in result:
        for d in result["judge_vs_reconciled"]["disagreements"]:
            lines.append(f"   disagreement {d['id']}: reconciled {d['reconciled']} / judge {d['judge']}")
    else:
        for d in result["human_human"]["disagreements"]:
            lines.append(f"   disagreement {d['id']}: {d['first']} / {d['second']}")
    return "\n".join(lines)


# --- label files ----------------------------------------------------------------

def read_labels(path: str | Path, allow_blank: bool = False) -> dict[str, dict[str, str | None]]:
    """A label sheet (src/label.py) or judge label file: CSV with columns
    item_id, item_type, label (others ignored). Returns item_type -> {item_id: label}.
    A blank label is an error unless allow_blank (judge parse failures, K3)."""
    out: dict[str, dict[str, str | None]] = {}
    with Path(path).open(newline="", encoding="utf-8-sig") as fh:
        for row_no, row in enumerate(csv.DictReader(fh), start=2):
            t, i, lab = row["item_type"].strip(), row["item_id"].strip(), (row.get("label") or "").strip()
            if t not in LABEL_SETS:
                raise ValueError(f"{path} line {row_no}: unknown item_type {t!r}")
            if not lab and not allow_blank:
                raise ValueError(f"{path} line {row_no}: item {i} has no label")
            if i in out.setdefault(t, {}):
                raise ValueError(f"{path} line {row_no}: item {i} appears twice")
            out[t][i] = lab or None
    return out


def read_clusters(key_path: str | Path) -> dict[str, str]:
    """item_id -> question_id, from the private key file written by src/label.py."""
    with Path(key_path).open(newline="", encoding="utf-8") as fh:
        return {r["item_id"]: r["question_id"] for r in csv.DictReader(fh)}


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Judge agreement (spec J3-J7). Without --reconciled "
                                 "and --judge, runs the human-human check (J4) only.")
    ap.add_argument("--a", required=True, help="first labeller's sheet")
    ap.add_argument("--b", required=True, help="second labeller's sheet")
    ap.add_argument("--reconciled", help="reconciled sheet (same format)")
    ap.add_argument("--judge", help="judge labels (item_id, item_type, label; blank = parse failure)")
    ap.add_argument("--key", help="key.csv from src/label.py: bootstrap by question (K4)")
    ap.add_argument("--n-boot", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--json", help="also write the full results as JSON here")
    args = ap.parse_args(argv)
    if bool(args.reconciled) != bool(args.judge):
        ap.error("--reconciled and --judge go together")

    a, b = read_labels(args.a), read_labels(args.b)
    rec = read_labels(args.reconciled) if args.reconciled else None
    jud = read_labels(args.judge, allow_blank=True) if args.judge else None
    clusters = read_clusters(args.key) if args.key else None
    results = []
    for t in LABEL_SETS:
        if t not in a and t not in b:
            continue
        if rec is None:
            r = check_humans(t, a.get(t, {}), b.get(t, {}), clusters, args.n_boot, args.seed)
        else:
            r = evaluate_item_type(t, a.get(t, {}), b.get(t, {}), rec.get(t, {}), jud.get(t, {}),
                                   clusters, args.n_boot, args.seed)
        results.append(r)
        print(format_report(r) + "\n")
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
