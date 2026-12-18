# Evaluation report: stages12_consensus on dev

Dev figures are development numbers. H1 to H3 are decided only on the single M7 run on the test split (docs/PREREGISTRATION.md).

## Sample

| instances | pairs | wrong (label 1) | correct (label 0) |
|---|---|---|---|
| 78 | 223 | 9 | 214 |

| repo | instances | pairs | wrong |
|---|---|---|---|
| django/django | 14 | 42 | 1 |
| matplotlib/matplotlib | 4 | 9 | 0 |
| pylint-dev/pylint | 4 | 12 | 0 |
| pytest-dev/pytest | 10 | 29 | 1 |
| scikit-learn/scikit-learn | 4 | 12 | 0 |
| sphinx-doc/sphinx | 5 | 11 | 0 |
| sympy/sympy | 37 | 108 | 7 |

Only labelled pairs are scored; pairs without a label (`gold_broken`, `infra_error`, `timeout`, `apply_failed`) are counted in the label run, not here.

## Verdicts

| trust | review | reject |
|---|---|---|
| 0 | 223 | 0 |

No verdict thresholds yet: they are set in M6, so every patch is marked `review`.

## Metrics

Bootstrap over instances: 2000 resamples, seed 20261206. Intervals wider than 0.10 (the smallest pre-registered margin, H1) are flagged.

| metric | value | interval | level | flag |
|---|---|---|---|---|
| PR-AUC | 0.421 | [0.066, 1.000] | 98.33% | too wide to conclude (width 0.934 > 0.10); undefined in 9 resamples |
| ROC-AUC | 0.837 | [0.500, 0.995] | 95.00% | too wide to conclude (width 0.495 > 0.10); undefined in 9 resamples |
| Precision at 10% false alarms | 0.222 | [0.045, 0.387] | 95.00% | too wide to conclude (width 0.342 > 0.10) |
| Recall at 10% false alarms | 0.667 | [0.267, 1.000] | 95.00% | too wide to conclude (width 0.733 > 0.10); undefined in 9 resamples |
| ECE (10 equal-mass bins) | 0.024 | [0.018, 0.063] | 95.00% |  |

## Cost

Seconds and dollars count only what the verifier adds to the shared official test run.

| measure | value | interval | level |
|---|---|---|---|
| Dollars per verdict | 0.068 | [0.062, 0.073] | 95.00% |
| Seconds per verdict | 2628.271 | [2145.560, 3109.111] | 95.00% |

## Plots

![Precision-recall curve](pr_curve.svg)
![Reliability curve](reliability.svg)
