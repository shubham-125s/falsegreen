# Pre-registration (fill in during M1, before any verifier result is seen; then only append)

Status: FINAL as of 2026-12-07, written before any verifier output existed. From here on this file is append-only; changes go in the deviations log. Review: the human delegated it on 2026-12-06 ("full control ... dont wait for my approval"), and an independent `reviewer` subagent checked it; its blocking points were fixed before this status was set (D-019). The human may still review it; any change after this point goes in the deviations log.

## Research question
Can a cost-aware cascade verifier detect plausible-but-incorrect AI patches better than (B0) "tests pass" and (B1) a single LLM judge, at lower or equal cost per verdict?

## Definitions
How the official harness behaves (SWE-bench `swebench/harness/grading.py`, eval scripts in the dataset, read 2026-12-06):
- The eval script applies the candidate patch, checks the test files touched by the gold `test_patch` out at the base commit, applies `test_patch`, and runs **only those test files** (e.g. `pytest -rA testing/test_capture.py`, `bin/test -C --verbose <file>` for sympy).
- `resolved` is true only if every FAIL_TO_PASS test passes and every PASS_TO_PASS test passes or is skipped. Other tests in the log are ignored. A missing F2P test counts as failed.
- PASS_TO_PASS already lists most tests in those files that pass before and after the gold patch. So re-running the same files adds almost nothing; the extended set must reach further.

