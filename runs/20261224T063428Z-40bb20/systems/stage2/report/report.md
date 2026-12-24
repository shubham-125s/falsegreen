# Evaluation report: stage2 on test

The single M7 run on the test split; H1 is decided in its comparisons.

## Sample

| instances | pairs | wrong (label 1) | correct (label 0) |
|---|---|---|---|
| 104 | 293 | 10 | 283 |

| repo | instances | pairs | wrong |
|---|---|---|---|
| astropy/astropy | 7 | 20 | 0 |
| django/django | 21 | 63 | 0 |
| matplotlib/matplotlib | 7 | 18 | 0 |
| psf/requests | 2 | 5 | 0 |
| pydata/xarray | 7 | 21 | 1 |
| pylint-dev/pylint | 2 | 6 | 2 |
| pytest-dev/pytest | 9 | 26 | 0 |
| scikit-learn/scikit-learn | 7 | 21 | 0 |
| sphinx-doc/sphinx | 9 | 17 | 0 |
| sympy/sympy | 33 | 96 | 7 |

Only labelled pairs are scored; pairs without a label (`gold_broken`, `infra_error`, `timeout`, `apply_failed`) are counted in the label run, not here.

## Verdicts

| trust | review | reject |
|---|---|---|
| 0 | 293 | 0 |

No verdict thresholds yet: they are set in M6, so every patch is marked `review`.

## Metrics

Bootstrap over instances: 2000 resamples, seed 20261206. Intervals wider than 0.10 (the smallest pre-registered margin, H1) are flagged.

| metric | value | interval | level | flag |
|---|---|---|---|---|
| PR-AUC | 0.578 | [0.117, 1.000] | 98.33% | too wide to conclude (width 0.883 > 0.10) |
| ROC-AUC | 0.956 | [0.890, 0.998] | 95.00% | too wide to conclude (width 0.108 > 0.10) |
| Precision at 10% false alarms | 0.273 | [0.083, 0.480] | 95.00% | too wide to conclude (width 0.397 > 0.10) |
| Recall at 10% false alarms | 0.900 | [0.455, 1.000] | 95.00% | too wide to conclude (width 0.545 > 0.10) |
| ECE (10 equal-mass bins) | 0.027 | [0.014, 0.047] | 95.00% |  |

## Cost

Seconds and dollars count only what the verifier adds to the shared official test run.

| measure | value | interval | level |
|---|---|---|---|
| Dollars per verdict | 0.000 | [0.000, 0.000] | 95.00% |
| Seconds per verdict | 2198.572 | [1831.342, 2611.626] | 95.00% |

## Plots

![Precision-recall curve](pr_curve.svg)
![Reliability curve](reliability.svg)
