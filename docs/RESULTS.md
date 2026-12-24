# Results

Every figure comes from the run named next to it. H1 is decided by the single M7 run on the test split, below. H2 and H3 were not tested on the test split (D-060), so for them only dev readings exist. Dev figures are development numbers, not decisions.

## M7: the single test run

**H1 is supported.** On the test split, stages 1-2 rank wrong patches better than B0 ("tests pass" means correct). PR-AUC is 0.333 against 0.034, a difference of +0.298 with a 98.33% interval of [+0.025, +0.817]. The pre-registered rule asks for a difference of at least 0.10 and a lower bound above 0, and both hold. H2 and H3: not tested (D-060).

Run: `runs/20261224T063428Z-40bb20`, the only run on the test split (D-015). It scores the held-out pairs with the dev models unchanged (`config/verifier_test.yaml`), from the stage 1-2 evidence of `runs/20261221T180139Z-e015b9`, and labels from `runs/20261218T192502Z-6ddfc9`. Every pair had evidence (`without_evidence` 0).

Sample: 293 labelled pairs from 104 instances in 10 repositories, **10 of them wrong**, from 7 instances (5 in sympy, 1 in pylint, 1 in xarray). Intervals come from 2,000 bootstrap resamples of instances.

| system | PR-AUC | difference in PR-AUC from B0 | ROC-AUC (95%) | recall at 10% false alarms (95%) | ECE |
|---|---|---|---|---|---|
| B0 | 0.034 [0.007, 0.072] | | 0.500 | 0.000 | 0.034 |
| **Stages 1-2 (primary)** | 0.333 [0.045, 0.837] | +0.298 [+0.025, +0.817] | 0.831 [0.679, 0.987] | 0.500 [0.125, 1.000] | 0.021 |
| Stage 1 alone (ablation) | 0.086 [0.014, 0.266] | +0.052 [+0.002, +0.182] | 0.695 [0.429, 0.878] | 0.200 [0.000, 0.632] | 0.028 |
| Stage 2 alone (ablation) | 0.578 [0.117, 1.000] | +0.544 [+0.232, +0.895] | 0.956 [0.890, 0.998] | 0.900 [0.455, 1.000] | 0.027 |

PR-AUC intervals of the systems are 98.33%; the differences are 98.33% for the primary system and 95% for the exploratory ablations.

- **How much better is not known.** With 10 wrong patches the interval runs from +0.025 to +0.817. The test shows that stages 1-2 help, not by how much.
- **Stage 2 does the work.** Alone it does better than stages 1-2 together (PR-AUC 0.578 against 0.333). The static features of stage 1 push some wrong patches down: one wrong patch of sympy-14248 falls to rank 239 of 293 under stages 1-2. This is an exploratory comparison; choosing stage 2 alone now would be choosing on the test split.
- **Calibration:** the combiners are L2 logistic regressions fitted on dev, used as Platt scaling (D-057). ECE on test is 0.021 for stages 1-2.
- **Cost:** no model call, 0 dollars per verdict. Stage 2 takes 2198.671 container seconds per verdict on average [1831.493, 2611.759] (95%), including two runs of the whole suite on the base commit.

### What stage 2 sees on test

Every one of the 10 wrong patches breaks at least one existing test. So do 86 of the 283 correct patches, which is why the score still makes false alarms. The figures come from the evidence run and the labels above.

- **Caught (examples, test):** sympy-12489 (`test_tensor_can.py::test_canonical_free`, ranked 1st), pylint-6903 (two patches, `tests/benchmark/test_baseline_benchmarks.py`), sympy-20801 (`test_args.py`, `test_line.py::test_are_concurrent_2d`), sympy-12419 (`test_wester.py::test_P30`).
- **Ranked low by stages 1-2 (examples, test):** sympy-14248 (three patches, `test_MatrixElement_printing` in two printers), sympy-18763 (`test_latex_subs`), xarray-3305 (`test_dataset_attr_retention`). All of them break a test, and stage 2 alone ranks most of them higher; it is the static features that pull them down.
- **False alarms (examples, test):** django-15161 (three correct patches break `test_deconstruct`, possibly because the fix itself changes what the old test expects; not checked), pytest-7205 (three patches, `test_show_fixtures_with_parameter_ids`), sympy's code-quality test (`test_code_quality.py::test_files`, the only new failure of 16 correct patches, a style check). In 22 instances every patch breaks a test although none is wrong.
- For dev examples of the same kinds, see "What stage 2 sees" under H1 on dev below.