Terms:
- **Unit of labelling:** one (instance, candidate) pair. Candidates whose normalised patch text is identical are merged.
- **Plausible patch:** `resolved` is true in the leaderboard entry's `results/results.json` (D-007).
- **Extended test set E(instance):** the official test files, plus every other test file in the same directories (non-recursive, using the repo's own test-file pattern). E is the same for every candidate of an instance, so one gold run serves all of them.
  - Reasoning: the neighbouring test files exercise the same modules the fix touches, and their runtime stays bounded.
  - Fallback: if one gold run of E takes longer than 15 minutes, E falls back to the official files only for that instance, and this is logged.
- **Gold run:** base commit + gold patch + `test_patch`, run on E twice in the instance's official image.
  - G_pass is the set of tests that pass in both runs. A test that passes in only one run is treated as flaky and excluded.
- **Candidate run:** base commit + candidate patch.
  - Then every file in E is reset to the base commit and `test_patch` is applied. Candidate edits to test files in E are therefore discarded.
  - E is run twice.
- **Wrong (label = 1):** plausible, and at least one test in G_pass fails or errors in both candidate runs. A test missing because its file failed to import counts as failed.
- **Correct (label = 0):** plausible, and no test in G_pass fails in both candidate runs.
- **Soft label (secondary):** plausible, and its behaviour differs from the gold patch on differential tests. The exact definition is due before M3.
- **Not labelled** (each counted and reported, never silently dropped):
  - candidates that are not plausible (B0 already rejects them);
  - `gold_broken`: instances where a gold run is not `resolved` under the harness rule (every F2P passes; every P2P passes or is skipped), or where gold times out even on the official files;
  - `infra_error`: a run that is no evidence: it never reached the test-output start marker, or it stopped before the end marker without timing out, or a test process was killed by SIGKILL (OOM). Never a label: missing tests would read as "wrong";
  - `apply_failed`: the candidate patch does not apply in our container (it applied for the official harness, so this is an environment difference);
  - `timeout`: a candidate run exceeds 15 minutes. Excluded from the primary analysis. Sensitivity analysis: every primary metric is also reported with `timeout` pairs counted as label 1.
- A run counts as evidence only if it reported a failed patch apply, timed out inside the tests, or reached the end marker with no process killed.
- Known limit: the label misses breakage in modules whose tests are outside E. It is a lower bound on "wrong".

## Data
- **Source:** see D-007. Instances come from HF `SWE-bench/SWE-bench_Verified` at revision `78f471bf…`; candidates and outcomes come from `SWE-bench/experiments` at `40f164d5…`, with patches from `s3://swe-bench-submissions`.
- **Instance selection rule:** every Verified instance from `sympy/sympy`, `pytest-dev/pytest`, `pylint-dev/pylint` and `psf/requests` (112 instances; reasons in D-008). Config: `config/split.yaml`.
- **Split:** unit = instance, so all candidates of an instance fall in the same split. Stratified by repository: per repo, a seeded shuffle, then floor(n x 0.5) to test, so odd counts give the extra instance to dev. `test_frac = 0.5`, seed `20261206`. Dry run: dev 57, test 55, produced by `assay/data/split.py`. The run is recorded in `runs/`. Ids are in `data/splits/dev_ids.txt` and `test_ids.txt`.
- **Candidate selection:** plausible candidates come from entries whose logs are in S3 (D-012). Identical patches are merged (D-012). Per instance, at most K distinct candidates are sampled, seeded by `"{seed}:{instance_id}"`.
  - K = 3 in the pilot (`config/pilot.yaml`).
  - The K for the full labelling run is set from the pilot's measured runtime and recorded here before that run.
- **Pilot:** 10 dev instances with at least one plausible candidate, allocated to repositories by largest remainder and sampled with the seed (`assay/data/pilot.py`). Pilot instances stay in dev.
- **Exclusions:** see "Not labelled" above.

## Hypotheses
Unit of analysis: one labelled (instance, candidate) pair, with every pair weighted equally (duplicate group sizes are reported, not used as weights). Positive class: label 1 (wrong). All comparisons are made on the same pairs.

- **H1: Stage 1-2 features beat B0.**
  - B0 says "trust" for every plausible patch. Its recall is 0, and its PR-AUC equals the share of wrong patches.
  - Supported if the PR-AUC of stages 1-2 exceeds B0's by at least **0.10** absolute (point estimate), and the lower CI bound of the paired difference is above 0.
- **H2: Differential signals add value over H1.**
  - Supported if adding stage 3 raises PR-AUC by at least **0.05** over stages 1-2 (point estimate), and the lower CI bound of the paired difference is above 0.
  - Each stage-3 signal is also reported as a one-at-a-time ablation.
- **H3: The cascade matches B1 at lower cost.**
  - Supported if both of these hold:
    - the lower CI bound of (cascade PR-AUC minus B1 PR-AUC) is above **-0.05** (non-inferiority);
    - the cascade's mean dollars per verdict is at most **50%** of B1's.
  - Seconds per verdict are reported alongside but do not count toward support.
- **Where each hypothesis is decided:** H1, H2 and H3 are all decided only on the single M7 run on the test split. Dev results are development figures, reported as such, never as support.
- **Decision rule** (d = point estimate of the paired difference, [lo, hi] = its CI, m = the margin):
  - H1, H2: **supported** if d >= m and lo > 0; **refuted** if hi < m; otherwise **inconclusive**.
  - H3: **supported** if lo > -0.05 and cost <= 50% of B1's; **refuted** if hi < -0.05 (clearly worse than the margin), or cost > 50% of B1's; otherwise **inconclusive**.
  - Inconclusive is reported with the sample size and is never reported as support.
- **Multiplicity:** three primary hypotheses, so each CI is a Bonferroni-adjusted two-sided 98.33% interval (bootstrap percentiles 0.83 and 99.17). Ablations and secondary metrics are exploratory and use plain 95% CIs.
- **Expected power:** the test split has 55 instances and at most K labelled candidates each. If the pilot's share of wrong patches holds, positives will be few and CIs wide, so "inconclusive" is a likely outcome and will be reported as such.

## Metrics
- **Primary:** PR-AUC for label 1, computed as average precision (step-wise, as `sklearn.metrics.average_precision_score`). A constant score (B0) gets the share of label-1 pairs.
- **Operating point:** precision and recall for label 1 at a false-alarm rate of **10%**. The false-alarm rate is the share of label-0 pairs flagged as wrong.
- **Calibration:** ECE with 10 equal-mass bins, plus a reliability curve.
- **Cost:** dollars per verdict, taken from `runs/ledger.jsonl`, and wall-clock seconds per verdict, including sandbox time.
- **Uncertainty:** CIs (level per "Multiplicity" above) from a bootstrap that resamples instances, not pairs, because candidates of one instance are correlated. 2,000 resamples, seed `20261206`. Comparisons between two systems use a paired bootstrap over the same resamples.
- **Verdict mapping:** two thresholds on P(wrong), chosen on dev and frozen in M6:
  - `reject` if P(wrong) >= t_reject, where t_reject is the lowest threshold with a false-alarm rate <= 10% on dev;
  - `trust` if P(wrong) < t_trust, where t_trust is the highest threshold that lets through at most 10% of dev label-1 pairs (capped at t_reject);
  - `review` in between.
- **Free choices fixed now:**
  - Stage scores become one P(wrong) by L2 logistic regression fit on dev only. Its regularisation strength is chosen by 5-fold cross-validation grouped by instance (seed `20261206`).
  - B1 is one LLM call per pair. It sees the issue and the candidate patch in delimited blocks and returns P(wrong) in [0, 1] as a verbalised probability through a structured schema. Its model and prompt are recorded in the deviations log before its first dev run, and frozen before M7.
  - Everything tuned on dev (features, combiner, thresholds, B1 prompt) is committed before the M7 run, and that run records the commit.

## Analysis rules
- Tune only on dev. The test split is run once, in M7 (D-015).
- Report all baselines and all negative results.
- Any deviation from this file is logged below with date and reason.

## Deviations log
Changes to how labels are built, made during the M1 pilot, before any verifier existed. None of them changes what E contains or the label rule.
- 2026-12-06: each file in E is run in its own test process, instead of all files in one command (D-016). Running pytest's own suite in one session made many tests fail under gold through cross-file interference (an aborted attempt; no count kept).
- 2026-12-06: a run counts as evidence only if it reached the test-output marker or reported a failed patch apply. Otherwise the pair gets the new status `infra_error` and no label, and it is retried on the next run (D-018).
- 2026-12-07: pilot result, run `runs/20261206T185914Z-3b893a`: 30 pairs, 23 labelled 0, 4 labelled 1, 3 excluded (broken gold environment). No disagreement with the official resolved flag. Two instances used the official-files fallback.
- 2026-12-07: fixes from the independent review (D-019), all before any verifier output. The evidence rule is stricter (end marker required; a SIGKILL-ed test process means `infra_error`). The sympy parser records skips and xfails instead of treating them as missing. The `timeout`, `apply_failed` and `gold_broken` rules already in the code are now written above. Rerun from the cache: `runs/20261207T024156Z-a13551` (commit `aa0b498`), byte-identical label table to the first pilot run.
- 2026-12-07: K for the full labelling runs (dev in M2, test in M7) is **3**, as in the pilot, before either run. The pilot's candidate runs averaged 82 s (`runs/20261206T185914Z-3b893a`, sum of `seconds` over 27 labelled pairs at 2 runs each); the Docker engine here fits one 2 GB container at a time, so K = 3 keeps a split to roughly half a day of container time. Config: `config/labels_dev.yaml`.
- 2026-12-07: sandbox hardening before the full runs (D-020): all Linux capabilities dropped and `no-new-privileges`, on top of no network and resource limits. In an ad hoc smoke check (not a committed run) of pytest-7324's gold run, the only status change was `test_cache_failure_warns`, which now passes, because root without `CAP_DAC_OVERRIDE` respects a read-only directory as a normal user would. Labels from here on use the hardened sandbox; the pilot rows are recomputed in the full dev run.
- 2026-12-16: details of the combiner that the text above leaves open, fixed before the first fit. The stage 2 result per dev pair had already been looked at next to its label (which pairs have a new failure), so these are not blind choices; none of them was picked by trying alternatives.
  - The strength is chosen by the lowest held-out log loss, from 0.1, 0.3, 1, 3, 10, 30, 100, 300 (summed loss, standardised features, unpenalised intercept, no class weights).
  - Dev scores come from nested cross-validation: 5 outer folds grouped by instance, and the strength is chosen again by 5-fold grouped cross-validation inside each training part. The model for the test split is fit on all of dev.
  - Features: all features of stages 1 and 2, except `files_lost` and `share_of_files_compared`, which depend on how fast the machine was.
  - "Stages 1-2" in H1 means this one combiner. Stage 1 alone and stage 2 alone are ablations.
- 2026-12-16: details of stage 3 that the text above leaves open, fixed before its first model call and before any probe was run. The dev labels and the stage 1-2 results were already known, so these are not blind choices.
  - Probes are small Python scripts written by `claude-sonnet-5-5` (effort `low`, at most 4,000 output tokens per call, at most 4 probes per call). Issue probes are written from the issue alone, once per instance; change probes from the issue and the candidate's diff, once per patch. The prompts may be changed on dev until they are frozen for M7; every change is a commit.
  - Every probe runs twice per patch, with two different hash seeds. A probe whose result differs between the two is unstable for that patch and gives no evidence. A result is what the probe printed plus the type of the exception it raised; memory addresses, temporary paths and durations are masked. A probe that fails with the same syntax, import or name error on base and on the candidate is invalid and is dropped. Dropped probes are counted.
  - Signal A (`change`): among valid change probes, the share whose result changed although the model said the issue does not call for it, and the share that did not change although the model said it should.
  - Signal B (`consensus`): all valid probes also run on other patches for the same instance. A probe counts if at least 3 other patches give a stable result and more than half of them agree. Features: the share of those probes where the candidate differs from the majority, and the mean share of other patches it differs from.
  - Signal C (`issue`): among valid issue probes, the share failing on the candidate, and the share failing on it among those that also fail on base.
  - Each signal also has a flag for "no usable probe"; its other features are then 0.
  - Other patches: leaderboard entries in a seeded random order per instance, distinct non-empty patches, at most 5, never the candidate itself or a patch identical to it. They are drawn **without looking at their official result**: that result comes from the hidden tests, so a vote among plausible patches only would leak it (hard rule 1). The candidates themselves are plausible by definition of the task.
  - "Stages 1-3" in H2 means the one combiner fitted on the stage 1-2 features plus all three signals, with the M4 fitting procedure unchanged. Adding A, B or C alone are ablations.
- 2026-12-16: the stage 3 model is called through OpenRouter (`anthropic/claude-sonnet-5.5`, pinned to Anthropic's own endpoint) instead of Anthropic's API directly. Same model, same list price; decided before the first call (D-029).
- 2026-12-16: the stage 3 model is now `z-ai/glm-5.4` (Z.ai's own endpoint through OpenRouter, effort `low`), chosen by the human for cost before any probe was written by any model. Only five arithmetic smoke calls had been made (run id `smoke-m5-glm` in the ledger).
- 2026-12-16: the stage 3 model is `anthropic.claude-sonnet-5-5` on Amazon Bedrock (effort `low`), the model first planned. The human has AWS access and cannot add credit to OpenRouter. Still before any probe was written by any model (D-031).
- 2026-12-16: the stage 3 model is `global.moonshotai.kimi-k3.1` on Amazon Bedrock (effort `low`), because the planned Claude models are not available to the human's AWS account (D-032, D-033). Chosen before any probe was written for a dev instance; the only probes seen were for one made-up sympy issue, used to test which models answer.
- 2026-12-16: the rule for signal C changes after the dev pilot (D-034), before it is recomputed on any patch. Reason: many issue probes were wrong themselves and failed on every patch.
  - An issue probe counts only if at least 3 other patches give a stable result on it, and at least one known patch (the candidate or another one) passes it. A check that no known patch passes is evidence about the check, not about the candidate; it is dropped and counted. Cost of the rule: if every known patch is wrong in the same way, signal C stays silent.
  - Signal C therefore needs the other patches too, also when it is used alone. They are drawn as before, blind to their official result.
  - Go/no-go for the full dev run, fixed now: on the pilot, at most 3 of the 26 correct patches may have `issue_failed` above 0. Otherwise the full run does not start.
- 2026-12-16: second change to signal C after its no-go (D-036), written before any new issue probe exists. Not blind: the same 30 pilot patches and their labels are known.
  - For each issue probe the model also states `fails_before_fix`: should this check fail on the code as it is before any fix? The probe runs on base anyway. If the statement is false there, the model misread the code and the probe is dropped for signal C and counted. The rule of the entry above (at least 3 other results, at least one known patch passes) stays.
  - The issue prompt also says to let the script compute expected numbers instead of working them out by hand.
  - Change probes, signal A and signal B keep their definitions. Issue probes are written again for every instance, so signal B changes where it uses them.
  - Go/no-go as before, on the same pilot: at most 3 of the 26 correct patches may have `issue_failed` above 0. If it is missed again, signal C is reported as not working and is not changed a third time.
- 2026-12-16: more data before the M7 run, at the human's request ("add more data before M7 ... as generic as possible"). Written before any patch, label or verifier output of the new repositories was looked at; only issue counts and the number of passing leaderboard entries per repository were. Not blind to the old data: all dev results so far are known, and they are the reason (8 wrong patches from 5 instances cannot decide anything). The simulation behind the size is `runs/20261216T113226Z-8f7236` (D-038).
  - **New instances:** 150 SWE-bench Verified instances with at least one plausible candidate, same sources and revisions as before:

    | repository | dev | test | total |
    |---|---|---|---|
    | django/django | 24 | 36 | 60 |
    | sphinx-doc/sphinx | 10 | 15 | 25 |
    | matplotlib/matplotlib | 8 | 12 | 20 |
    | scikit-learn/scikit-learn | 8 | 12 | 20 |
    | astropy/astropy | 0 | 13 | 13 |
    | pydata/xarray | 0 | 12 | 12 |
    | total | 50 | 100 | 150 |

  - **Selection:** per repository, the eligible instance ids are sorted and shuffled once with the seed string `"20261206:{repo}"`. The first ids go to test, the next ones to dev, in the numbers above. Labels, verifier results and the share of passing entries play no part. django is capped so that it does not dominate; seaborn and flask stay out (3 instances together).
  - **Unseen repositories:** astropy and xarray appear only in the test set. They were picked because they are the two smallest of the six, which costs dev the least. No feature, prompt, threshold or combiner may be changed because of them.
  - **The existing split does not change.** The new ids go to new files next to it, written once. The test set of M7 is the old test list plus the 100 new test instances. `tests/test_leakage.py` must cover the new test file before it is written.
  - **Candidates and labels:** K = 3, same seed, label rule, extended test set, exclusions and time limits as before. An instance that drops out (for example `gold_broken`) is counted and not replaced.
  - **Pilot of the tooling:** two instances per new repository, to check test-file patterns, log parsing, images and run time. For django, sphinx, matplotlib and scikit-learn they are the first two dev ids. For astropy and xarray they are the first two ids after the selected ones; those belong to neither set and are never scored. Fixes after the pilot may concern parsing and infrastructure only, and are logged here.
  - **If money or time is short,** the sample is cut before labelling starts beyond the pilot: every number in the table is multiplied by the same factor, rounded down, and each list keeps its first ids. The final numbers are logged here first. There is no extension or cut after a label of the new data has been seen.
  - **Hypotheses, margins, intervals and the decision rule do not change.** H1 to H3 are decided on the whole test set, every pair weighted equally. Reported next to them as exploratory, with 95% intervals: the old repositories, the new ones, and the two unseen ones. No result is dropped because a subset disagrees.
  - **Dev:** the combiner, the prompts, the thresholds and B1 are tuned on old and new dev together. The M5 ablation on the 149 old dev pairs is reported as it is, and repeated on the larger dev set.
  - **Known weakness:** these fixes are public, and the models may have seen them in training. This can favour every system that uses a model, and is stated with the results.
  - A second source of labels (for example the extra tests of UTBoost, arXiv 2506.09289) may be added as a secondary analysis, only after its licence and coverage are checked and only with its rule logged here first. The primary label stays.
- 2026-12-16: clarifications to the rules for the 150 new instances, after the independent review and before any new label exists.
  - **Cut:** it is decided once, after the tooling pilot, and only from the cost and time measured there. The factor is the amount the human has approved divided by the projected cost, at most 1. The pilot's labels play no part; "no cut after a label has been seen" means any label beyond the pilot.
  - **Pairs without evidence:** if a stage still gives no evidence after one rerun, the pair stays in the sample. Every system that uses this stage scores it with the share of wrong pairs in dev and the verdict `review`. Their number is reported.
  - **Test labels:** before the M7 run, only the number of pairs per status (`labelled`, `gold_broken` and so on) may be looked at for test instances, not the labels or the share of wrong patches.
  - **Tuning:** changes to what a signal or feature means (such as the proposals in D-039) are logged here before any new dev label beyond the pilot is seen. Fitting, thresholds and B1's prompt may use old and new dev until the freeze before M7; each change is a commit.
- 2026-12-16: M6 design (B1, stage 5, router), written before the first B1 or stage 5 call. Not blind: all M4 and M5 dev results are known.
  - **B1:** one call per pair to `global.moonshotai.kimi-k3.1` on Amazon Bedrock, effort `low`, at most 4000 output tokens, issue and patch cut at 20,000 characters each: the same settings as stage 3. Prompt: `assay/stages/judge.py`, version `judge-1`. The reply has a short reason and P(wrong), which is used as it is, without recalibration. The prompt says that the patch already passes the official tests (true for every pair by definition) and gives no base rate.
  - **Stage 5:** the same call and prompt, plus one more delimited block with the evidence lines of stages 1 and 2. Its only feature is the log-odds of P(wrong), clipped to [0.01, 0.99]. The combiner variant `stages12_judge` is fitted like the others (features of stages 1-2 plus this one).
  - **Cascade (the primary system of H3):** stages 1-2 score every pair with the `stages12` model. A pair whose score is at least `escalate_at` goes to stage 5 and gets the score of the `stages12_judge` model instead. Stage 3 is not part of it: its model cost ($0.061 per verdict on dev) is expected to be above B1's, and it showed no reliable gain on dev.
  - **`escalate_at` uses cost, not labels:** the pairs with the highest stage 1-2 scores are escalated, as many as keep the mean model cost per verdict on dev at or below 40% of B1's (H3 allows 50%; the rest is room for the test set to differ). Pairs with equal scores are escalated together or not at all. Eight wrong patches are too few to tune a threshold on.
  - **`t_reject` and `t_trust`** follow the verdict mapping above, on the cascade's out-of-fold dev scores.
  - **Freeze:** M6 freezes these values in `config/router.yaml` for the old dev set. If the 150 new instances are labelled, models and thresholds are fitted once more by the same rules on old and new dev together, before M7.
  - **Exploratory:** the frontier (recall at 10% false alarms and PR-AUC against dollars per verdict) for every system and for every share of escalated pairs; a second judge model on the pilot pairs. Nothing is chosen from them.
  - **Not done:** stage 4 (mutation testing) and a stage 5 that also sees stage 3's evidence.
  - **D-039 proposals:** used for the refit on old and new dev together, not for the M6 figures: (1) `suite.files_with_new_failures` becomes log(1 + count); (2) signal B ignores, on issue checks, the votes that equal the behaviour of the unfixed code. Not used: (3) a separate call for `issue_expects_change`.
- 2026-12-16: second judge, written before its first call. `zai.glm-5` on Amazon Bedrock answers B1's prompt (`judge-1`, same limits) for the 30 pilot pairs. If it refuses the setting `effort: low`, the setting is left out and this is reported. Compared with Kimi K3.1 on the same pairs: share of pairs on different sides of P(wrong) = 0.5, mean absolute difference and Spearman rank correlation. Exploratory: no system is changed or chosen because of it. All dev results of M6 so far are known.
- 2026-12-16: deviation, after the M6 dev results. Seconds per verdict count container time only. The wait for the model is not measured for B1, stage 3 or stage 5, because replies are saved first and replayed for scoring. Seconds do not count toward any hypothesis.
- 2026-12-16: decisions for the refit on old and new dev together (D-043, D-045), approved by the human, written before any patch, label or verifier output of the new instances was looked at. Not blind to the old dev results, which are the reason for them. They do not change the M6 figures.
  - **Judge score of escalated pairs:** the cascade uses the judge's own P(wrong), recalibrated with one slope and one intercept on its clipped log-odds, instead of the `stages12_judge` regression. It is fitted like every other variant (same cross-fitting, same choice of the penalty, which acts on the slope only), with `judge.log_odds` as its only feature. The judge still sees the evidence of stages 1-2. `stages12_judge` stays as an ablation.
  - **Raw counts:** every feature that is a raw count becomes log(1 + count): `static.source_files`, `functions_touched`, `new_files`, `existing_tests_modified`, `test_checks_removed`, `source_checks_removed`, `broad_except_added`, `literal_special_cases`, `dependency_files_touched`, `source_files_not_in_issue`, and `suite.files_with_new_failures` (this one was decided before). Features that already are logarithms, shares or yes/no stay.
  - **Escalation rule:** unchanged (highest stage 1-2 scores, up to 40% of B1's cost). It misses 6 of 8 wrong patches on old dev, but eight patches cannot justify another rule.
  - **Relabelling:** sympy-13480 and sympy-13551 are labelled once more from scratch, without cached results, one container at a time on a machine doing nothing else, with the same label rule and candidates. The new result replaces the old one whatever it is; if gold times out again, `e_mode` stays `official`. No other old label is redone. `data/labels/dev.csv` keeps the old rows for the M3 to M6 figures; the new rows go to the new label table.
  - **Pairs without evidence, details:** a pair counts as without evidence for a stage only if the committed run of that stage, made after the one rerun, records no result for it. Any other missing result still stops scoring, so a forgotten run cannot pass as missing evidence. The share of wrong pairs is the one over all labelled dev pairs. For the cascade, a missing judge reply matters only for pairs it escalates. A dev pair without evidence in any run used for fitting is left out of the fit of every variant, and is scored by the rule; both numbers are reported.
- 2026-12-16: how the six new repositories are run, fixed before the tooling pilot and from public harness settings, file layouts and command lines only.
  - **Test files:** for django, `tests.py` also is a test file name. The other repositories use the same pattern as before.
  - **django:** its runner takes module names, so each file is translated to its module and run alone, as for the other repositories. Test names are qualified by file, because django prints the first docstring line instead of the name for some tests.
  - **Stage 1:** `django/test/` is product code (django's own test client and test case classes), not tests.
  - **Harness instances that fit no rule** (the official command does not list the files that the test patch touches) are `infra_error`, counted and not replaced.
- 2026-12-17: two infrastructure fixes during the tooling pilot, before its label table existed. They apply to every repository.
  - **Reversed patches:** if `git apply --reject` applies a part of a patch, the next fallback, `patch --batch`, takes that part for an already applied patch and undoes it. Such a run now counts as "the patch does not apply" (`apply_failed`, as already defined). Seen on an astropy pilot pair. No old dev label is affected; in the old cache it happened to one patch, used only as another patch's voter in stage 3.
  - **New test files:** when the test patch adds a file, the official `git checkout` of the test files fails as a whole, and the candidate's edits to tests stay. Files that exist at the base commit are now reset and the added ones removed first, as the definition of the candidate run says. No old dev instance has such a test patch.
  - **Truncated test names:** the dataset cut 676 required test names at a space (SWE-bench issue 290). The pinned harness (`grading.py`, 5.0.2) lets such a name stand for every test it begins, if those agree. Our copy of its rule lacked this, so a sound astropy instance counted as `gold_broken`. It now follows the harness. Names that match exactly are treated as before.
  - **scikit-learn threads:** its OpenMP code starts one thread per CPU of the host although the container may use 2, and the official test file of scikit-learn-14710 then did not finish in 900 s. With `OMP_NUM_THREADS=2` it takes 22 s and gold is resolved. The variable is set for scikit-learn only; on xarray it did not help.
- 2026-12-17: decisions after the tooling pilot (D-047), approved by the human before any new instance beyond the pilot was labelled. The pilot's results were known. It had no wrong patch, so nothing here can be tuned to detection.
  - **Cut to 60%.** The full plan needs about $48 of model calls (about $35 for the 150 new instances, $12 to $13 for the old test instances) and $36.19 is left in the budget. The human approved 60%. Every number in the table is multiplied by 0.6 and rounded down, and each repository keeps its first ids:

    | repository | dev | test | total |
    |---|---|---|---|
    | django/django | 14 | 21 | 35 |
    | sphinx-doc/sphinx | 6 | 9 | 15 |
    | matplotlib/matplotlib | 4 | 7 | 11 |
    | scikit-learn/scikit-learn | 4 | 7 | 11 |
    | astropy/astropy | 0 | 7 | 7 |
    | pydata/xarray | 0 | 7 | 7 |
    | total | 28 | 58 | 86 |

    The test set of M7 is the old test list plus these 58. The split files stay as written; the numbers are in `cut_2.yaml` next to them. The cut does not favour any system, but it widens the intervals and makes "inconclusive" more likely. The simulation of D-038 was not repeated for this size. There is no later extension.
  - **matplotlib gets 4 GB per container** instead of 2 GB, in every stage and for the labels, because the test files of matplotlib-24570 were killed at 2 GB. All other repositories keep 2 GB. Time limits do not change. If gold still fails or times out, the rules for `gold_broken` and `e_mode` apply as before.
  - **Voters of stage 3 that do not apply are replaced.** Voters are taken in the drawn order, as before without looking at any official result. One whose patch does not apply is skipped, until 5 have applied or 15 distinct patches were tried. Everything else about signals B and C stays, also the minimum of 3 votes. Before, such a voter used up one of the 5 places.
  - **Same rule for all data:** the refit and the M7 run use it on old and new instances alike. On old dev it concerns 6 of 149 pairs, each with 1 of 5 voters missing; no pair had lost its signal. The M5 and M6 figures stay as reported, with the old rule.
- 2026-12-18: calibration for the M7 run, the human's choice, before any test label or test stage result exists (D-057). **Platt scaling**, with no step added: every combiner already is an L2 logistic regression fitted on dev, and the cascade's escalated pairs use the judge's P(wrong) recalibrated with one slope and one intercept. Isotonic regression was the alternative; with 9 wrong pairs in dev it would overfit. B1's P(wrong) stays as stated, without recalibration, as fixed above.
- 2026-12-19: **the M7 run tests H1 only**, the human's decision, for cost (D-060). The held-out labelling was running; nobody had seen a test label, a share of wrong patches or a test stage result.
  - **H2 and H3 are not tested.** Stage 3, B1, stage 5 and the cascade are not run on the test set. They are reported as "not tested", never as supported, refuted or inconclusive, next to their dev readings. The choice is not blind to dev: there, stage 3 did not improve on stages 1-2 (D-052), which is why its cost was not judged worth paying.
  - **H1 does not change:** same systems (B0 and stages 1-2), margin, bootstrap, seed, models and decision rule. Its interval stays at 98.33%, although only one hypothesis is left: the level was set for three, and loosening it now would make support easier to reach. Stage 1 alone and stage 2 alone stay as exploratory ablations.
  - **No later test of H2 or H3 on this test set counts as confirmatory:** the single run (D-015) will have shown its labels.
- 2026-12-21: **the held-out stage 1-2 run is repeated for what its full disk lost** (D-061), before any test label or test score was seen. 80 of 293 pairs had no evidence and 11 cached container runs carried disk errors. Every container run from the moment the disk filled runs again, on the same kind of machine with the same settings; only images are now removed after use. The rerun's output is the evidence of the M7 run.

Note (2026-12-24): Assay, the verifier named above, was renamed falsegreen (D-062); nothing pre-registered changed.
