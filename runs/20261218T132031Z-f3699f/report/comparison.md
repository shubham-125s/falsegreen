# Comparison with stages12 on dev

Differences are system minus baseline, from the same bootstrap draws over instances.
Development figures: the hypotheses are decided only on the M7 test run.

| system | metric | difference | interval | level | undefined resamples |
|---|---|---|---|---|---|
| stages123 | PR-AUC | -0.058 | [-0.260, +0.049] | 98.33% | 9 |
| stages123 | ROC-AUC | -0.021 | [-0.062, +0.014] | 95.00% | 9 |
| stages123 | Recall at 10% false alarms | -0.222 | [-0.500, +0.000] | 95.00% | 9 |
| stages12_change | PR-AUC | -0.013 | [-0.143, +0.131] | 95.00% | 9 |
| stages12_change | ROC-AUC | -0.012 | [-0.046, +0.019] | 95.00% | 9 |
| stages12_change | Recall at 10% false alarms | -0.222 | [-0.500, +0.000] | 95.00% | 9 |
| stages12_consensus | PR-AUC | -0.016 | [-0.092, +0.050] | 95.00% | 9 |
| stages12_consensus | ROC-AUC | -0.006 | [-0.028, +0.009] | 95.00% | 9 |
| stages12_consensus | Recall at 10% false alarms | -0.111 | [-0.400, +0.000] | 95.00% | 9 |
| stages12_issue | PR-AUC | -0.046 | [-0.141, +0.022] | 95.00% | 9 |
| stages12_issue | ROC-AUC | -0.024 | [-0.058, +0.002] | 95.00% | 9 |
| stages12_issue | Recall at 10% false alarms | -0.222 | [-0.500, +0.000] | 95.00% | 9 |
| stage3 | PR-AUC | -0.408 | [-0.859, -0.103] | 95.00% | 9 |
| stage3 | ROC-AUC | -0.568 | [-0.764, -0.135] | 95.00% | 9 |
| stage3 | Recall at 10% false alarms | -0.778 | [-1.000, -0.397] | 95.00% | 9 |
| stages12_judge | PR-AUC | -0.002 | [-0.244, +0.132] | 95.00% | 9 |
| stages12_judge | ROC-AUC | -0.003 | [-0.097, +0.044] | 95.00% | 9 |
| stages12_judge | Recall at 10% false alarms | -0.111 | [-0.600, +0.250] | 95.00% | 9 |

| system | PR-AUC | interval | level |
|---|---|---|---|
| stages123 | 0.379 | [0.037, 1.000] | 98.33% |
| stages12_change | 0.424 | [0.123, 0.853] | 95.00% |
| stages12_consensus | 0.421 | [0.109, 0.875] | 95.00% |
| stages12_issue | 0.391 | [0.086, 0.838] | 95.00% |
| stage3 | 0.029 | [0.011, 0.063] | 95.00% |
| stages12_judge | 0.435 | [0.091, 0.779] | 95.00% |
