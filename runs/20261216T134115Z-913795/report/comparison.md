# Comparison with b0 on dev

Differences are system minus baseline, from the same bootstrap draws over instances.
Development figures: the hypotheses are decided only on the M7 test run.

| system | metric | difference | interval | level | undefined resamples |
|---|---|---|---|---|---|
| stages123 | PR-AUC | +0.079 | [+0.001, +0.468] | 95.00% | 13 |
| stages123 | ROC-AUC | +0.151 | [-0.149, +0.434] | 95.00% | 13 |
| stages123 | Recall at 10% false alarms | +0.250 | [+0.000, +0.714] | 95.00% | 13 |
| stages12_change | PR-AUC | +0.209 | [+0.005, +0.667] | 95.00% | 13 |
| stages12_change | ROC-AUC | +0.087 | [-0.115, +0.391] | 95.00% | 13 |
| stages12_change | Recall at 10% false alarms | +0.250 | [+0.000, +0.667] | 95.00% | 13 |
| stages12_consensus | PR-AUC | +0.045 | [-0.007, +0.331] | 95.00% | 13 |
| stages12_consensus | ROC-AUC | +0.038 | [-0.431, +0.381] | 95.00% | 13 |
| stages12_consensus | Recall at 10% false alarms | +0.250 | [+0.000, +0.667] | 95.00% | 13 |
| stages12_issue | PR-AUC | +0.134 | [-0.005, +0.441] | 95.00% | 13 |
| stages12_issue | ROC-AUC | +0.048 | [-0.426, +0.378] | 95.00% | 13 |
| stages12_issue | Recall at 10% false alarms | +0.125 | [+0.000, +0.410] | 95.00% | 13 |
| stage3 | PR-AUC | -0.010 | [-0.028, +0.046] | 95.00% | 13 |
| stage3 | ROC-AUC | -0.154 | [-0.354, +0.221] | 95.00% | 13 |
| stage3 | Recall at 10% false alarms | +0.000 | [+0.000, +0.000] | 95.00% | 13 |

| system | PR-AUC | interval | level |
|---|---|---|---|
| stages123 | 0.133 | [0.023, 0.512] | 95.00% |
| stages12_change | 0.263 | [0.029, 0.694] | 95.00% |
| stages12_consensus | 0.098 | [0.016, 0.392] | 95.00% |
| stages12_issue | 0.187 | [0.016, 0.482] | 95.00% |
| stage3 | 0.044 | [0.016, 0.101] | 95.00% |