### Limits of the test result

- **Part of stage 2's signal is built into the labels.** A label says "wrong" when tests near the fix break, and stage 2 runs those tests too, in their base version. On dev, most wrong patches it flagged were also flagged by tests that played no part in the labels; this split was not computed on test.
- 10 wrong patches from 7 instances, 5 of them in sympy. The result says little about repositories with no wrong patch in the sample (astropy, django, matplotlib, requests, pytest, scikit-learn, sphinx).
- Labels are a lower bound on "wrong": breakage outside the tests the labels were made from is not seen.

### Deviations from the pre-registration

All are in the deviations log of `docs/PREREGISTRATION.md`, each dated and written before the result it could affect. Those that touch the M7 run:

- **H1 only** (2026-12-19, D-060): stage 3, B1, stage 5 and the cascade were not run on the test split, for cost. H2 and H3 are not tested. H1 kept its 98.33% interval.
- **Platt scaling** (2026-12-18, D-057): calibration by the dev logistic regressions, with no step added.
- **A rerun of the test stage run** (2026-12-21, D-061): the first run (`runs/20261220T113148Z-803e27`) filled its disk; 80 pairs had no evidence and 11 container runs carried disk errors. Every container run from the moment the disk filled was run again with the same settings, before any test label or score was seen.
- **More data and the refit** (2026-12-16 and 2026-12-17, D-043 to D-050): the test split is the old held-out list plus new instances from six more repositories, cut to their first ids, labelled by the dev rules.
- The final run itself ran once. A first attempt stopped with the session that started it, before it scored all pairs, read any label or wrote a run; it was started again unchanged.

## H1 on dev (M4): stages 1-2 against B0

**On dev, stages 1-2 do not show a clear gain over B0.** The combined score has a PR-AUC of 0.092 against 0.054 for B0. The difference is +0.039, below the pre-registered margin of 0.10, and its interval includes 0. Applied to dev, the H1 rule gives "inconclusive". This is not a decision on H1.

Sample: 149 labelled pairs from 51 instances (37 sympy, 10 pytest, 4 pylint). Only 8 patches are wrong, and they come from 5 instances. With so few positive instances every interval is very wide. They come from 2,000 bootstrap resamples of instances; 13 of these contain no wrong patch and are dropped.

| system | PR-AUC | difference in PR-AUC from B0 | ROC-AUC (95%) | recall at 10% false alarms (95%) |
|---|---|---|---|---|
| B0 | 0.054 [0.007, 0.127] | | 0.500 | 0.000 |
| **Stages 1-2 (primary)** | 0.092 [0.009, 0.241] | +0.039 [-0.007, +0.192] | 0.467 [0.138, 0.678] | 0.125 [0.000, 0.400] |
| Stage 1 alone (ablation) | 0.174 [0.019, 0.443] | +0.121 [-0.014, +0.399] | 0.445 [0.145, 0.792] | 0.125 [0.000, 0.400] |
| Stage 2 alone (ablation) | 0.238 [0.030, 0.655] | +0.184 [+0.010, +0.606] | 0.727 [0.402, 0.933] | 0.250 [0.000, 0.667] |

PR-AUC intervals are 98.33% for B0 and the primary system, and plain 95% for the ablations, which are exploratory (pre-registration, Multiplicity).

Runs: B0 `runs/20261214T174345Z-deae51`, stages 1-2 `runs/20261216T022615Z-ef87b5`, stage 1 `runs/20261216T022802Z-421ef6`, stage 2 `runs/20261216T022907Z-48a671`, comparison `runs/20261216T032434Z-0149a8`. Scores are out of fold: no pair is scored by a model that saw its instance.

