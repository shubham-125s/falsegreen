# Evaluation report: stage5 on dev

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
| 0 | 149 | 0 |

No verdict thresholds yet: they are set in M6, so every patch is marked `review`.

## Metrics

Bootstrap over instances: 2000 resamples, seed 20261206. Intervals wider than 0.10 (the smallest pre-registered margin, H1) are flagged.

| metric | value | interval | level | flag |
|---|---|---|---|---|
| PR-AUC | 0.356 | [0.032, 0.748] | 98.33% | too wide to conclude (width 0.716 > 0.10); undefined in 13 resamples |
| ROC-AUC | 0.922 | [0.775, 0.983] | 95.00% | too wide to conclude (width 0.208 > 0.10); undefined in 13 resamples |
| Precision at 10% false alarms | 0.300 | [0.000, 0.571] | 95.00% | too wide to conclude (width 0.571 > 0.10) |
| Recall at 10% false alarms | 0.750 | [0.167, 1.000] | 95.00% | too wide to conclude (width 0.833 > 0.10); undefined in 13 resamples |
| ECE (10 equal-mass bins) | 0.190 | [0.127, 0.268] | 95.00% | too wide to conclude (width 0.141 > 0.10) |

## Cost

Seconds and dollars count only what the verifier adds to the shared official test run.

| measure | value | interval | level |
|---|---|---|---|
| Dollars per verdict | 0.015 | [0.014, 0.017] | 95.00% |
| Seconds per verdict | 3185.225 | [2547.285, 3815.239] | 95.00% |

## Plots

![Precision-recall curve](pr_curve.svg)
![Reliability curve](reliability.svg)
