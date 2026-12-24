# Model and method card: falsegreen stages 1-2

**What it is:** a verifier that estimates P(wrong) for an AI-written patch that passes its tests. The pre-registered primary system (stages 1-2) combines static features of the diff (stage 1) with new failures of the repository's existing test suite (stage 2) in an L2-regularised logistic regression.

**Intended use:** ranking test-passing patches for human review, in research on patch correctness. Not intended as a gate that rejects patches on its own, and not a security control against adversarial patches.

**Training data:** dev split of SWE-bench Verified with leaderboard patches: 223 labelled pairs, 9 wrong (`data/labels/dev_all.csv`), from 7 Python repositories. Model: `runs/20261218T123304Z-4e48eb` (five-fold cross-fitted, regularisation chosen in nested folds; Platt scaling by the logistic link, D-057).

**Evaluation:** the held-out test split, used once: 293 pairs, 104 instances, 10 repositories, 10 wrong (`runs/20261224T063428Z-40bb20`). PR-AUC 0.333 [0.045, 0.837] (98.33%) against 0.034 for "tests pass"; ROC-AUC 0.831; ECE 0.021; recall 0.500 at 10% false alarms. See `docs/RESULTS.md`.

**Ground truth:** labels from the official fix's tests extended with tests near the fix, each run twice. They are a lower bound on "wrong", and they overlap with what stage 2 runs.

**Limits:** Python only; one benchmark; 10 wrong patches, 7 from sympy; wide intervals; false alarms when a correct fix changes what an old test expects; about 2,200 container seconds per verdict on test. Fitted weights are unstable across folds and should not be read as feature importance (RESULTS, H1 on dev).

**Cost:** no model call; container time only.

**Not covered:** stages 3 and 5, B1 and the cascade, which were evaluated on dev only (H2, H3 not tested).
