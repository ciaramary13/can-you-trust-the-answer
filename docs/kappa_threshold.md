# Judge agreement threshold: proposal

- Status: PROPOSAL for team sign-off. Stuart (29 Oct) asked the team to research and choose a threshold before labelling.
- Closes the `OPEN ITEM` under spec section 9 once agreed.

## Recommendation

An LLM judge is accepted for an item type (S1 citation support, F1 false premise, R1 rubric items), and only for that type, if all of these hold on the blind-labelled set:

| ID | Rule | Why |
|----|------|-----|
| **J4** | Our two human labellers first agree with each other at **Cohen's κ ≥ 0.61**. If we don't, we fix the rubric and its examples and relabel. We do not test the judge yet. | If we can't agree, there's no stable answer for the judge to match. This is the WCTQ labelling problem from 19 Oct. |
| **J5** | Judge vs. reconciled human label: **κ ≥ 0.61** (point estimate). | 0.61 is where "substantial" agreement starts on the Landis & Koch scale. McHugh (2012) calls anything below 0.60 inadequate for research, and Han et al. (2025) flag LLM judges below 0.61 as not aligned with human evaluation. |
| **J6** | Judge vs. human κ is **no more than 0.10 below** our human-vs-human κ. | A judge is only as good as the comparison allows. Han et al. benchmark judges against human-human agreement rather than a fixed number. |
| **J7** | Raw agreement **≥ 80%**. | McHugh reports 80% as the common minimum. It also protects against the case below, where κ looks acceptable but too many labels are wrong in absolute terms. |

**Report with every κ (spec J3, extended):** raw % agreement, the full 2×2 table, how often each label occurs (prevalence), a bootstrap 95% CI, and **Gwet's AC1**.

## Why report AC1 alongside κ

κ can be low even when raters almost always agree, if one label dominates (Feinstein & Cicchetti, 1990). We expect exactly that: most citations will be "supported" and most `must_not` rubric items "not violated". In Wongpakaran et al. (2013), κ fell to 0.565 at 88-100% agreement while AC1 was 0.757. AC1 is not affected by prevalence the way κ is.

Our rule: **if κ fails J5 only because of prevalence (AC1 ≥ 0.61 and raw agreement ≥ 90%), we report it as a finding and the team decides. We do not quietly pass the judge.**

## How many items to label

The threshold means little if the confidence interval is wide. Approximate number of paired labels needed for a 95% CI of ±0.10 around κ = 0.7:

| Share of the most common label | Items for ±0.10 | Items for ±0.15 |
|---|---|---|
| 50% | ~200 | ~90 |
| 80% | ~330 | ~145 |
| 90% | ~600 | ~270 |

(Large-sample standard-error approximation for two raters and a binary label. Treat these as orders of magnitude.)

**What this means for us:** 40 questions × 3 models × ~2 citations is about 240 citation judgments, enough for ±0.15 on S1 even if labels are skewed. Rubric items and false-premise questions (2 questions) will be far too few for a reliable κ. For those, we propose reporting raw agreement and the disagreements one by one, not claiming a validated judge.

## Not proposed

- **Anything above 0.8.** That's what Han et al.'s human raters reached on their task, but with small n our CI will be wider than the gap between 0.7 and 0.8. A strict bar we can't measure isn't a meaningful bar.
- **One κ across all item types.** A judge that's good at citation support can be bad at false premise. Pooling hides that (spec J2 already sets the unit as each citation or each rubric item).

## Sources

- Landis, J.R. & Koch, G.G. (1977). The measurement of observer agreement for categorical data. *Biometrics* 33, 159-174.
- McHugh, M.L. (2012). Interrater reliability: the kappa statistic. *Biochemia Medica* 22(3), 276-282. https://www.biochemia-medica.com/en/journal/22/3/10.11613/BM.2012.031
- Feinstein, A.R. & Cicchetti, D.V. (1990). High agreement but low kappa: I. The problems of two paradoxes. *J Clin Epidemiol* 43(6), 543-549.
- Wongpakaran, N. et al. (2013). A comparison of Cohen's Kappa and Gwet's AC1. *BMC Med Res Methodol* 13, 61. https://link.springer.com/article/10.1186/1471-2288-13-61
- Han, S. et al. (2025). Judge's Verdict: A Comprehensive Analysis of LLM Judge Capability Through Human Agreement. arXiv:2510.09738. https://arxiv.org/abs/2510.09738
- Rao, D. & Callison-Burch, C. (2026). Agreement Metrics for LLM-as-Judge Evaluation: What to Report and Why. arXiv:2606.00093. https://www.alphaxiv.org/abs/2606.00093 (reporting checklist: confusion table, base rates, how abstentions and invalid outputs are handled)