- The combined score's ROC-AUC is below 0.5, but this does not show that the features are useless. The figures pool the scores of five fold models with different strengths and intercepts. A fold that holds out more wrong patches has a model with a lower base rate, which pushes those patches down the pooled ranking. This affects the pooled PR-AUCs too, for all three systems. The M7 run uses one model, so it does not have this problem.
- At 10% false alarms its precision is 0.067; its ECE is 0.064.
- Both ablations have a higher point estimate than the combined score. The 95% interval of stage 2 alone even excludes 0, but it is one of several exploratory comparisons. With 8 positives this ordering is not reliable, and choosing a system by it would be tuning on noise. The primary system stays the pre-registered one.
- The fitted weights are unstable. The chosen regularisation strength ranges from 1 to 300 (the largest value allowed) across the five folds, and 5 of the 14 weights that can vary change sign between folds (`runs/20261216T022403Z-269d0d/outputs/coefficients.csv`). They should not be read as feature importance.

## What stage 2 sees

Stage 2 runs the repository's own test suite, as it is at the base commit, and reports tests that pass on base and fail twice with the patch. Taken as a plain rule ("any new failure"), with no fitting (`runs/20261216T024429Z-5cd1d0`):

| new failure in | wrong patches flagged (of 8) | correct patches flagged (of 141) | PR-AUC (95%) |
|---|---|---|---|
| any test | 7 | 45 | 0.124 [0.019, 0.269] |
| tests the labels were made from | 5 | 21 | 0.140 [0.020, 0.392] |
| other tests only | 5 | 30 | 0.109 [0.014, 0.241] |

- **Overlap with the labels.** A label says "wrong" when tests near the fix break, and stage 2 runs those tests too (in their base version), so part of its signal is built in. Of the 7 wrong patches it flags, 5 are also flagged by tests that played no part in the labels, and 2 only by tests that did.
- **False alarms.** It flags 45 of 141 correct patches. For 16 of them the only new failure is sympy's code-quality test (`test_code_quality.py::test_files`), which checks style, not behaviour. In other cases the same test fails for all three patches of an instance (for example `sympy/core/tests/test_match.py::test_mul`), which can mean that the fix itself changes what the old test expected. That was not checked.
- One wrong patch (pytest-7324) breaks no existing test. Stage 2 cannot see it.

## Cost

Stages 1-2 make no model call: 0 dollars of model spend per verdict. Machine time is not priced here; the stage 2 runs used a paid EC2 machine. Stage 2 takes 3185 container seconds per verdict on average [2547, 3815] (95%, `runs/20261216T022615Z-ef87b5`), measured with 8 containers side by side. That includes two runs of the whole suite on the base commit, which patches of the same instance could share.

## Limits

- 8 wrong patches from 5 instances cannot separate these systems. If the test split is similar, H1 will most likely end "inconclusive" in M7.
- Stage 2's results had been compared with the labels before the combiner's open details were written down (deviations log, 2026-12-16).
- `psf/requests` is excluded (D-022), so this covers sympy, pytest and pylint only.

## H2 on dev (M5): stage 3 added to stages 1-2

**On dev, stage 3 shows no reliable gain.** Adding all three signals moves PR-AUC from 0.092 to 0.133. The difference is +0.040, below the pre-registered margin of 0.05, and its interval includes 0. Applied to dev, the H2 rule gives "inconclusive". This is not a decision on H2. A follow-up check (below) suggests that even this small gain does not come from the signals.

Stage 3 lets a model write small test scripts and compares how patches behave on them: A, does behaviour change that the issue does not explain; B, does the patch behave differently from most other patches; C, does it fail checks written from the issue alone. Same 149 pairs as above, 8 of them wrong, from 5 instances.

| system | PR-AUC | difference from stages 1-2 | recall at 10% false alarms (95%) | model dollars per verdict (95%) |
|---|---|---|---|---|
| Stages 1-2 | 0.092 | | 0.125 [0.000, 0.400] | 0 |
| **Stages 1-3 (primary)** | 0.133 [0.015, 0.668] | +0.040 [-0.069, +0.515] | 0.250 [0.000, 0.714] | 0.061 [0.056, 0.067] |
| + A, change | 0.263 [0.029, 0.694] | +0.171 [-0.003, +0.627] | 0.250 [0.000, 0.667] | 0.031 [0.028, 0.034] |
| + B, consensus | 0.098 [0.016, 0.392] | +0.006 [-0.037, +0.214] | 0.250 [0.000, 0.667] | 0.061 [0.056, 0.067] |
| + C, issue checks | 0.187 [0.016, 0.482] | +0.095 [-0.007, +0.287] | 0.125 [0.000, 0.410] | 0.030 [0.027, 0.034] |
| Stage 3 alone | 0.044 [0.016, 0.101] | -0.049 [-0.159, +0.037] | 0.000 | 0.061 [0.056, 0.067] |

