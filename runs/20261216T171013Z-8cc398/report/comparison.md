# Comparison with b1 on dev

Differences are system minus baseline, from the same bootstrap draws over instances.
Development figures: the hypotheses are decided only on the M7 test run.

| system | metric | difference | interval | level | undefined resamples |
|---|---|---|---|---|---|
| stage5 | PR-AUC | +0.212 | [-0.089, +0.478] | 95.00% | 13 |
| stage5 | ROC-AUC | +0.133 | [-0.099, +0.266] | 95.00% | 13 |
| stage5 | Recall at 10% false alarms | +0.625 | [+0.000, +1.000] | 95.00% | 13 |

| system | PR-AUC | interval | level |
|---|---|---|---|
| stage5 | 0.356 | [0.078, 0.687] | 95.00% |
