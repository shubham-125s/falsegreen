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
- H1: Stage 1-2 features beat B0 on dev.
- H2: Differential signals add measurable value over H1.
- H3: The cascade reaches B1-level accuracy at lower cost per verdict.
(Each with the metric and the margin that counts as support. To be filled in before any verifier output exists.)

## Metrics
Precision and recall for label 1 at a fixed false-alarm rate; PR-AUC; calibration (ECE, reliability curve); dollars and seconds per verdict; bootstrap 95% CIs.

## Analysis rules
- Tune only on dev. The test split is run once, in M6 (as in `CLAUDE.md`).
- Report all baselines and all negative results.
- Any deviation from this file is logged below with date and reason.

## Deviations log
- (none)
