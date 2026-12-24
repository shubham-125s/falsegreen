# Evaluation report: stages12 on test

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
| PR-AUC | 0.333 | [0.045, 0.837] | 98.33% | too wide to conclude (width 0.791 > 0.10) |
| ROC-AUC | 0.831 | [0.679, 0.987] | 95.00% | too wide to conclude (width 0.308 > 0.10) |
| Precision at 10% false alarms | 0.152 | [0.034, 0.282] | 95.00% | too wide to conclude (width 0.248 > 0.10) |
| Recall at 10% false alarms | 0.500 | [0.125, 1.000] | 95.00% | too wide to conclude (width 0.875 > 0.10) |
| ECE (10 equal-mass bins) | 0.021 | [0.013, 0.052] | 95.00% |  |

## Cost

Seconds and dollars count only what the verifier adds to the shared official test run.

| measure | value | interval | level |
|---|---|---|---|
| Dollars per verdict | 0.000 | [0.000, 0.000] | 95.00% |
| Seconds per verdict | 2198.671 | [1831.493, 2611.759] | 95.00% |

## Plots

![Precision-recall curve](pr_curve.svg)
![Reliability curve](reliability.svg)
