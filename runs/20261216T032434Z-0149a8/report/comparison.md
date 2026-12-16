# Comparison with b0 on dev

Differences are system minus baseline, from the same bootstrap draws over instances.
Development figures: H1 is decided only on the M7 test run.

| system | metric | difference | interval | level | undefined resamples |
|---|---|---|---|---|---|
| stages12 | PR-AUC | +0.039 | [-0.007, +0.192] | 98.33% | 13 |
| stages12 | ROC-AUC | -0.033 | [-0.362, +0.178] | 95.00% | 13 |
| stages12 | Recall at 10% false alarms | +0.125 | [+0.000, +0.400] | 95.00% | 13 |
| stage1 | PR-AUC | +0.121 | [-0.014, +0.399] | 95.00% | 13 |
| stage1 | ROC-AUC | -0.055 | [-0.355, +0.292] | 95.00% | 13 |
| stage1 | Recall at 10% false alarms | +0.125 | [+0.000, +0.400] | 95.00% | 13 |
| stage2 | PR-AUC | +0.184 | [+0.010, +0.606] | 95.00% | 13 |
| stage2 | ROC-AUC | +0.227 | [-0.098, +0.433] | 95.00% | 13 |
| stage2 | Recall at 10% false alarms | +0.250 | [+0.000, +0.667] | 95.00% | 13 |

| system | PR-AUC | interval | level |
|---|---|---|---|
| stages12 | 0.092 | [0.009, 0.241] | 98.33% |
| stage1 | 0.174 | [0.019, 0.443] | 95.00% |
| stage2 | 0.238 | [0.030, 0.655] | 95.00% |
