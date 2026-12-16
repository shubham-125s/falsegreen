# Comparison with stages12 on dev

Differences are system minus baseline, from the same bootstrap draws over instances.
Development figures: the hypotheses are decided only on the M7 test run.

| system | metric | difference | interval | level | undefined resamples |
|---|---|---|---|---|---|
| stages123 | PR-AUC | +0.040 | [-0.069, +0.515] | 98.33% | 13 |
| stages123 | ROC-AUC | +0.184 | [-0.114, +0.647] | 95.00% | 13 |
| stages123 | Recall at 10% false alarms | +0.125 | [+0.000, +0.609] | 95.00% | 13 |
| stages12_change | PR-AUC | +0.171 | [-0.003, +0.627] | 95.00% | 13 |
| stages12_change | ROC-AUC | +0.121 | [-0.027, +0.600] | 95.00% | 13 |
| stages12_change | Recall at 10% false alarms | +0.125 | [+0.000, +0.600] | 95.00% | 13 |
| stages12_consensus | PR-AUC | +0.006 | [-0.037, +0.214] | 95.00% | 13 |
| stages12_consensus | ROC-AUC | +0.071 | [-0.103, +0.352] | 95.00% | 13 |
| stages12_consensus | Recall at 10% false alarms | +0.125 | [+0.000, +0.333] | 95.00% | 13 |
| stages12_issue | PR-AUC | +0.095 | [-0.007, +0.287] | 95.00% | 13 |
| stages12_issue | ROC-AUC | +0.081 | [-0.078, +0.329] | 95.00% | 13 |
| stages12_issue | Recall at 10% false alarms | +0.000 | [+0.000, +0.000] | 95.00% | 13 |
| stage3 | PR-AUC | -0.049 | [-0.159, +0.037] | 95.00% | 13 |
| stage3 | ROC-AUC | -0.121 | [-0.438, +0.545] | 95.00% | 13 |
| stage3 | Recall at 10% false alarms | -0.125 | [-0.400, +0.000] | 95.00% | 13 |

| system | PR-AUC | interval | level |
|---|---|---|---|
| stages123 | 0.133 | [0.015, 0.668] | 98.33% |
| stages12_change | 0.263 | [0.029, 0.694] | 95.00% |
| stages12_consensus | 0.098 | [0.016, 0.392] | 95.00% |
| stages12_issue | 0.187 | [0.016, 0.482] | 95.00% |
| stage3 | 0.044 | [0.016, 0.101] | 95.00% |
