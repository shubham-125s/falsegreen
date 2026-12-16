# Comparison with b1 on dev

Differences are system minus baseline, from the same bootstrap draws over instances.
Development figures: the hypotheses are decided only on the M7 test run.

| system | metric | difference | interval | level | undefined resamples |
|---|---|---|---|---|---|
| cascade | PR-AUC | -0.023 | [-0.413, +0.201] | 98.33% | 13 |
| cascade | ROC-AUC | -0.279 | [-0.820, +0.014] | 95.00% | 13 |
| cascade | Recall at 10% false alarms | +0.000 | [-0.778, +0.333] | 95.00% | 13 |
| stages12_judge | PR-AUC | +0.001 | [-0.272, +0.127] | 95.00% | 13 |
| stages12_judge | ROC-AUC | -0.180 | [-0.643, +0.110] | 95.00% | 13 |
| stages12_judge | Recall at 10% false alarms | +0.000 | [-0.778, +0.333] | 95.00% | 13 |
| stages12 | PR-AUC | -0.052 | [-0.313, +0.083] | 95.00% | 13 |
| stages12 | ROC-AUC | -0.322 | [-0.827, -0.046] | 95.00% | 13 |
| stages12 | Recall at 10% false alarms | +0.000 | [-0.778, +0.333] | 95.00% | 13 |

| system | PR-AUC | interval | level |
|---|---|---|---|
| cascade | 0.122 | [0.009, 0.257] | 98.33% |
| stages12_judge | 0.145 | [0.022, 0.267] | 95.00% |
| stages12 | 0.092 | [0.017, 0.209] | 95.00% |
