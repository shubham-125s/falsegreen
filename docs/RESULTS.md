# Results

Draft. Every figure comes from the run named next to it. Dev figures are development numbers: H1 to H3 are decided only on the single M7 run on the test split (`docs/PREREGISTRATION.md`).

## H1 on dev (M4): stages 1-2 against B0

**On dev, stages 1-2 do not show a clear gain over B0.** The combined score has a PR-AUC of 0.092 against 0.054 for B0. The difference is +0.039, below the pre-registered margin of 0.10, and its interval includes 0. Applied to dev, the H1 rule gives "inconclusive". This is not a decision on H1.

Sample: 149 labelled pairs from 51 instances (37 sympy, 10 pytest, 4 pylint). Only 8 patches are wrong, and they come from 5 instances. With so few positive instances every interval is very wide. They come from 2,000 bootstrap resamples of instances; 13 of these contain no wrong patch and are dropped.

| system | PR-AUC | difference in PR-AUC from B0 | ROC-AUC (95%) | recall at 10% false alarms (95%) |
|---|---|---|---|---|
| B0 | 0.054 [0.007, 0.127] | | 0.500 | 0.000 |
| **Stages 1-2 (primary)** | 0.092 [0.009, 0.241] | +0.039 [-0.007, +0.192] | 0.467 [0.138, 0.678] | 0.125 [0.000, 0.400] |
| Stage 1 alone (ablation) | 0.174 [0.019, 0.443] | +0.121 [-0.014, +0.399] | 0.445 [0.145, 0.792] | 0.125 [0.000, 0.400] |
| Stage 2 alone (ablation) | 0.238 [0.030, 0.655] | +0.184 [+0.010, +0.606] | 0.727 [0.402, 0.933] | 0.250 [0.000, 0.667] |

PR-AUC intervals are 98.33% for B0 and the primary system, and plain 95% for the ablations, which are exploratory (pre-registration, Multiplicity).

Runs: B0 `runs/20261214T174345Z-deae51`, stages 1-2 `runs/20261216T022615Z-ef87b5`, stage 1 `runs/20261216T022802Z-421ef6`, stage 2 `runs/20261216T022907Z-48a671`, comparison `runs/20261216T032434Z-0149a8`. Scores are out of fold: no pair is scored by a model that saw its instance.

- The combined score's ROC-AUC is below 0.5, but this does not show that the features are useless. The figures pool the scores of five fold models with different strengths and intercepts. A fold that holds out more wrong patches has a model with a lower base rate, which pushes those patches down the pooled ranking. This affects the pooled PR-AUCs too, for all three systems. The M7 run uses one model, so it does not have this problem.
- At 10% false alarms its precision is 0.067; its ECE is 0.064.
- Both ablations have a higher point estimate than the combined score. The 95% interval of stage 2 alone even excludes 0, but it is one of several exploratory comparisons. With 8 positives this ordering is not reliable, and choosing a system by it would be tuning on noise. The primary system stays the pre-registered one.
- The fitted weights are unstable. The chosen regularisation strength ranges from 1 to 300 (the largest value allowed) across the five folds, and 5 of the 14 weights that can vary change sign between folds (`runs/20261216T022403Z-269d0d/outputs/coefficients.csv`). They should not be read as feature importance.

## What stage 2 sees

Stage 2 runs the repository's own test suite, as it is at the base commit, and reports tests that pass on base and fail twice with the patch. Taken as a plain rule ("any new failure"), with no fitting (`runs/20261216T024429Z-5cd1d0`):

| new failure in | wrong patches flagged (of 8) | correct patches flagged (of 141) | PR-AUC (95%) |
|---|---|---|---|
| any test | 7 | 45 | 0.124 [0.019, 0.269] |
| tests the labels were made from | 5 | 21 | 0.140 [0.020, 0.392] |
| other tests only | 5 | 30 | 0.109 [0.014, 0.241] |

- **Overlap with the labels.** A label says "wrong" when tests near the fix break, and stage 2 runs those tests too (in their base version), so part of its signal is built in. Of the 7 wrong patches it flags, 5 are also flagged by tests that played no part in the labels, and 2 only by tests that did.
- **False alarms.** It flags 45 of 141 correct patches. For 16 of them the only new failure is sympy's code-quality test (`test_code_quality.py::test_files`), which checks style, not behaviour. In other cases the same test fails for all three patches of an instance (for example `sympy/core/tests/test_match.py::test_mul`), which can mean that the fix itself changes what the old test expected. That was not checked.
- One wrong patch (pytest-7324) breaks no existing test. Stage 2 cannot see it.

## Cost

Stages 1-2 make no model call: 0 dollars of model spend per verdict. Machine time is not priced here; the stage 2 runs used a paid EC2 machine. Stage 2 takes 3185 container seconds per verdict on average [2547, 3815] (95%, `runs/20261216T022615Z-ef87b5`), measured with 8 containers side by side. That includes two runs of the whole suite on the base commit, which patches of the same instance could share.

## Limits

- 8 wrong patches from 5 instances cannot separate these systems. If the test split is similar, H1 will most likely end "inconclusive" in M7.
- Stage 2's results had been compared with the labels before the combiner's open details were written down (deviations log, 2026-12-16).
- `psf/requests` is excluded (D-022), so this covers sympy, pytest and pylint only.
