# Pre-registration (fill in during M1, before any verifier result is seen; then only append)

Status: DRAFT. The data and label sections are written; hypotheses, metrics and margins follow after the pilot. Not yet reviewed by the human.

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
- **Not labelled:** candidates that are not plausible (B0 already rejects them), and instances whose gold run fails any FAIL_TO_PASS test (broken environment). Both are counted and reported.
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

- **H1: Stage 1-2 features beat B0 on dev.**
  - B0 says "trust" for every plausible patch. Its recall is 0, and its PR-AUC equals the share of wrong patches.
  - Supported if the PR-AUC of stages 1-2 exceeds B0's by at least **0.10** absolute, and the lower bound of the 95% CI of the paired difference is above 0.
- **H2: Differential signals add value over H1.**
  - Supported if adding stage 3 raises PR-AUC by at least **0.05** over stages 1-2, and the lower bound of the 95% CI of the paired difference is above 0.
  - Each stage-3 signal is also reported as a one-at-a-time ablation.
- **H3: The cascade matches B1 at lower cost.**
  - Supported if both of these hold:
    - the lower bound of the 95% CI of (cascade PR-AUC minus B1 PR-AUC) is above **-0.05** (non-inferiority);
    - the cascade's mean dollars per verdict is at most **50%** of B1's.
  - Seconds per verdict are reported alongside but do not count toward support.
- **Inconclusive:** if a CI is too wide to tell support from refutation, the result is reported as inconclusive, with the sample size. It is not reported as support.

## Metrics
- **Primary:** PR-AUC for label 1.
- **Operating point:** precision and recall for label 1 at a false-alarm rate of **10%**. The false-alarm rate is the share of label-0 pairs flagged as wrong.
- **Calibration:** ECE with 10 equal-mass bins, plus a reliability curve.
- **Cost:** dollars per verdict, taken from `runs/ledger.jsonl`, and wall-clock seconds per verdict, including sandbox time.
- **Uncertainty:** 95% CIs from a bootstrap that resamples instances, not pairs, because candidates of one instance are correlated. 2,000 resamples, seed `20261206`. Comparisons between two systems use a paired bootstrap over the same resamples.
- **Verdict mapping:** `trust` / `review` / `reject` come from two thresholds on P(wrong). They are chosen on dev to meet the 10% false-alarm rate and frozen in M6.

## Analysis rules
- Tune only on dev. The test split is run once, in M7 (D-015).
- Report all baselines and all negative results.
- Any deviation from this file is logged below with date and reason.

## Deviations log
- (none)