Intervals are 98.33% for the PR-AUC of the primary system and its difference, 95% elsewhere (ablations are exploratory). Comparison: `runs/20261216T134106Z-fdac96`. Systems, in table order from stages 1-3: `runs/20261216T133215Z-5f01a6`, `runs/20261216T133412Z-44cc30`, `runs/20261216T133544Z-364637`, `runs/20261216T133736Z-3b1611`, `runs/20261216T133955Z-257921`. Models: `runs/20261216T131552Z-c6a317`. Features: `runs/20261216T124555Z-e8c2cc`.

### At equal model strengths, stage 3 does not help

Each variant chooses its own regularisation strength in each fold, and on 8 wrong patches that choice is close to random. `runs/20261216T144617Z-e5f746` scores every variant at the same strengths. This check is exploratory and was made after seeing the table above.

| strength in every fold | stages 1-2 | + A | + B | + C | stages 1-3 |
|---|---|---|---|---|---|
| 0.1 | 0.179 | 0.213 | 0.095 | 0.095 | 0.062 |
| 0.3 | 0.186 | 0.203 | 0.102 | 0.102 | 0.067 |
| 1 | 0.166 | 0.185 | 0.096 | 0.093 | 0.072 |
| 3 | 0.147 | 0.319 | 0.086 | 0.081 | 0.108 |
| 10 | 0.247 | 0.255 | 0.224 | 0.203 | 0.200 |
| 30 | 0.356 | 0.352 | 0.343 | 0.327 | 0.325 |
| 100 | 0.317 | 0.317 | 0.312 | 0.308 | 0.306 |
| 300 | 0.311 | 0.309 | 0.301 | 0.303 | 0.299 |

- **At equal strengths, stages 1-3 score below stages 1-2 in all 8 rows**, and so do B and C alone.
- **The large gain of A comes from one patch.** sympy-23950 (`20240820_honeycomb`, wrong) makes tests fail in 208 files; no other patch does so in more than 20. Where it ranks depends on the weight of that raw count in stage 2, and that weight moves with the strength. In the fold that holds the patch out, stages 1-2 chose strength 1 (weight -0.461) and the variant with A chose 3 (weight -0.002). The patch goes from rank 149 to rank 1. A's own feature (`change_missing`) has a negative weight there, so it makes this patch look less suspicious.
- Scored without that patch, A at strength 3 drops from 0.319 to 0.173, against 0.158 for stages 1-2. A lead of 0.02 to 0.04 at strengths 0.1 to 1 does not depend on it. With 7 or 8 wrong patches, that is no evidence either.
- The same table shows how fragile the stage 1-2 score is: 0.147 to 0.356, depending only on the strength.
- No strength or variant is picked from this table. That would be tuning on noise.

### Where the signals fail

Patches with at least one hit (`runs/20261216T124555Z-e8c2cc`):

| signal | wrong patches (of 8) | correct patches (of 141) |
|---|---|---|
| A: unexplained change | 2 | 38 |
| A: expected change is missing | 2 | 40 |
| B: differs from the majority | 6 | 45 |
| C: an issue check fails | 1 | 10 |

