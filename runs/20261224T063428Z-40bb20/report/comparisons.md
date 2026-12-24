# Comparison with b0 on test

Differences are system minus baseline, from the same bootstrap draws over instances.
The single M7 run on the test split decides H1; H2 and H3 are not tested (D-060).

| system | metric | difference | interval | level | undefined resamples |
|---|---|---|---|---|---|
| stages12 | PR-AUC | +0.298 | [+0.025, +0.817] | 98.33% | 0 |
| stages12 | ROC-AUC | +0.331 | [+0.179, +0.487] | 95.00% | 0 |
| stages12 | Recall at 10% false alarms | +0.500 | [+0.125, +1.000] | 95.00% | 0 |
| stage1 | PR-AUC | +0.052 | [+0.002, +0.182] | 95.00% | 0 |
| stage1 | ROC-AUC | +0.195 | [-0.071, +0.378] | 95.00% | 0 |
| stage1 | Recall at 10% false alarms | +0.200 | [+0.000, +0.632] | 95.00% | 0 |
| stage2 | PR-AUC | +0.544 | [+0.232, +0.895] | 95.00% | 0 |
| stage2 | ROC-AUC | +0.456 | [+0.390, +0.498] | 95.00% | 0 |
| stage2 | Recall at 10% false alarms | +0.900 | [+0.455, +1.000] | 95.00% | 0 |

| system | PR-AUC | interval | level |
|---|---|---|---|
| stages12 | 0.333 | [0.045, 0.837] | 98.33% |
| stage1 | 0.086 | [0.020, 0.225] | 95.00% |
| stage2 | 0.578 | [0.255, 0.921] | 95.00% |
