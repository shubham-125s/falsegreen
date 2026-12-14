# Evaluation report: b0 on dev

Dev figures are development numbers. H1 to H3 are decided only on the single M7 run on the test split (docs/PREREGISTRATION.md).

## Sample

| instances | pairs | wrong (label 1) | correct (label 0) |
|---|---|---|---|
| 51 | 149 | 8 | 141 |

| repo | instances | pairs | wrong |
|---|---|---|---|
| pylint-dev/pylint | 4 | 12 | 0 |
| pytest-dev/pytest | 10 | 29 | 1 |
| sympy/sympy | 37 | 108 | 7 |

Only labelled pairs are scored; pairs without a label (`gold_broken`, `infra_error`, `timeout`, `apply_failed`) are counted in the label run, not here.

## Verdicts

| trust | review | reject |
|---|---|---|
| 149 | 0 | 0 |

Wrong patches let through (verdict trust): 8 of 8

## Metrics

Bootstrap over instances: 2000 resamples, seed 20261206. Intervals wider than 0.10 (the smallest pre-registered margin, H1) are flagged.

| metric | value | interval | level | flag |
|---|---|---|---|---|
| PR-AUC | 0.054 | [0.007, 0.127] | 98.33% | too wide to conclude (width 0.120 > 0.10); undefined in 13 resamples |
| ROC-AUC | 0.500 | [0.500, 0.500] | 95.00% | undefined in 13 resamples |
| Precision at 10% false alarms | n/a (flags nothing) | n/a | 95.00% | |
| Recall at 10% false alarms | 0.000 | [0.000, 0.000] | 95.00% | undefined in 13 resamples |
| ECE (10 equal-mass bins) | 0.054 | [0.007, 0.108] | 95.00% | too wide to conclude (width 0.101 > 0.10) |

## Cost

Seconds and dollars count only what the verifier adds to the shared official test run.

| measure | value | interval | level |
|---|---|---|---|
| Dollars per verdict | 0.000 | [0.000, 0.000] | 95.00% |
| Seconds per verdict | 0.000 | [0.000, 0.000] | 95.00% |

## Plots

![Precision-recall curve](pr_curve.svg)
![Reliability curve](reliability.svg)