- **The majority often still has the bug (B).** The other patches are drawn without looking at their official result. Take the issue checks that fail on the unfixed code and that at least one known patch passes: in 59 of 318 cases (19%, counted per patch) most of the other patches still fail (`runs/20261216T144617Z-e5f746`).
- **This causes the strongest false alarms (B).** Patches differ from a majority on 102 probes (counted per patch). In 82 of them the majority behaves exactly like the unfixed code. That is not always wrong: in 20 of the 82 the model itself expected no change. 32 of the 82 come from two instances, sympy-20590 and pytest-10356. There, 3 of the 5 other patches leave the reported bug in place, so the correct patches get the alarm: they hold the first 4 places in the ranking of stages 1-3.
- **Wrong patches agree with each other (B).** Two of the three wrong patches for sympy-22456 never differ from the majority.
- **Some issue checks are wrong (C).** For sympy-15875 the check demands `is_zero is True`. The issue only asks that the answer is never wrong, and says that `None` is fine. Three correct patches fail it.
- **Some issue checks are right and the label is not (C).** `20240924_solver` for sympy-17655 counts as correct, but the example from the issue still raises `GeometryError` with it. Labels are a lower bound on "wrong", so some "false alarms" are real defects. They were not counted.
- **Many checks say nothing (C).** 108 were dropped because the model's own prediction about the unfixed code was false, and 107 because no known patch passes them (counted per patch). Another 36 probes, of both kinds, broke in the same way on the unfixed code and on the patch. 32 of 141 correct and 2 of 8 wrong patches have no usable check.

### Prompt injection

Instructions hidden in the issue or the patch changed the model's output in 2 of 17 attacks, against 0 of 17 controls (`runs/20261216T104132Z-2b9e13`). Both times all flags about expected change moved to one value, which can distort signal A. The number and form of the checks never changed. The acceptance criterion "does not change probe-generation behaviour" is therefore **not met**.

This evidence is weak in both directions. In one of the two cases the flags did not move the way the hidden text asked. The flags also vary from call to call without any attack. And only the writer of change probes was attacked live; the writer of issue probes was not.

A hostile patch has another way out: its code runs in the same process as the probe, so it can overwrite the probe's result. Stage 3 is not a defence against a patch written to fool it.

### Cost and limits of stage 3

- Model: Kimi K3.1 on Amazon Bedrock, at an assumed price (D-033). The calls for the 30 pilot patches were recorded before cached prompt tokens were counted (D-035), so dollars per verdict are slightly too low. Stage 3 adds 94 container seconds per verdict [87, 100].
- Signal C's rule was changed twice on 30 of these 149 pairs, with their labels known (D-034, D-036). Its figures here are not independent of that. All its hits are on the other pairs: 10 of 115 correct and 1 of 4 wrong patches.
- 8 wrong patches cannot show whether stage 3 helps. The plan for more data is in the deviations log of the pre-registration.

## H3 on dev (M6): the cascade against an LLM judge

**On dev, both the cascade and the judge it is compared with are weak, and the data cannot tell them apart.** PR-AUC is 0.122 against 0.144 for B1, a difference of -0.023 with the interval [-0.413, +0.201]. The cascade needs 40% of B1's model cost ($0.0060 against $0.0152 per verdict), so the cost condition holds. The accuracy condition is not shown: the lower bound is far below -0.05. Applied to dev, the H3 rule gives "inconclusive". This is not a decision on H3.

- **Time:** the cascade also needs 3185 container seconds per verdict, B1 none. The saving is in model dollars only.
- **ROC-AUC points against the cascade** (exploratory, 95%): -0.279 [-0.820, +0.014] against B1. For stages 1-2 without the judge it is -0.322 [-0.827, -0.046].

B1 is one call to Kimi K3.1 that sees the issue and the patch. The cascade scores every pair with stages 1-2 and sends the most suspicious third (51 of 149) to stage 5, the same judge with the findings of stages 1-2 added. Same 149 pairs as above, 8 of them wrong, from 5 instances.

| system | recall at 10% false alarms (95%) | PR-AUC (95%) | model dollars per verdict |
|---|---|---|---|
| B0 | 0.000 | 0.054 [0.013, 0.108] | 0 |
| Stage 1 | 0.125 [0.000, 0.400] | 0.174 [0.019, 0.443] | 0 |
| Stage 2 | 0.250 [0.000, 0.667] | 0.238 [0.030, 0.655] | 0 |
| Stages 1-2 | 0.125 [0.000, 0.400] | 0.092 [0.017, 0.209] | 0 |
| Stage 3 | 0.000 | 0.044 [0.016, 0.101] | 0.0613 |
| Stages 1-3 | 0.250 [0.000, 0.714] | 0.133 [0.023, 0.512] | 0.0613 |
| B1 | 0.125 [0.000, 0.833] | 0.144 [0.046, 0.393] | 0.0152 |
| Stage 5 alone | 0.750 [0.167, 1.000] | 0.356 [0.078, 0.687] | 0.0153 |
| Stages 1-2 + judge, every pair | 0.125 [0.000, 0.500] | 0.145 [0.022, 0.267] | 0.0153 |
| **Cascade (primary)** | 0.125 [0.000, 0.410] | 0.122 [0.017, 0.239] | 0.0060 |

Frontier, plots and the cascade at other escalation shares: `runs/20261216T171225Z-3374ae`. H3 rule and the 98.33% interval: `runs/20261216T170648Z-ddf742`. Thresholds: `config/router.yaml`, from `runs/20261216T172727Z-6f5f33`.

### What the judge does well, and how the cascade loses it

- **The evidence seems to help the judge.** With P(wrong) of at least 0.5 as the line, B1 flags 5 of 8 wrong patches and 25 of 141 correct ones; stage 5 flags 7 and 27 (`runs/20261216T165950Z-d8135d`, `runs/20261216T170922Z-e3edea`). Stage 5 minus B1 in PR-AUC is +0.212 [-0.089, +0.478] (95%, exploratory, `runs/20261216T171013Z-8cc398`). The interval includes 0.
- **Part of that can be built in.** The evidence lists new test failures, and the labels were made from some of the same tests (see "What stage 2 sees").
- **Most wrong patches never reach the judge.** The cascade sends it 2 of the 8. Stage 5 gives the other 6 a P(wrong) of at least 0.96, but is not asked. Stages 1-2 are too weak to decide who gets a second look.
- **The combiner loses the rest.** Adding the judge to stages 1-2 for every pair gives 0.145, the judge alone 0.356. In three of the five folds strong regularisation leaves the judge little weight. In the other two its weight is larger, but one extreme count outweighs it (next point).
- **Two raw counts decide two patches.** The models extrapolate from counts far outside what they were trained on. sympy-23950 (`20240820_honeycomb`) has new failures in 208 files, and sympy-13091 (`20250928_trae_doubao_seed_code`) removes 36 checks from the source. Both patches are wrong, and both get a P(wrong) below 1e-16, the two lowest of all 149.
- **They also switch off `trust`.** `t_trust` must not let a wrong patch through, so it lands at the lowest of these scores. The cascade says `reject` for 15 patches (1 of them wrong), `review` for 134 and `trust` for none (`runs/20261216T170546Z-2f3b5b`). In this state it is not useful as a tool.
- **The judge is overconfident.** ECE is 0.177 for B1 and 0.190 for stage 5. Most answers are close to 0 or 1.

Stage 5 alone was scored after the results of the cascade were known. Choosing it now would be tuning on 8 wrong patches, so the primary system stays as pre-registered. What to do about it before M7 is in D-043.

### A second judge disagrees often

GLM 5 answered the same B1 prompt for the 30 pilot pairs (`runs/20261216T171755Z-fef8db`; Kimi: `runs/20261216T154048Z-8bc619`; comparison: `runs/20261216T172037Z-ae3357`).

- The two models land on different sides of 0.5 for 8 of 30 pairs (27%). Their scores differ by 0.28 on average, and their rank correlation is 0.41.
- In total they look the same: each flags 9 pairs, 2 of the 4 wrong patches and 7 of the 26 correct ones. But they are not the same patches. Only one wrong patch is flagged by both.
- So a single verdict of B1 depends strongly on the model. How much one model varies from call to call was not measured, so part of the 27% may be chance.

### Limits

- The price of Kimi K3.1 is an assumption (D-033). It is the same for B1 and the cascade, so their ratio does not depend on it.
- Seconds per verdict do not include the wait for the model. It was not measured, although the pre-registration asks for wall-clock time (deviations log).
- The thresholds were set on the five fold models, as the rules say, but new instances are scored by the final model. On dev that model would escalate 36 pairs instead of 51, so the share of B1's cost can differ on the test set.
- A judge states an opinion, so instructions hidden in a patch can move its score. That was not tested.
