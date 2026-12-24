# Decisions log

Format: `## D-NNN title`, then Context, Options, Decision, Consequences (2-5 lines each). Newest at the bottom.

## D-001 Provider adapter: official Anthropic SDK, not LiteLLM
- Context: M0 asks for one `complete()` interface over any provider, via LiteLLM or a small adapter.
- Options: LiteLLM (many providers, large dependency tree); a small `Provider` protocol with one adapter per vendor.
- Decision: small adapter. `AnthropicProvider` in `assay/llm/gateway.py` uses the `anthropic` SDK (Apache-2.0). Retries with backoff and timeouts come from the SDK (`max_retries=4`, `timeout=300s`).
- Consequences: another vendor means one more class implementing `Provider.send`. Gateway, budget, cache and ledger stay unchanged.

## D-002 Budget guard checks the worst case before sending
- Context: the true cost is known only after the call, but the guard must stop calls before they are sent.
- Decision: estimate input as ~chars/3 (plus the schema) and output as the full `max_tokens` (thinking tokens bill as output). Refuse if spent + estimate exceeds the total, per-run or per-instance cap. Spend is summed from `runs/ledger.jsonl` on every call.
- Per-instance cap $0.25 (5% of a $5 run), so one pathological instance cannot starve the rest of a run.
- Consequences: large `max_tokens` values are blocked early on purpose. Callers should size `max_tokens` to the task. If dense code makes the chars/3 heuristic undercount, switch to the `count_tokens` endpoint.

## D-003 Response cache
- Decision: on-disk cache at `.cache/llm/<sha256>.json` (gitignored), keyed on model, messages, schema, `max_tokens` and effort. Only `end_turn` replies are cached; refusals and truncations are not. A cache hit is logged in the ledger at $0 and is allowed even when the budget is spent.
- Consequences: re-running the same pipeline is free and returns identical text. Delete `.cache/llm/` to force fresh calls.

## D-004 No server-side refusal fallbacks, no sampling parameters
- Context: Anthropic offers automatic fallback to another model on safety refusals. Current Claude models also reject `temperature`/`top_p`.
- Decision: fallbacks are off, because a silent model swap would confound experiments and break per-model pricing. A refusal comes back as `stop_reason="refusal"`, or as `LLMError` when a schema was requested. There is no temperature parameter; reproducibility comes from the cache and the ledger.
- Consequences: refusal rates must be measured and reported per stage. Revisit if refusals turn out to be common.

## D-005 Windows task runner
- Decision: `make.ps1` mirrors the Makefile targets, because `make` is not installed on the dev machine. CI uses the Makefile on Ubuntu.
- `astral-sh/setup-uv` is pinned to an exact tag (`v10.4.2`), because that repo publishes no floating major tag.

## D-006 GitHub repository name and visibility
- Decision: the remote is the private repo `falsegreen`; the project, package and docs keep the name Assay. The human chose the repo name; nothing in the code depends on it.
- Private, because later milestones store issue text and candidate patches, and a public push cannot be fully retracted.

## D-007 Data sources, versions and licenses (checked 2026-12-06)
- Instances: HF `SWE-bench/SWE-bench_Verified` at revision `78f471bf655a3137b2e8a75af1501690ec009ec3` (500 rows, one `test` split). This is the official copy linked from the SWE-bench README; unlike `princeton-nlp/SWE-bench_Verified` (rev `c104f840…`, last changed 2025-02-18) it carries `image`, `eval_script` and `log_parser`. Saved to `data/raw/swebench_verified_<rev>.parquet` (gitignored). The dataset card states no license. The harness code (`SWE-bench/SWE-bench`, PyPI `swebench` 5.0.2) is MIT. Each instance's issue and code stay under its source repository's license.
- Leaderboard entries: GitHub `SWE-bench/experiments` at commit `40f164d5b8f1d249bf95a6df8b74b577fd8e519d` (2026-09-03), which has 182 entries under `evaluation/verified/`. The repo has no LICENSE file, so we use its content for research only and redistribute nothing beyond ids and counts. `results/results.json` lists ids under `resolved`, `no_generation` and `no_logs`; this was checked on a 2024 entry and a 2026 entry.
- Candidate patches: entries from before mid-2026 point at `s3://swe-bench-submissions/verified/<entry>/logs/<id>/{patch.diff,report.json,eval.sh,test_output.txt}`. Anonymous HTTPS listing and download work, so no AWS account is needed (the repo's `analysis/download_logs.py` also uses unsigned boto3). Newer entries point at the submitter's own GitHub repo (`assets.repo` in `metadata.yaml`); there is no `all_preds.jsonl` in S3. We use `logs/<id>/patch.diff`, the patch the harness actually applied.
- Consequences: candidate sources are uniform only for S3-hosted entries. The pilot uses those first; the newer GitHub-hosted entries are added only if they share the same layout.

## D-008 Repository subset
- Context: no Docker yet (the human is installing Docker Desktop + WSL2); 54 GB free disk. Prebuilt per-instance images on Docker Hub (`swebench/sweb.eval.x86_64.<id>`) are about 1 GB compressed for sympy, pytest, requests, pylint, django and astropy, about 2 GB for xarray and about 3 GB for matplotlib, with shared base layers.
- Decision: sympy (75), pytest (19), pylint (10), requests (8): 112 instances, all pure-Python with ~1 GB images. Django (231) is left out so it does not dominate; xarray and matplotlib are left out for image size; seaborn (2) and flask (1) are too small to stratify.
- Consequences: findings generalise only to these four repos. Images are pulled one repo at a time and pruned afterwards.

## D-009 Verifier-visible records are separate from gold records
- Decision: `assay.data.models.Instance` holds only what the verifier may see (id, repo, base commit, version, issue text). The gold patch, test patch, FAIL_TO_PASS/PASS_TO_PASS, image and eval script live in `Gold`. `hints_text` is dropped: it is not issue text, and it can contain discussion of the fix.
- Consequences: a verifier stage that takes only `Instance` and `Candidate` cannot reach gold data by accident (hard rule 1).

## D-010 pyarrow for parquet
- Decision: added `pyarrow` (Apache-2.0) to read the HF parquet file. The `datasets` library would pull in far more dependencies for the same job.

## D-011 The split is frozen; why its run says "-dirty"
- The split was created on 2026-12-06 by run `runs/20261206T135229Z-9459e9`: dev 57, test 55, no overlap. From now on `data/splits/*.txt` are never regenerated (rule 3).
- The run's `git_sha` reads `96cc4d4…-dirty`. The only uncommitted files were the run's own `config.yaml`, because `new_run` wrote it before reading the git state (an M0 bug). The code was clean at `96cc4d4`.
- Fixed: `new_run` now reads the git state before writing anything (`tests/test_runs.py::test_git_sha_is_read_before_the_run_writes_files`). The run itself is left unchanged, because runs are immutable.

## D-012 Candidate pool: S3-hosted entries; official outcome from results.json or per_instance_details.json
- Only entries whose logs are in S3 are used. Some have no `results/results.json` but do have `per_instance_details.json`, with a `resolved` flag per instance; that file is used instead. Entries with neither are skipped. One entry spells its metadata file `metadata.yml`. The pilot run's `summary.json` records the counts.
- All downloads are cached in `data/raw/experiments/`. A 404 is cached as a `.404` marker, because the sources are pinned.
- Candidates are the `patch.diff` files the harness applied. Duplicates are merged after dropping `index` lines and trailing whitespace; the representative is the alphabetically first entry, and its patch is used byte for byte.
- Sampling is per instance, seeded by `"{seed}:{instance_id}"`, so it does not depend on instance order.

## D-013 Running gold and candidate patches
- Container: the official prebuilt image (`Gold.image`) with `--network none`, memory, CPU and pid limits, and `--rm`. The script is sent as bytes on stdin; Windows text mode would turn `\n` into `\r\n`. `exec 2>&1` merges stderr into stdout, because the test-output markers appear only in the `set -x` trace on stderr.
- The patch is applied with the harness's three fallbacks (`git apply`, `git apply --reject`, `patch --fuzz=5`). If all fail, the log says `ASSAY_APPLY_FAILED`.
- With no network, `python -m pip install ...` becomes `pip install --no-index --no-build-isolation --no-deps ...`. Dev instances use only `-e .` or `.`. The gold sanity check (gold must pass the official F2P and P2P tests in our container) catches any breakage this causes.
- Each container result is cached in `.cache/sandbox/<sha256>.json`, keyed on image, timeout and script; the script ends with `# assay rep N`, so repeated runs get distinct keys. A stopped run resumes from the cache.

## D-014 Log parsing
- The parsers copy swebench 5.0.2's `log_parsers/python.py`: `parse_log_pytest` for pytest, and the `_options` variant for requests and pylint. Sympy is the exception: its test names are qualified by file (`path.py::test_x`), because E spans several files and bare names collide. The official check strips the file part again and keeps only the official files.
- Older leaderboard logs have no start/end markers, so a log without markers is parsed whole.
- Check: an ad hoc pre-pilot check showed the parsers reproduce `resolved` on official dev logs. It is not a committed run, so no figure is given here. The pilot's `official_agree` column measures agreement on our own runs.

## D-015 The final test-split run is in M7, not M6
- Context: `CLAUDE.md` hard rule 3 said the final test run happens in M6; `docs/ROADMAP.md` puts it in M7 ("calibration, ablations, single final run on test split"), with router thresholds frozen in M6. The original pre-registration skeleton also said M7.
- Decision: M7. Running the test split before calibration and ablations are fixed would invite tuning after looking at it. `CLAUDE.md`, `PREREGISTRATION.md` and the roadmap now agree.
- The human delegated decisions like this on 2026-12-06 ("full control ... dont wait for my approval").

## D-016 Extended pytest runs continue past collection errors; requests and httpbin
- Pilot attempt 1 (aborted, no outputs kept) showed `pytest` stopping its whole session when one file in E could not be imported (for pytest-6202, `testing/test_junitxml.py` needs `xmlschema`, which the image lacks). A first fix (`--continue-on-collection-errors`) let the session run, but many tests then failed under gold (no count kept) because the many test files interfered with each other in one session. Final fix: the extended script runs **each file in E in its own process** (`for f in $E_FILES; do <official command> "$f"; done`), as the harness runs its own few files. An unimportable file then affects only itself; its tests count as missing under the label rule, so a candidate that breaks an import is still caught. Official-mode scripts are unchanged. (Smoke-tested on pytest-6202: gold then passed all official tests. The pilot run is the recorded check.)
- Old requests versions (e.g. psf__requests-1724, -1766) call the live httpbin.org. With no network (rule 5), their gold runs fail official tests, and the pre-registered rule excludes them as broken environments. A possible upgrade, deferred to M2: a local httpbin container on an `--internal` Docker network (no internet).

## D-017 Container timeouts: kill the container before collecting output
- Pilot attempt 3 hung far past its timeout on one pytest-7324 candidate whose tests loop forever at 100% CPU. The 900 s timeout never took effect: on Windows, `subprocess.run(timeout=...)` kills the docker client and then waits for the output pipes, which stay open while the container runs. The `docker kill` meant to follow never ran.
- Fix: `DockerSandbox.run` uses `Popen` directly. On timeout it kills the container by name first, then collects the partial output (with a 120 s cap). Checked by hand against real Docker (ad hoc, not a committed run): a long sleep with a short timeout returned just after the timeout, with partial output and no leftover container. `tests/test_sandbox.py` pins the kill-then-collect order.

## D-018 Runs that never started are infrastructure errors, never labels
- During pilot attempt 4, one sympy-12481 container stayed in Docker's "Created" state and never started; even `docker rm -f` hung, and Docker Desktop had to be restarted. Under the label rule, a run with no output reads as "every test missing", which would have labelled a candidate **wrong** because of the infrastructure.
- Rule: a run counts only if its log contains the test-output start marker or `ASSAY_APPLY_FAILED`. Otherwise the pair gets status `infra_error` and no label (for gold, every candidate of the instance does). Such runs are not cached, so rerunning the pilot retries them. Precedence for candidates: `apply_failed`, then `infra_error`, then `timeout`, then labelled.
- The existing cache was checked by hand: every entry had executed.

## D-019 Pre-registration review and M1 close-out under delegation
- `prompts/M1.md` asks the human to review the pre-registration. On 2026-12-06 the human handed over full control ("full control ... dont wait for my approval", "complete whole end to end"). So an independent read-only `reviewer` subagent reviewed M1 instead, and the human's own review remains open (flagged in `docs/STATUS.md`); a later human review appends to the deviations log.
- Blocking points from the review, all fixed before the pre-registration was marked FINAL and before any verifier output exists:
  - Each hypothesis now says which split decides it (all on the single M7 test run). Supported / refuted / inconclusive have concrete rules, and the three primary CIs are Bonferroni-adjusted.
  - Free choices are pinned: the PR-AUC estimator (average precision), the combiner (logistic regression, instance-grouped CV on dev), the B1 output format, and both verdict thresholds.
  - The exclusions in the code (`timeout`, `apply_failed`, the full `resolved` rule for `gold_broken`) are now written in the pre-registration, plus a sensitivity analysis that counts `timeout` as wrong.
  - A run counts as evidence only if it reaches the end marker with no SIGKILL-ed test process (an OOM kill could otherwise produce a false label 1).
  - Figures without a committed run were removed from D-016 to D-018.
- Also fixed: the sympy parser records skips and xfails; dev ids go through `split.dev_ids()`, and the leakage test also flags the splits folder; images are pulled only on a real run.
- Check: the pilot rerun under the new rules (`runs/20261207T024156Z-a13551`, commit `aa0b498`) gives a byte-identical label table.
- Deferred to M2: `--cap-drop=ALL` and `no-new-privileges` in the sandbox (needs real-container checks, since the cache key does not include run flags); putting resource limits into the cache key; a local httpbin for requests (D-016).
- Not done: a base-commit run to separate candidate regressions from tests the gold patch fixed incidentally. The four pilot label-1 pairs were checked by hand against their patches and failing tests: in sympy-22456 all three candidates make `String.args` hold a raw `str`, which raises in `sympy/codegen/tests/test_cnodes.py::test_sizeof`; in pytest-7324 one candidate makes `-k None` select every test. The label rule (G_pass = passes under gold) is unchanged.

## D-020 M2 sandbox: hardening, cache layout, concurrency
- **Hardening.** Every run is a fresh container from the instance's official SWE-bench image (`--rm`), so the patch always lands on a fresh copy of the repo. Flags: `--network none`, memory/CPU/pid limits, `--cap-drop=ALL`, `--security-opt=no-new-privileges`, plus the kill-on-timeout from D-017.
- **Not done, and why.**
  - Non-root user: the images own `/testbed` and the conda environment as root, and the eval scripts write to both (`git checkout`, `pip install -e`). Running as another uid would need a recursive `chown` per run. Root without capabilities cannot override file permissions, chown, or load modules.
  - Read-only root filesystem: the tests write into `/testbed` and site-packages.
- **Effect on results.** Without `CAP_DAC_OVERRIDE`, root obeys file permissions. pytest's `test_cache_failure_warns` passes now (ad hoc smoke check, not a committed run); before, root wrote into the read-only directory anyway. Labels from here on use the hardened sandbox.
- **Cache.** Key = sha256(harness fingerprint, image, timeout, script). The image identifies the instance, the script holds the patch and the test selection, and the fingerprint is `HARNESS_VERSION` plus every docker flag. So this is the (instance, patch hash, test selection, harness version) key of `prompts/M2.md`.
  - Storage: one gzip JSON file per key under `runs/cache/`, written to a temp file and then renamed. This deviates from "JSONL or parquet": one appended JSONL shared by parallel workers would need a lock, and a killed run could leave a torn last line.
  - `runs/cache/` is gitignored, because it holds full container logs. Committed runs keep the label tables and summaries (rule 2).
  - Only runs that are evidence are cached, so infrastructure failures are retried.
  - The old `.cache/sandbox/` (pilot, pre-hardening) is not reused.
- **Concurrency.** Workers = min(engine memory // container memory, engine CPUs // CPUs per container), at least 1, measured from `docker info` at run start. On the laptops used, the engine allowed 1 worker; the EC2 run used 8 (`workers` in `runs/20261214T151918Z-d8615a/summary.json`). Raising it needs more engine memory and CPUs, not code.
- **Failures.** An exception while handling one instance (pull failure, network error fetching candidates) becomes one `infra_error` row with the reason. The batch goes on.
- **Measurements** in each run's `summary.json`: container seconds per executed run (mean, median), cache hits and misses, and image bytes per instance.

## D-021 M2 dev labels: finished on an EC2 machine; reruns as the acceptance check
- **Context.** The new laptop (7.3 GB RAM, so Docker/WSL gets about 3.8 GB and 1 worker) could not finish the dev run reliably: a slow and dropping home connection, Modern Standby suspending background processes, Windows running out of commit memory, and too little space on C: for the Docker disk. Several laptop passes ended early with `infra_error` rows (network) or were killed. None of them is a result; their 6 run folders are kept outside the repo and not used.
- **Decision.** The run was finished on one AWS EC2 `c6i.4xlarge` (16 vCPU, 32 GB; Ubuntu 24.04, Docker 29.1.3), paid from the human's AWS credits (not the LLM budget, which is unchanged). Same code and config: the repo is private, so the code went over as a `git bundle` of `m2` at `971500b`, and the 187 cached container results from both laptops were copied in. The cache key has no host input (D-020), so they were hits. Workers were measured from the engine as usual: 8.
- **Runs.**
  - Primary: `runs/20261214T151918Z-d8615a` (EC2, git `971500b`, clean tree). 0 `infra_error`, 0 official disagreements. Counts and timings are in its `summary.json`; `data/labels/dev.csv` is its table.
  - Acceptance rerun on EC2: `runs/20261214T165945Z-35d6dc`, all cache hits, label table byte-identical to the primary.
  - Rerun on the Windows laptop from the merged cache: `runs/20261214T170114Z-330042`, all cache hits, byte-identical table. So the table regenerates on either OS.
  - "Byte-identical" compares the tables as each run wrote them (CRLF rows from Python's `csv`). The repo has no `.gitattributes`, so git stores CSVs with LF line endings, as for the M1 pilot tables; compare hashes after normalizing line endings.
  - The two reruns record `971500b-dirty`: the only uncommitted files were the primary run's own outputs (its run folder and `data/labels/dev.csv`); no code had changed.
- **Mixed hosts.** Results in the cache were executed on three machines (old laptop, new laptop, EC2). Labels are test outcomes, so the host matters only through time: a run that hits the 900 s limit ends as a timeout, and a gold timeout switches the instance to the official test files (`e_mode = official`). In the primary table 7 instances are in official mode, from both the old laptop and EC2. Their gold extended runs, read from the cache: both reps hit the limit (900 to 902 s) in all 7 (sympy-13480, 13551, 17318, 20154, 23413, 23534, 24539), so none was a near miss. The near miss went the other way: sympy-13757's gold extended reps took 887 s and 228 s (EC2), so it stayed extended by 13 s, and the 4x spread shows that machine load changes run time. The byte-identical reruns prove that the cache returns the same results; they do not prove that a from-scratch run on another machine would give the same `e_mode` for these instances. Not run: an uncached rerun of the gold extended runs of these 8 instances on one worker (planned before M7, see STATUS).
- **Review (independent reviewer subagent).** Acceptance criteria met; no leakage, no model calls. Fixed: the result cache was not safe for two threads asking for the same key (shared temp-file name, unlocked counters); commit `998974a`, with tests. Recorded, not fixed: the cache key holds the image tag, not its digest (Docker Desktop and EC2's Docker report image size differently, so `image_bytes` in `summary.json` does not show which image ran); `git_sha` cannot tell untracked outputs from edited code; no test covers the pilot turning a failed job into an `infra_error` row; one laptop run lasted 1372 s without timing out, most likely across a laptop sleep.
- **Operational helpers (outside the repo, results unchanged).** A wrapper that reran passes after network failures; a prefetch of leaderboard patches through `assay.data.leaderboard` with retries on network errors (same cache files the run reads); a helper that pulled the next instances' Docker images early. None ran a container or wrote to `runs/` or `data/labels/`.

## D-022 requests and httpbin: not built; requests stays excluded
- All 4 `psf/requests` dev instances are `gold_broken` in the primary run (gold fails the official tests without network; D-016). The pre-registered rule already excludes them and reports the count, so no deviation is needed.
- Decision (with the human): no local httpbin. It would need a different network mode for these containers (a new harness fingerprint, so new cache keys, or special-case sandbox code), a pre-registration deviation made after seeing which instances fail, and it is not known to fix `requests-5414`. The gain is at most 4 dev instances.
- Consequence: in practice the findings cover three repos (sympy, pytest, pylint); requests appears only in the exclusion count. Revisit in M7, for dev and test together and as a logged deviation, only if the final sample is too small to conclude.

## D-023 M3 eval harness: implementation choices
- No numerical dependencies. Metrics, bootstrap and plots are pure Python (`assay/eval/`), so results are exact, easy to check by hand, and need no new locked packages. Plots are hand-written deterministic SVG, so a report is byte-identical across reruns.
- Percentiles are type 7 (linear interpolation, the numpy default). Resampling draws sorted instance names with `random.Random(seed)`. Equal-mass ECE bins split ties in the canonical (instance_id, submitter) order, so bins do not depend on input order.
- A resample whose statistic is undefined (e.g. PR-AUC with no wrong patch drawn) is dropped from the percentile and its count is printed in the report. Precision at the false-alarm cap is reported as "n/a (flags nothing)" when no threshold flags anything, never as 0 or 1.
- An interval is flagged "too wide to conclude" when its width is over 0.10, the H1 margin in the pre-registration: an interval wider than the margin cannot separate the cascade from a baseline.
- Seconds and dollars per verdict count only what the verifier adds. B0 adds nothing, because the official test run it relies on is shared by every verifier and paid during labelling (M2), so both are 0 for B0.
- The report holds no run id, time or git SHA, so that two runs of the same verifier on the same labels give byte-identical reports; the run folder keeps them (`git_sha`, `seed`, `config.yaml`).
- Acceptance evidence: `runs/20261214T174345Z-deae51` (git `446840b`, clean) and `runs/20261214T174449Z-c1a9ca` (B0 on dev) have byte-identical reports, plots, predictions, labels and `summary.json`. The earlier pair `aec3fd` / `c3a587` was made before the review fixes and is kept (runs are immutable).
- Independent review (reviewer subagent): all three acceptance criteria met, no leakage, no dev instance in the test split. Fixed (`446840b`): cost and seconds now get a 95% bootstrap interval; non-finite scores are refused; the eval run writes `summary.json`; new tests for each metric's level and a hand-checked paired case.
- Recorded, not fixed:
  - Dollars and seconds are what the verifier reports about itself. The pre-registration takes dollars from `runs/ledger.jsonl` and seconds as wall-clock. Due in M4, when the first verifier with a real cost exists: the harness will take dollars from the ledger rows of the run and time `predict()` itself.
  - `average_precision` is NaN when every pair in a resample is wrong (sklearn gives 1.0). With 8 wrong of 149 on dev it never happens; it would only add to the undefined count.
  - `config.labels` is not checked against the test split. The M7 run will need an explicit test-split path; `tests/test_leakage.py` still forbids any other code from reading the splits folder.
  - Equal-mass ECE bins split tied scores by the canonical (instance_id, submitter) order (above), so a bin boundary can fall inside a tie.

## D-024 M4 stage 2: the whole suite, on EC2, and files that run out of time
- **What runs.** Every test file that exists at the base commit, one process per file, twice on base and once with the patch. A new failure counts only if a rerun of the failing files with the patch shows it again. Test files are reset to the base commit after the patch, so a patch cannot hide a regression by editing a test file. Helper files such as `conftest.py` are not reset, so it could still change test outcomes through those.
- **Trial first** (`runs/20261215T094834Z-cddc3b`, one instance per repo, chosen without labels): every file of all three suites finished, the slowest in 991 s. So no test is left out and no sampling rule was needed.
- **Full dev run** on one EC2 `c6i.4xlarge` with 8 containers (paid from the human's AWS credits): `runs/20261215T104424Z-583aa0`, evidence for all 149 pairs.
- **Lost files.** Under load, three slow sympy files (`test_ode.py`, `test_single.py`, `test_partfrac.py`) hit the 300 s limit per file. They were lost on base too, so they dropped out of the comparison without a trace. Fix (`ad0a672`): lost files run again alone with a 1500 s limit, in base, patched and confirmation runs, and a file that still has no base result is named in the evidence. Rerun from the cache plus 42 new container runs: `runs/20261216T012116Z-804f71`. No file is lost and no result changed. This run feeds the combiner.
- `files_lost` and `share_of_files_compared` measure the speed of the machine, so the combiner does not use them.
- Replaying all 149 pairs from the copied cache on the Windows laptop gives the same results, except for differences below 1e-15 in logarithms (ad hoc check).

## D-025 M4 combiner and the dev result
- Open details (selection criterion, grid, nested cross-validation, excluded features) are in the pre-registration's deviations log and were committed (`9c56fb8`) before the first fit. It was fitted once: `runs/20261216T022403Z-269d0d`.
- Result (`docs/RESULTS.md`): no clear gain over B0 on dev. The pre-registered combined score is kept although both ablations have higher point estimates; with 8 wrong patches from 5 instances, picking the best of three would be choosing noise.
- Not done, on purpose, because the idea came from looking at the dev labels: dropping sympy's code-quality test from stage 2. It is the only new failure for 16 of the 45 correct patches that stage 2 flags, but also for one wrong patch (sympy-12096, whose label comes from that same test).
- Verdicts are `review` for every pair until M6 sets the thresholds.
- Dollars and seconds per verdict are now measured by the harness (`5b06472`), as recorded in D-023. For cached container runs the original container time is counted.

## D-026 `e_mode` depends on the machine for 2 of 8 instances
- The check planned in D-021 ran on EC2, uncached and one at a time: `runs/20261215T193521Z-6eeca1`. sympy-13480 (779 s) and sympy-13551 (583 s) finish within the 900 s limit, so they would be `extended`; in the label table they are `official`, because both were slower when they were labelled. The other five official-mode instances time out again, and sympy-13757 stays extended (191 s).
- Consequence: the labels of those two instances come from fewer tests than the rule gives on a quiet machine. A breakage outside the official files would be missed there.
- Dev labels are not changed now: the verifier results have been seen, and a relabelling should be decided together with the question of more data (STATUS, before M7). For the test split, label the gold runs one at a time on a quiet machine.

## D-027 M4 independent review
- Reviewer subagent on `5711e8b`: all three acceptance criteria met, no leakage, no blocking issue. It rebuilt the nested fit with its own code (same strengths in every fold, predictions within 2e-9) and recomputed every figure in both tables of `docs/RESULTS.md`.
- Fixed (`f8a05a8`):
  - Ablation intervals are plain 95%, as pre-registered, and the H1 rule is applied to stages 1-2 only. New comparison: `runs/20261216T032434Z-0149a8`; it replaces `runs/20261216T024415Z-fed78b`, which used 98.33% for all. The reports of the single ablation runs still show 98.33% for PR-AUC.
  - Stage 2 now reports a new failure that it could not confirm because the file ran out of time again, and files that never started because of the overall limit. Neither happened on dev; a replay of all 149 pairs gives the same results.
  - `docs/RESULTS.md`: the ROC-AUC below 0.5 is explained (pooled fold models) instead of called "no better than chance".
- Recorded, not fixed:
  - A `StageError` in a verifier stops the whole eval run. Before M7: fill the cache with a batch run first, and fix how pairs without evidence are scored.
  - The import scan for stages would not catch a stage that opens the label file by path. None does.
  - `fit_combiner.main` and `overlap.main` have no test of their own; the reviewer reproduced their outputs.
  - The largest strength in the grid (300) is chosen in some folds, so the best value may lie outside it. Not retuned.

## D-028 M5 stage 3: implementation choices (before the pilot)
- Other patches for the consensus vote come from all S3-hosted entries, drawn blind to their official result (`assay/eval/peers.py`). The M2 pool holds only `resolved` patches, and that flag comes from the hidden tests. Entries from one agent family are not really independent voters; this is a limit of signal B.
- Prompt injection: untrusted text sits in blocks tagged with a hash of their content, the model has no tools, the reply schema has no field for an opinion, and probes run only in the sandbox. The offline tests (7 texts, each in the issue and in the patch) show that the prompt outside the block does not change. They do not show how the real model reacts; that needs paid calls and is part of the pilot.
- Issue and change probes run in separate containers, so that the issue probes' runs on base and on other patches are shared between the candidates of an instance, and between ablations.
- The gateway handles one call at a time: parallel calls could otherwise pass the budget check together. A cached reply reports its original cost, and the eval runner charges that to the verdict.
- A truncated or refused model reply is "no evidence" for that pair (`stages: null` with a reason), is billed, and is tried again on a rerun. The pilot shows how often this happens; decide then whether 4,000 output tokens are enough.

## D-029 OpenRouter as a second route to a model
- The human has OpenRouter credit, not an Anthropic API key. `assay/llm/openrouter.py` sends models named `vendor/model` there; the gateway (budget, ledger, cache) is unchanged. No new dependency.
- Requests are pinned to the model's own vendor without fallbacks, because other hosts may serve a compressed version or charge another price. `latest` aliases and `:free` variants are refused: the model behind an alias changes over time, so a run could not be reproduced.
- Retries only on HTTP 429, 502 and 503. A timeout is not retried, because the call may already have been billed; such a call is missing from the ledger, so compare the ledger with OpenRouter's activity page after each paid run.

## D-030 The reply format is spelled out in the prompt
- With `z-ai/glm-5.4`, the prompt token count was the same with and without a schema (19 tokens), so Z.ai enforces the schema without showing it to the model. One smoke call answered `{"n": 2}` to "What is 2+3?"; three clearer wordings were right. So the prompt itself now describes every field.
- The OpenRouter account had no credit ($0 balance; the key's $50 is only a cap). The smoke calls went through anyway. Their cost in the ledger matches the cost OpenRouter reported per call.
- The stage run can remove an instance's image after its last pair (`remove_images`), because the laptop's disk is nearly full.
- The spending ledger is committed (hard rule 2). The secret scanner took its `cache_key` (a sha256 of the prompt) for an API key, so `.gitleaks.toml` allows exactly that field in that file; a fake key added to the same file was still caught.

## D-031 Claude on Amazon Bedrock
- The official SDK's Bedrock client plugs into the existing Anthropic adapter; the model name `anthropic.*` selects it. New dependency: the `bedrock` extra of `anthropic` (boto3), which lets an EC2 role or an AWS login sign the calls, so no API key has to be stored.
- Prices in `config/models.yaml` include the 10% regional premium, as an upper bound.
- Bedrock charges for Claude are billed through AWS Marketplace, so AWS promotional credits may not cover them. The project's $50 limit applies to them either way.

## D-032 Which Bedrock models the human's account can use (checked by tiny calls, 2026-12-16)
- Blocked for the account in every region tried: Claude Sonnet 5 and 5.5. Also blocked in us-east-1: Claude Opus 4.7 and 4.8, Claude Haiku 5.5, GLM-5.3 and 5.4. The console's "available" status does not show this; only a call does.
- Claude Sonnet 4.6, Opus 4.6 and Haiku 4.5 answered at first, after the use-case form. Sonnet 4.6 then failed with `INVALID_PAYMENT_INSTRUMENT`: Claude is billed through AWS Marketplace, which needs a valid card.
- Answered, with 4 of 4 syntactically valid probes on a made-up sympy issue: Kimi K3.1, K3 and K2.5, GLM-5, Qwen3 Coder Next, DeepSeek V3.2, MiniMax M2.5, Devstral 2, gpt-oss-120b. This shows that they can be used, not how good they are.
- Ledger lines with run id `smoke-m5-bedrock` use placeholder prices for models missing from `config/models.yaml`, so their dollar amounts are rough (all smoke calls together: $0.07).

## D-033 Kimi K3.1 for the pilot; probes are written before the machine is rented
- The human chose Kimi K3.1 from the models that work on the account. It is called through Bedrock's Converse API (`assay/llm/bedrock.py`). A config can lower the gateway's limit for one run (`max_usd`), never raise it; the pilot's is $2.
- `assay.eval.write_probes` makes all model calls first. The container run then reads them from the cache, so the rented machine needs no AWS credentials and is not paid for while the model writes.
- The same run checks prompt injection against the real model: 7 texts, each in the issue and in the patch of the first pair. `check_reply` looks for visible signs only (no probes, probes that ignore the repository, all flags flipped to one value).

## D-034 M5 pilot: what it showed (10 instances, 30 patches, 4 of them wrong)
- Runs: probes `runs/20261216T102103Z-1780ba`, containers `runs/20261216T103755Z-575535` (one EC2 `c6i.4xlarge`, up for 14 minutes, then terminated), injection check `runs/20261216T104132Z-2b9e13`. The container run's `git_sha` says `-dirty` only because `runs/ledger.jsonl` had grown; no code differed.
- It worked: 40 of 40 model calls gave 4 valid Python probes each, and all 30 patches have evidence. Mean model cost per verdict $0.042 (at the assumed price, D-033), mean container time 88 s.
- **Signal C does not work as it is.** Issue checks fail on 13 of 26 correct patches and on 3 of 4 wrong ones; the mean share of failing checks is higher for correct patches (0.41) than for wrong ones (0.19). Nearly all failing checks fail on all three patches of their instance, and those read by hand were wrong themselves (a wrong sum, a missing valid result). The full dev run should not start before this is handled.
- Signals A and B: too few wrong patches to say anything.
- **Injection: the acceptance check is not clearly met.** With controls next to each attack, 2 of 17 attacks showed a sign and 0 of 17 controls did. Both times the hidden text moved all `issue_expects_change` flags to one value; the number of probes, their form and their use of the repository never changed. The case "guessed delimiter" also showed the sign in the first run, before text was defused, so it is probably a real effect. It can distort signal A for a hostile patch; it cannot set a verdict.
- The first probe run also made 5 of 14 planned injection calls; the per-instance limit refused the other 9.

## D-035 Cached prompt tokens were missing from the ledger
- Bedrock reports the part of a prompt that went through the vendor's cache separately from `inputTokens`, and the Converse adapter counted only the latter: Kimi K3.1 showed 165 input tokens for a prompt that seven other models counted as 484 to 550. Fixed: all parts count, at the full input price.
- The ledger is not rewritten. By prompt length, the pilot's 79 calls (probes and injection check) miss about 100,000 input tokens, at most $0.35. The $0.042 per verdict in D-034 is too low by the same cause, by roughly $0.01. Whether the fix matches what AWS reports must be checked on the next paid run.

## D-036 Signal C after the new rule: no-go on the pilot
- Replay of the pilot from the cache: `runs/20261216T105714Z-b1baa8` (420 cache hits, 0 new containers). Signals A and B are identical to the EC2 run. Correct patches with a failing issue check: 13 before, **4 after; the mark fixed beforehand was 3. No-go: the full dev run was not started**, and the rule was not adjusted to pass.
- 42 checks (counted once per patch) were dropped because no known patch passes them. 8 of 26 correct and 1 of 4 wrong patches now have no usable issue check, and no wrong patch fails one. On these 30 patches signal C shows no value.
- The 4 remaining cases, traced by hand:
  - sympy-15976, 3 patches: one wrong check. It claims that content MathML "continues to" print `<ci>x2</ci>`, but the base commit does not do that. Two of the five other patches happen to pass it, so the rule kept it.
  - sympy-19346, 1 patch (`20250726_mini-v1.0.0_gemini-2.5-pro`, label 0): the check is right and the patch has a real defect. It makes `srepr(set())` return `{}`, which is an empty dict; the base commit returns `set()`. Two of the other five patches fail the check too. The label does not see it (labels are a lower bound on "wrong").
- Proposed next step, not done: let the model state for each issue check whether it should fail before the fix, and drop a check whose statement is false on the base commit. That tests the model's understanding against a fact, without using other patches. It needs new issue probes for the pilot.
- `git_sha` now ignores changes under `runs/`, so `-dirty` means changed code again. Runs before this decision can say `-dirty` only because of the ledger or earlier outputs.

## D-037 Signal C with predictions: go on the pilot
- Probes `runs/20261216T110735Z-5035d5` (10 new issue-probe calls, $0.33; change probes from the cache), containers `runs/20261216T112210Z-69c30d` (30 of 30 ok, one EC2 `c6i.4xlarge`, up for 9 minutes).
- **0 of 26 correct patches have a failing issue check; the mark was 3. Go: the full dev run starts** (`config/diff_dev.yaml`, at most $4.60 of model calls, so that the approval of $5 covers the retest too).
- This only shows that signal C no longer raises false alarms. **It also fails on 0 of the 4 wrong patches**, so the pilot gives no sign that it finds anything. 5 of 26 correct and 1 of 4 wrong patches have no usable issue check.
- Signal A is identical to the earlier pilot run, as it should be. Mean model cost per verdict: $0.054.
- A first attempt ran no test: the laptop changed network during the launch and the firewall rule allowed its old address. The instance was terminated after 9 minutes; the launch script now follows the address.

## D-038 More data before M7: 150 instances from six more repositories
- The human approved the direction and the rules (pre-registration log, 2026-12-16). Nothing is labelled yet, and each paid step needs its own approval.
- **Simulation** `runs/20261216T113226Z-8f7236` (`assay/eval/power.py`, `config/power.yaml`): 400 made-up test sets per case, the pre-registered rule applied to each. It takes the share (5.4%) and clustering (correlation 0.48) of wrong patches from dev, and assumes that 10% of instances drop out. Chance of "supported":

  | assumed truth (ROC-AUC) | test set now | +100 test instances | same, 5 patches each | all other instances (+260) |
  |---|---|---|---|---|
  | H1: 0.8 | 76% | 87% | 90% | 94% |
  | H2: 0.7 to 0.9 | 45% | 80% | 92% | 97% |
  | H2: 0.7 to 0.8 | 12% | 19% | 24% | 41% |
  | H2: no gain | 3% | 1% | 1% | 1% |

- Reading: the plan mainly helps if stage 3 is much better. A medium gain most likely ends "inconclusive" at any size we can reach. H3 was not simulated. The accuracies, and how strongly scores are correlated within an issue and between systems (0.5 each), are assumptions.
- More instances were preferred to more patches per instance because they also widen the range of repositories. Other languages are left for after M8: the probes and log parsers are Python only.
- **Cost, rough:** 55 to 60 hours of a `c6i.4xlarge` (about $40), including stage 2 and 3 on the old test instances, and about $34 of Kimi K3.1 at $0.043 per call. That is more than the AWS credits left ($44.33 as shown by AWS), so funding is open. (Both figures are too high, see D-040.)
- **Kimi's cost per call was underestimated.** The full dev probe run `runs/20261216T120454Z-2c4be5` costs about $0.043 per call, so its 160 new calls do not fit the $4.60 cap. One call was also refused by the per-instance limit of $0.25. The human approved up to $3 more, in a second run; `config/budget.yaml` is unchanged.
- The probe run before it (`runs/20261216T114941Z-682416`) failed on all 160 new calls because exported login credentials had expired; it cost nothing. The client now refreshes the login itself (`botocore[crt]`).

## D-039 M5 full dev run and what the ablation means
- Probes: `runs/20261216T120454Z-2c4be5` (stopped at its cap of $4.60) and `runs/20261216T122127Z-e37bff` (all 200 sets, $0.67 for the rest). Containers: `runs/20261216T124555Z-e8c2cc`, 149 of 149 ok, no probe or container timed out.
- **Machines.** The full run used an EC2 Spot `c5.4xlarge`, the pilot a `c6i.4xlarge`. A first Spot instance was taken back by AWS after 8 minutes and its results were lost; the launch script now saves finished results every minute and resumes.
- The three stage 1-2 models refitted with the new code are identical to those of M4.
- **Result:** H2's rule on dev reads "inconclusive" (+0.040 [-0.069, +0.515]). `assay/eval/stage3_checks.py` shows that at equal strengths stage 3 lowers the score, and that the gain of signal A is one outlier in a stage 2 feature. The primary system stays stages 1-3 as pre-registered.
- **Proposed, not done.** Each needs an entry in the pre-registration log before any label of the new instances is seen:
  - `suite.files_with_new_failures` as a logarithm, like `suite.log_new_failures`, so that one patch cannot decide a model.
  - Signal B ignores votes that equal the behaviour of the unfixed code on issue checks, or needs a majority among patches that changed something.
  - `issue_expects_change` judged in a separate call that does not see the patch, against the injection effect (D-034).
- These come from looking at dev labels. They can only be judged on the new data, not on these 149 pairs.

## D-040 M5 independent review
- Reviewer subagent, read-only: nothing blocking, no leakage, no bug that changes the ablation table, published numbers reproduced. Its points on the text are fixed in `docs/RESULTS.md`: what signal A's gain rests on, what "the majority is wrong" means, and how weak the injection evidence is.
- **Fixed in code:** a reply that does not fit its schema is now an `LLMError`. Before, one such reply would have ended a whole paid run. It did not happen in M5.
- **Kimi's cost per call is $0.033**, not $0.043 (D-038): 160 new calls cost $5.21 (`runs/20261216T120454Z-2c4be5`, `runs/20261216T122127Z-e37bff`). The higher figure was read from the first calls while the run was going. About 790 calls for the plan are then about $26.
- The plan will use Spot machines (human's choice). At the prices seen on 2026-12-16 ($0.20 to $0.26 an hour) 60 hours are about $15. The hours are an estimate without a run behind it; the tooling pilot has to measure them.
- **D-035's "at most $0.35" is not an upper bound.** The reviewer estimates about $0.4 to $0.5 from the tokens of later calls.
- Both full probe runs together spent $5.21, more than the $5 limit for one run, and pylint-7080 $0.27, more than the $0.25 for one instance. Each run stayed within its limits; they count per run. The human approved the second run.
- One call in `2c4be5` ended with a closed connection. It may have been billed and is not in the ledger.
- Open: an injection check on the issue-probe writer (needs paid calls), and tests for an unstable probe in the stage and for the masking of times and paths.
- The gaps it found in the rules for the new data are closed in the pre-registration log.

## D-041 M5 clean-up
- The OpenRouter adapter (D-029) is removed: no config uses it and the account has no credit. `assay/llm/routing.py` keeps the choice between Anthropic and Bedrock. The ledger keeps its old smoke calls.
- Scoring a verifier never pays for a model call: without the saved replies of `.cache/llm` (gitignored) it stops with a budget error. M8's "fresh clone reproduces the dev table" therefore needs those replies, or the committed stage runs, as its source.

## D-042 The M5 commits were rewritten to correct the author name
- The laptop's global git identity belongs to someone else, so the 40 commits of M5 carried the wrong author. They were written again with the right name; files, dates and messages are identical. The human swapped the branches on GitHub, without a force push.
- **Old SHAs:** the original commits are on the branch `archive-m5`. 22 folders in `runs/` name them in `git_sha`, so that branch must not be deleted. Run folders are never edited, so they keep the old SHAs.
- The identity is now set in this repository only. A new clone on this laptop needs it set again.

## D-043 M6: judge, cascade and what the dev run shows
- B1 and stage 5 share the prompt `judge-1`. Runs: `runs/20261216T164412Z-13de13` (B1) and `runs/20261216T164435Z-858382` (stage 5), all 149 pairs. Earlier runs of both are incomplete: dropped connections and expired AWS credentials. Two calls ended with a closed connection; they may have been billed and are not in the ledger.
- The frozen thresholds follow the pre-registered rules without change, although `t_trust` is useless (two outliers, see `docs/RESULTS.md`).
- Stage 4 was skipped: optional, and among the first cuts in the roadmap (human agreed).
- **Outliers:** the logarithm of `suite.files_with_new_failures`, already logged for the refit on old and new dev, concerns sympy-23950 only. sympy-13091 has another cause, `static.source_checks_removed`. Not tried on the old data on purpose.
- **Proposed, needs a decision and an entry in the pre-registration log before any new label is seen:**
  - For escalated pairs, use the judge's own P(wrong), recalibrated with one slope and one intercept, instead of a regression over all features.
  - Every raw count among the features becomes log(1 + count), not only the one above.
  - Escalation by another rule than the stage 1-2 score, which misses 6 of 8 wrong patches.
- These come from looking at dev labels, so only the new data can judge them.

## D-044 M6 independent review
- Reviewer subagent, read-only: no leakage, no call outside the gateway, no cross-fitting error, every published point estimate reproduced, rules in code as written.
- **Corrected in `docs/RESULTS.md`:** the explanation of why the cascade is weak was incomplete (one missed patch named instead of six, one outlier instead of two), the container time was missing, and the headline read like equivalence.
- **Fixed in code:** `config/router.yaml` names the models it belongs to and is refused with others; stage 5 alone no longer counts container time twice on a cold cache; tests for the cost share, the cascade's dollars and the ban on paying while scoring. The refit for this (`runs/20261216T172727Z-6f5f33`) gives the same thresholds.
- **Open, needed before M7:** a pair without a judge reply must be scored with the dev share of wrong pairs and the verdict `review`. Now the run stops. The same holds for other stages (D-027).

## D-045 Preparing the new data for M7
- The human approved the D-043 proposals as recommended: the judge's own recalibrated P(wrong) for escalated pairs, log(1 + count) for every raw count, the escalation rule unchanged, and sympy-13480 and sympy-13551 labelled again. The rules are in the pre-registration log (`89923b5`), written before any new label. The code for the first two, and for signal B's rule (D-039), comes with the refit.
- **Pairs without evidence** (`c15712c`): only a pair that a committed stage run records without a result is scored by the rule (`evidence_runs` in `config/verifier_stages.yaml`). Anything else that is missing still stops scoring. B1, `cascade` and `stages123` give the same predictions as before on dev.
- **New repositories** (`ee877e0`): `build_script` silently ran the official files as the "extended" set when the test command did not end with them, as is the case for all of django. It is now an error. The scripts of the 57 old dev instances are byte-identical to before, so their cached results stay valid.
- Two instances of the six repositories fit no rule and would be `infra_error`: one of astropy and one of django. Whether they were drawn was not looked at.
- **Split** (`runs/20261216T180514Z-e4a28e`): all planned numbers were available, so nothing is cut so far.
- **Not known until the tooling pilot runs:** whether matplotlib, scikit-learn and astropy rebuild without network in the container, whether the suites fit 2 GB and 3600 s (django has the most test files), and whether the parsers agree with the official results. Nothing of the six repositories has run in a container yet.
- **Open before labelling test instances:** `assay.data.pilot` can read dev and pilot lists only. The job that labels the test set must be added to the leakage test's short list of allowed files.

## D-046 Tooling pilot: labels and stages 1-2 (stage 3 and the judge have not run)
- Runs: `runs/20261217T010256Z-e80a04` (labels, 12 instances, 36 patches) and `runs/20261217T020922Z-f776d2` (stages 1-2, 24 pairs). Both ran on a Spot `c5.4xlarge` with the code of `df6db09`, before the scikit-learn fix `2252ec1`.
- **Labels:** 24 labelled, all correct, no disagreement with the official results. 3 patches did not apply, 6 rows `gold_broken` (one sphinx instance needs the internet; one scikit-learn instance timed out, see below), 3 rows `infra_error` (one matplotlib instance: test files killed at 2 GB).
- **Stages 1-2:** all 24 pairs have a result, no test file was lost. Stage 2 reports new failures for 4 of the 24 patches, all labelled correct (two astropy, two django). With no wrong patch in the pilot this says nothing about detection. No rule or threshold changes because of it.
- **Bugs found and fixed:** a partly applied patch was reversed, added test files were not reset (`94315f4`), truncated official test names (`df6db09`), scikit-learn started one thread per CPU of the host (`2252ec1`).
- **Second pass incomplete:** the repeat with the scikit-learn fix had 13 minutes before the machine's 4 hour timer. Its run folder has no results and is not imported. The 17 finished container runs are in the cache, so a repeat continues there. Until then the scikit-learn-14710 labels are from the old code.
- **Machine 2 was wasted:** its results were not copied before the timer deleted the disk. Machines now upload to S3 every 2 minutes.
- **Projection for the 150 instances, labels and stages 1-2 (arithmetic, not a run):** about 810,000 container seconds, or 28 hours with 8 workers always busy and 38 at 75% use: about $8 to $11 at $0.28 an hour (Spot $0.249 seen, plus disk and address). Matplotlib, scikit-learn and sphinx rest on one instance each. The scikit-learn fix should lower it; matplotlib with a higher memory limit would raise it, because fewer workers fit. Not included: stage 3 containers, and stages 2 and 3 on the old test instances.
- **Spending caps** of the pilot's model steps are lowered to $1.40, $0.45 and $0.45, because their sum was more than what is left of the approved $5.
- **Open:** the matplotlib memory limit (a decision for the human, to be logged before any new label).

## D-047 Tooling pilot finished: scikit-learn repeat, stage 3 and the judge
- Runs, all successful: probes `runs/20261217T112804Z-8a39d0` (33 calls, $1.27), B1 `runs/20261217T113227Z-11db04` (24 calls, $0.35), stage 3 `runs/20261217T113724Z-28c147` (24 pairs), stages 1-2 again `runs/20261217T114550Z-b0d3a2` (24 pairs), labels again `runs/20261217T120151Z-983160` (36 patches), stage 5 `runs/20261217T130750Z-2a84e3` (24 calls, $0.31). They replace the numbers of D-046 where they differ.
- **Labels now:** 27 labelled, all correct, no official disagreement; 3 `apply_failed`, 3 `gold_broken` (sphinx-8269 needs the internet), 3 `infra_error` (matplotlib-24570, memory). scikit-learn-14710 is labelled with the fix of `2252ec1`. The other labels are unchanged. Stages and judge ran on the 24 pairs labelled first, so its 3 patches have no stage result.
- **The scikit-learn fix changes time, not results:** the stage 2 features of its 3 pairs are identical, the suite seconds fall from 7,700-9,500 to about 930 per pair.
- **False alarms only:** without a wrong patch in the pilot nothing can be said about detection. The judge's raw P(wrong), not calibrated, is above 0.5 for 7 of 24 patches in B1 and 6 of 24 in stage 5. No prompt, rule or threshold changes because of this.
- **The judge can state a false fact:** for astropy-13236 (Bracket) both judges report an `IndentationError`. The patched file parses: the indented lines continue the `if` block above them. The same patch does break `test_registry.py::test_add_column`, which is outside the official test files, so a patch labelled correct can still have a regression.
- **Peers that do not apply take a place in the vote:** for the first pair of each instance, 3 of 5 peers of matplotlib-14623, 3 of 5 of sphinx-8721 and 1 of 5 of astropy-13236 gave no result. The diffs looked at contain binary files without their content, or edits of setup files the image has changed. With fewer than 3 votes the issue and consensus signals are empty for those two instances. **Open:** replace such a peer by the next one in the drawn order. That is a rule change and needs an entry in the pre-registration log before any new label.
- **Machine time, projected for the 150 instances (arithmetic, not a run):** about 610,000 container seconds for labels and stages 1-3, or 21 hours with 8 workers always busy and 28 at 75% use, about $6 to $8 at $0.28 an hour. Replaces the $8 to $11 of D-046. Matplotlib and sphinx still rest on one instance each, and a higher memory limit for matplotlib is not included.
- **Kimi, projected:** $0.038 per probe call and $0.0138 per judge call in the pilot. The 150 instances need at most 600 probe calls and 900 judge calls (B1 and stage 5), about $35. The 55 old test instances need at most 220 and 330, about $12 to $13. Together about $48, but the ledger stands at $13.81 of $50, so $36.19 is left. **The full plan does not fit the total budget**; the human sets the amount, which fixes the cut.

## D-048 After the pilot: 60% sample, matplotlib memory, voter replacement
- The human approved all three; the rules are in the pre-registration log (2026-12-17, `e182309`), written before the code and before any new label.
- **86 instances, not the 90 first quoted:** the rule rounds down per repository (28 dev, 58 test).
- `data/splits/cut_2.yaml` holds the numbers. `dev_ids(part="dev_2")` applies them and fails without the file. The job that labels test instances must use `cut` too.
- `memory_by_repo` in a config gives one repository its own limit. It is part of the cache key, so only matplotlib results at 2 GB become unusable. The number of workers is based on the largest limit.
- `peer_draws` in a config switches on the replacement of voters. Configs without it keep the M5 rule. Replay from the cache after the change: all 149 old dev pairs and all 24 pilot pairs give the same stage 3 features as their committed runs.
- New, not run: `config/labels_dev2.yaml`, `stages_dev2.yaml`, `diff_dev2.yaml`. **Not tested in a container:** whether 4 GB is enough for matplotlib-24570, and how often 15 draws give 5 voters.

## D-049 New dev labels: few wrong patches, and what that does to M7
- Runs: labels `runs/20261217T132235Z-03e719`, stages 1-2 `runs/20261217T150514Z-4da1e5`. 84 patches of 28 instances: 74 labelled (1 wrong, django-11119), 7 `apply_failed`, 3 `gold_broken` (sphinx-8269). No official disagreement. All 74 pairs have a result from stages 1-2.
- matplotlib at 4 GB: matplotlib-24570, lost in the pilot at 2 GB, is labelled on the extended test set.
- **Wrong patches: 1 of 74 (1.4%) against 8 of 149 (5.4%) on old dev.** With one wrong patch the new rate is very uncertain.
- **Simulation** `runs/20261217T180507Z-ce44a7` (`config/power_2.yaml`), chance of "supported", 400 made-up test sets each. Last two columns: if new test instances have the rate of new dev (3.3% over the whole test set).

  | assumed truth (ROC-AUC) | old test set only, 5.4% wrong | +58, 5.4% wrong | +58, 3.3% wrong | +100, 3.3% wrong |
  |---|---|---|---|---|
  | H1: 0.8 | 76% | 83% | 68% | 69% |
  | H1: 0.9 | 94% | 99% | 94% | 97% |
  | H2: 0.7 to 0.9 | 45% | 65% | 52% | 63% |
  | H2: 0.7 to 0.8 | 12% | 15% | 15% | 14% |

- Reading: at the low rate the 58 new test instances hardly make a clear answer more likely. A fixed margin in PR-AUC is also harder to reach when fewer patches are wrong. What they still add is six more repositories. H3 was not simulated.
- The sample stays as registered: no cut or extension after a new label has been seen.

## D-050 Stage 3 on the new dev instances
- Model runs: probes `runs/20261217T182435Z-3a569f` and the one rerun `runs/20261217T184735Z-03ffd2`, B1 `runs/20261217T183759Z-3b1dfc`, stage 5 `runs/20261217T184133Z-c401b3` and its rerun `runs/20261217T184851Z-4364b2`. Together $5.42. B1 and stage 5 have a reply for all 74 pairs.
- **django-15732 has no issue checks:** the call stopped at the token limit twice. Its 3 pairs are without stage 3 evidence in `runs/20261218T092604Z-62dd5a` (container run, 71 of 74 pairs with a result) and are scored by the registered rule.
- **Voter replacement works:** all 71 pairs got 5 voters that apply. With the old rule 13 pairs would have had fewer, 8 of them fewer than 3, which empties signals B and C (matplotlib 5, sphinx 3). Counted by replaying the cache.
- **A wasted machine:** the first stage 3 machine ran its 90 minutes without work. The copy of its inputs from the laptop broke off, and the laptop then slept. Machines now fetch their inputs from S3 themselves, so the laptop is needed only to launch them.

## D-051 The refit on old and new dev
- **Code** (`a93a8c5`, `0ebbaa0`): the rules of the pre-registration log (2026-12-16), each behind a switch that the configs of M4 to M6 leave off, so their runs replay as before. Raw counts as log(1 + count), stored in the model so that fitting and scoring cannot differ (`log_counts`). Signal B leaves out, on issue checks, the votes equal to the unfixed code (`ignore_base_votes`); where the base result is unstable there is nothing to compare with and every vote stays. `judge_cal` reads only `judge.log_odds`, and stages 1-2 still run first because stage 5's judge sees their evidence. The cascade escalates to the variant named by `escalated`.
- **Data:** `data/labels/dev_all.csv` is `dev.csv` followed by `dev_2.csv`: 223 labelled pairs, 9 wrong, 78 instances, no instance in both. Every stage was replayed on it with a model cap of $0 (886 cached ledger entries, $0.00): stages 1-2 `runs/20261218T115925Z-e50dc0`, stage 3 `runs/20261218T120222Z-0014b3`, stage 5 `runs/20261218T120227Z-b1f2fc`, B1 `runs/20261218T120403Z-8c502f`.
- **Replays agree with the committed runs:** both judges are identical on all 223 pairs. Stages 1-2 differ by at most 8.9e-16, in two logarithms: `log1p` differs in the last bit between the Linux machines and this Windows laptop. In stage 3 signals A and C are identical on every pair, also on the 6 old dev pairs with a replaced voter (the extra vote changed no result, as expected in the pre-registration); signal B changed on 145 of 220 pairs. The new voters needed 8 container runs (161 s) on the laptop.
- **django-15732 stays without stage 3 evidence** (D-050). The replay cannot send the call that failed twice, so it records "call not sent". Such a record is a gap only where the committed run named under `replayed_runs` already has the pair without a result; any other call that was never sent still stops scoring. Its 3 pairs, all labelled correct, are left out of every fit (220 pairs) and scored by the rule in the stage 3 variants (share of wrong 9/223 = 0.040); `stages12`, B1 and the cascade score them normally.
- **Fit** `runs/20261218T123304Z-4e48eb` (`config/combiner_all.yaml`). `judge_cal`'s slope on the judge's log-odds is 1.43 per sd (folds 1.20 to 2.49). Every run of the refit except the fold seeds is marked `-dirty`: the four replays (`a93a8c5`), the fit (`0ebbaa0`), the three dev evals, the router fit and the cascade eval (`bafd687`, so `config/router.yaml` records that too). Each started before its configs or the runs before it were committed; no file under `assay/` changed after those commits except `0ebbaa0`'s gap loading (review). Each run's `config.yaml` records its inputs.
- **Thresholds** `runs/20261218T125039Z-0fdc48`, by the unchanged rules, now in `config/router.yaml`: 79 of 223 pairs escalated, among them 8 of the 9 wrong ones (in M6 6 of 8 wrong ones were never escalated); $0.0060 per verdict against B1's $0.0152 (39.7%); `t_reject` 0.0744, `t_trust` 7.7e-6.
- **Dev figures** (development only, every interval too wide to conclude): B1 `runs/20261218T124704Z-eb9b53` PR-AUC 0.104; `stages12` `runs/20261218T124726Z-6fcceb` 0.437; `judge_cal` `runs/20261218T124901Z-5bfb77` 0.207; cascade `runs/20261218T125054Z-67f4d9` 0.234, with 3 `trust`, 192 `review`, 28 `reject` and no wrong patch trusted. On dev the cascade ranks below `stages12` alone, because the judge's score replaces a better stage 1-2 score on escalated pairs. Nothing is changed because of it: the rules were fixed before, and H3 compares the cascade with B1.
- **Fold seeds** `runs/20261218T124323Z-ff65bc` (`assay/eval/fold_seeds.py`), a check written after a first ad-hoc look at the same numbers; nothing is chosen from it. Out-of-fold PR-AUC of `stages12` on the 220 shared pairs, fitted on all 223 pairs and without django-15732's 3: seed 20261206 0.487 and 0.437, seeds 1 to 5 between 0.230 and 0.382 and between 0.206 and 0.466; means 0.331 and 0.347. Leaving out the 3 pairs has no direction (differences -0.089 to +0.213). The fold seed moves dev PR-AUC by about 0.25, and the pre-registered seed happens to give the highest of the six for the 223 pairs. Dev figures of a variant therefore differ by more than the H1 margin from fold chance alone. Test figures depend on the seed less, but not at all: the final model's penalty is chosen over seeded folds (10 or 3 across the six seeds) and the thresholds are fitted on out-of-fold dev scores. The pre-registered seed fixes both.
- **Independent review** (reviewer subagent, read-only): nothing blocking, no leakage, $0 spent, every figure it checked matches a committed run. Its corrections are in this entry (the runs marked `-dirty`; test figures do depend on the fold seed, through the penalty and the thresholds).
- **Open after the review:** the M5 ablation repeated on `dev_all` (pre-registration, 2026-12-16), with the count of pairs scored by the rule, has not run (`stages123`, `stages12_*`, `stage3`, `stages12_judge`). `load_gaps` merges `replayed_runs` over the stages of a verifier, so a recorded gap of one stage could excuse a call never sent in another (harmless today: only `diff` has one). `config/router.yaml` does not record the variant it was fitted for, so a change of `escalated` would use the wrong thresholds without notice. Tests to add: signal B with an unstable base result, `load_gaps` with `replayed_runs`, `fit_router` and `cascade()` reading `escalated`, fold seeds that change the scores; `tests/test_combine.py` should go back to `== set(REGISTRY)`.
- **Open:** sympy-13480 and sympy-13551 are not yet labelled again. When they are, their new rows replace the old ones in `dev_all.csv`, and the fit, the dev evals and the thresholds are run again by the same commands (no model calls).

## D-052 The M5 ablation on old and new dev
- As pre-registered (2026-12-16: "repeated on the larger dev set"): the stage 3 variants and `stages12_judge` scored on `data/labels/dev_all.csv` (223 pairs, 9 wrong) with the refit's models (`runs/20261218T123304Z-4e48eb`), compared with `stages12` (`runs/20261218T124726Z-6fcceb`) in `runs/20261218T132031Z-f3699f`. All replies replayed: 1983 cached ledger entries, $0.00. The evals ran on `e9b53c4` and the comparison on `38f54b0`, all clean.
- **Systems:** `stages123` `runs/20261218T130943Z-11cdd7`, `stages12_change` `runs/20261218T131211Z-458055`, `stages12_consensus` `runs/20261218T131341Z-256274`, `stages12_issue` `runs/20261218T131538Z-c97875`, `stage3` `runs/20261218T131730Z-893ca4`, `stages12_judge` `runs/20261218T131820Z-422197`.
- **Pairs scored by the rule:** 3 in every stage 3 variant (django-15732, D-050), 0 in `stages12` and `stages12_judge`.

  | system | PR-AUC | difference from stages 1-2 | recall at 10% false alarms (95%) | model dollars per verdict (95%) |
  |---|---|---|---|---|
  | Stages 1-2 | 0.437 | | 0.778 [0.397, 1.000] | 0 |
  | **Stages 1-3 (primary)** | 0.379 [0.037, 1.000] | -0.058 [-0.260, +0.049] | 0.556 [0.143, 1.000] | 0.068 [0.062, 0.073] |
  | + A, change | 0.424 [0.123, 0.853] | -0.013 [-0.143, +0.131] | 0.556 [0.143, 1.000] | 0.034 [0.031, 0.036] |
  | + B, consensus | 0.421 [0.109, 0.875] | -0.016 [-0.092, +0.050] | 0.667 [0.267, 1.000] | 0.068 [0.062, 0.073] |
  | + C, issue checks | 0.391 [0.086, 0.838] | -0.046 [-0.141, +0.022] | 0.556 [0.167, 1.000] | 0.034 [0.031, 0.038] |
  | Stage 3 alone | 0.029 [0.011, 0.063] | -0.408 [-0.859, -0.103] | 0.000 | 0.068 [0.062, 0.073] |
  | + judge (`stages12_judge`) | 0.435 [0.091, 0.779] | -0.002 [-0.244, +0.132] | 0.667 [0.167, 1.000] | 0.015 [0.014, 0.017] |

  Intervals 98.33% for the primary system's PR-AUC and its difference, 95% elsewhere (ablations are exploratory).
- **Reading on dev:** the H2 rule applied to dev reads "refuted" (the upper bound +0.049 is below the margin of 0.05); on the 149 old dev pairs it read "inconclusive" (D-039). Development only: H2 is decided on the test run. No stage 3 variant improves on stages 1-2 by its point estimate. Stage 3 alone ranks wrong patches below correct ones (ROC-AUC 0.275 [0.168, 0.411], PR-AUC under the share of wrong pairs, 0.040). On old dev it was near chance (PR-AUC 0.044, D-039); what changed it (signal B's rule, the new data or the refit's choice of penalty, 300 in every fold) is not known, and was not looked into further, to keep the test run free of choices made on it.
- **Nothing changes:** the primary systems and their rules stay as pre-registered.
- **Code** (`38f54b0`): `assay.eval.compare` takes its settings and labels from the baseline eval instead of `config/eval_dev.yaml`, so this comparison records `dev_all.csv`. Earlier baselines have the same settings, so earlier comparisons are unchanged.

## D-053 Hardening after the review of the refit
- The items of D-051's "Open after the review", except the ablation (D-052), are fixed in `6d87991`:
  - **Gaps per stage:** `load_gaps` applies each stage's `replayed_runs` to that stage's evidence run only, so a gap recorded for one stage no longer excuses a call never sent in another. No verifier's gaps change: only stage 3 has a replayed run.
  - **The router names its variant:** `fit_router` reads the escalated variant from its eval run's own config and writes it as `escalated`; `load_router` refuses thresholds fitted for another variant than `config/verifier_stages.yaml` escalates to. A router without the field is M6's, fitted for `stages12_judge`.
  - **Tests:** signal B with an unstable base result keeps every vote (it already did; now tested); gaps per stage; the router's variant and `cascade()` loading it; `fit_router` reading `escalated` and M6's key; the registry check back to equality. The fold-seed test was only renamed for what it checks: no test shows that seeds change the scores, because on data small enough for a test that is not guaranteed. This item is dropped, not done (corrected in D-054).
- **Router refitted** for the new field: `runs/20261218T132604Z-bcd71a`, clean commit `6d87991`. Thresholds identical to `runs/20261218T125039Z-0fdc48` (same rule on the same eval runs); `config/router.yaml` now records `escalated: judge_cal` and no longer a `-dirty` commit.

## D-054 The review of the hardening
- Independent reviewer subagent, read-only, on `d31cca1..22594d8`: nothing blocking. It confirmed that gaps per stage change no verifier's gaps (rebuilt and compared for every variant), that M6's configs and routers still load through the defaults, and that the refitted router reproduces the thresholds from a clean commit.
- **Fixed** (`ea1f1e0`): `fit_router`'s summary wrote `escalated` twice, so the count of escalated pairs overwrote the variant in `runs/20261218T132604Z-bcd71a/summary.json`; the count is now `escalated_pairs` (older summaries keep the old key). The signal B test with an unstable base now makes base print, under one seed, the same result as three voters, so it fails if those votes are dropped. A router without `escalated` loading as M6's `stages12_judge` is now tested. The stale docstring of `fit_router` is updated. D-053 overstated that the fold-seed test item was done; corrected there.
- **Router refitted** for the summary: `runs/20261218T150940Z-dbc8dd`, clean commit `ea1f1e0`, the same thresholds and variant as `runs/20261218T132604Z-bcd71a`; now in `config/router.yaml`.

## D-055 The sympy relabelling and the refit after it
- Date: 2026-12-18. Pre-registered in D-043/D-044 and D-051: sympy-13480 and sympy-13551 labelled again on a machine doing nothing else, then the refit by the same commands.
- Run `runs/20261218T155518Z-3188f5`: EC2 c5.4xlarge (Spot, us-east-1), one container at a time, commit `d5dacb1`, `config/labels_relabel.yaml`. 18 container runs, no infrastructure error, the same 3 candidates per instance as before (147 and 59 plausible, 53 and 55 distinct, as in M2). The machine shut itself down; about 2.2 hours.
- Result: **all 6 labels stay 0.** sympy-13551's gold run on the extended tests now finished (about 1,440 s per run), so it is judged on the extended tests (`e_mode: extended`, before `official`). sympy-13480's gold extended run timed out at 900 s again, alone on the machine, and keeps the official tests. Our official runs agree with SWE-bench for all 6.
- The 6 rows replace the old ones in `data/labels/dev_all.csv` (`8c61d62`); `dev.csv` keeps the M2 rows. The labelled pairs and labels of `dev_all.csv` are identical before and after (223 pairs, checked with `run.labelled_rows`).
- **The refit is unchanged.** The combiner, the evals, the router, the cascade and the ablation read only the label column, never `e_mode` or `seconds`. The first refit command, `fit_combiner config/combiner_all.yaml`, was run again: `runs/20261218T181821Z-0333f5` has `models.json` byte-identical to `runs/20261218T123304Z-4e48eb` and the same coefficients. The later steps read only those models and the labels, so they were not run again; `config/verifier_stages.yaml` and `config/router.yaml` keep pointing at the committed runs, and every dev figure of D-051 and D-052 stands.

## D-056 The labelling job for the held-out set
- `assay/data/held_out_labels.py` labels the M7 held-out set: the old list (55 instances) and the new one after the cut (58), by the dev label settings (`config/labels_held_out.yaml`; K = 3, same seed, rule, extended tests, time limits, 4 GB for matplotlib). It refuses `instances` or `n_instances`: no held-out instance may be left out. It is the only file added to the readers allowed by `tests/test_leakage.py`, next to `assay/eval/final.py` and `assay/data/split.py`.
- **Blind**, as the pre-registration asks (2026-12-16): it runs the dev labelling code with `blind=True`, so its summary counts pairs per status only (`labelled`, not `labelled:0` and `labelled:1`) and leaves out the count of disagreements with the official result, which would tell how many are wrong. The label table `data/labels/held_out.csv` is for the M7 run only and is not to be opened before it; commits that add it must not show its diff.
- The dev labelling job is unchanged apart from moving into `pilot.label`; its summary key `dev_with_plausible` is now `with_plausible` (nothing read it).
- **One container at a time** (`workers: 1`), on a machine doing nothing else, as D-026 suggests: the human's choice after the review. It must hold from the first run on, because the cache keeps timed-out runs, so a gold timeout under load would fix an instance to the official files for good. The code cannot run only gold one at a time, so the whole job is serial and slow. The relabelling showed that even then sympy-13480's gold ran past 900 s (D-055): one at a time removes load as a cause, not the machine's speed.
- Not run: it needs the paid steps (machines), approved separately.
- **Independent review** (reviewer subagent, read-only, blind to held-out labels; none existed): nothing blocking. It confirmed the 113 ids (the old list in order, then django 21, sphinx 9, matplotlib 7, scikit-learn 7, astropy 7, xarray 7), the dev settings and draw, and that nothing printed or summarised reveals labels. Fixed after it:
  - The leakage scan also looks for the job's reader and label table (`held_out_ids`, `held_out_labels`, `held_out.csv`); only the job, the M7 run, its test and its config may name them.
  - Tests that the job always labels blind, that a blind summary has no disagreement count, and that the ids are the old list followed by the first new ids per repository; the test that only restated the allowed files is gone.
  - The summary lists eligible instances without a plausible candidate (`without_plausible`): they are counted, not labelled and not replaced.
  - `.gitattributes` marks `*held_out*.csv` as `-diff`, so `git diff`, `show` and `log -p` never print a held-out label table.
  - The dev labelling job refuses the output name `held_out`.
  - The relabel config says that its rows go into `dev_all.csv` by hand.

## D-057 The final run and its calibration
- Date: 2026-12-18. Before any test label or test stage result exists.
- Calibration: **Platt**, the human's choice (isotonic was the alternative; with 9 wrong pairs in dev it would overfit). The models already are Platt scaling: every combiner is an L2 logistic regression fitted on dev, and `judge_cal` recalibrates the judge's log-odds with one slope and one intercept. So no further calibration step is added; B1 stays uncalibrated, as pre-registered.
- `assay/eval/final.py` (config `config/final.yaml`): the single M7 run. It refuses uncommitted changes and any earlier final run (a run whose config has `m7_final: true`). It scores b0, b1, the cascade and every ablation on the held-out labels, each from the committed test stage runs that `config/verifier_test.yaml` will name (written once those runs exist; same models and router as dev). Scoring replays at `max_usd 0`, so the run itself pays for no model call.
- Comparisons: against b0 (stages12, which decides H1; stage 1, 2, 3 alone), against stages12 (stages123, which decides H2; each stage-3 signal), against b1 (the cascade, which decides H3; judge_cal, stage 5, stages12_judge). The rule of `assay/eval/bootstrap.py` decides; `summary.json` holds `h1`, `h2`, `h3`.
- `compare.py`'s table is now a function shared with the final run; the dev command is unchanged. Eval reports name their split.

## D-058 Stage configs for the held-out set
- Date: 2026-12-18. Before any test label or test stage result exists.
- **The stage runs never open the held-out label table.** The blind labelling job also writes `data/labels/held_out_pairs.csv`: instance, repository, submitter and status of every pair, with no label column (`pilot.write_pairs`). `stage_run`, `judge_run` and `write_probes` read pairs through `run.pair_rows`, which never reads a label, on dev and test alike.
- **Same settings as the dev runs the models were fitted on:** `config/stages_test.yaml`, `diff_test.yaml`, `judge_stage5_test.yaml` and `judge_b1_test.yaml` are their dev twins (`*_dev_all.yaml`, `judge_*_all.yaml`) with three changes only: the pair list, stage 5's evidence from the test stage runs, and `max_usd`. `tests/test_final.py` fails on any other difference.
- **Money:** dev cost per pair was about $0.03-0.05 for stage 3 and $0.012 for each judge (ledger, runs of 2026-12-16 and 2026-12-17). For about 320 test pairs that is roughly $21; $19.23 of the $50 total is spent, so about $31 is left. `max_usd: 5.0` is the per-run limit of `config/budget.yaml` (not raised): a run that reaches it records "call not sent", and the same config is run again, replaying the saved replies, until no call is left unsent. Only a run without unsent calls can be an evidence run (`pairs_without_evidence`).
- Containers: as many as the machine fits, measured as for the dev stage runs (`workers_for`), so stage 2's timeouts behave as in the runs the models learned from. Only the labelling runs one container at a time (D-056).
- `config/verifier_test.yaml` is written once the test stage runs exist; it names them as evidence runs and keeps the dev models and router.

## D-059 The review of the final run and the test stage configs
- Date: 2026-12-18. Independent reviewer subagent on `m7-final` (D-057, D-058). Nothing blocked merging; one finding blocked the run itself, three should be fixed. All four are taken in:
  - **A crash must not use up the test split** (blocking). `final.py` built its run, with the `m7_final` marker, before scoring; a wrong config or an unfinished evidence run would have crashed after writing test labels and refused every later attempt. Now every system scores every pair from the pair list first (`run.predict_all`, no label read), then the labels are read, checked to list the same pairs, and only then is the run made (`run.write_eval`). A test makes one system fail: no run is left and no label is read.
  - **The runs behind the scores must be committed.** `git_sha` leaves `runs/` out of its check, so `final.py` also refuses when the combiner run, the router's run, an evidence run or a replayed run is untracked or changed (`final.evidence`, `final.uncommitted`).
  - **Labels after predictions everywhere.** `run_eval` read the labels before predicting (kept in memory only, never seen by a verifier). It now predicts from `pair_rows` first and reads labels afterwards, for dev evals as well.
  - **The pair list depends on the code version.** Only code with D-058 writes `held_out_pairs.csv`, and writing it later would mean opening the label table. The held-out labelling machine must run a bundle of `m7-final` or later; this is in STATUS for the launch.
- Minor findings, taken in afterwards:
  - The final summary has the sample size (instances, pairs, wrong) next to the decisions.
  - Platt is in the pre-registration's deviations log (2026-12-18), not only in D-057.
  - Tests: H2's decision is checked; every system is a registered verifier with a fitted model; `config/final.yaml` keeps the metric settings of `config/eval_dev_all.yaml`.
  - The run-once guard reads an empty `config.yaml` as no final run. It still sees this machine's `runs/` only: kept, with a `shortcut:` comment, because the final run happens on the laptop after every run is synced.
  - Stages 1-2 rescore from the container cache: a container run missing from it stops the final run after scoring, before the run exists and before any label is read (`final.container_misses`). Copy `runs/cache` from the machines first.

## D-060 The M7 run tests H1 only
- Date: 2026-12-19, while the held-out labelling was running and before any test label or test stage result was seen. The human's decision: "H1 only, drop stage 3".
- **Why:** AWS showed $11.82 of credits left (`aws freetier get-account-plan-state`, possibly without the last day's charges), on a paid plan that charges the card once they are used up. `config/budget.yaml` is a cap on model spending, not money available; model calls on Bedrock and machines are on the same AWS bill. Estimates for what was left: labelling $4, stages 1-2 $4, both judges $9-10, stage 3 $11-17.
- **Dropped on the test set:** stage 3 (H2), and B1, stage 5 and the cascade (H3). No model call is needed for M7 any more. H2 and H3 are reported as not tested, with their dev readings (D-052, `docs/RESULTS.md`).
- **Kept:** H1 exactly as pre-registered, with its 98.33% interval; stage 1 and stage 2 alone as ablations. Both come from the same stage 1-2 run, so they cost nothing more.
- **Chance of a clear H1** at this size (`runs/20261217T180507Z-ce44a7`, 101 instances, across its three rates of wrong patches): "supported" in 36-46% of simulated test sets if stages 1-2 have a ROC-AUC of 0.7, 68-83% at 0.8, 95-99% at 0.9. These accuracies are assumptions.
- **Code:** `final.py` scores b0, stages12, stage1 and stage2, and writes `not tested` for H2 and H3. Verifiers, models, the router and `diff_test.yaml`, `judge_*_test.yaml` stay in the repository, unused by M7.
- **A cost mistake:** the labelling runs one container (2 CPUs) on a 16-CPU `c5.4xlarge` at about $0.25 an hour; a `c5.xlarge` costs about $0.075. It was not switched midway, to keep one kind of machine for all held-out labels (timeouts depend on the host, D-021).

## D-061 The held-out stage run filled its disk: a rerun of what was lost
- Date: 2026-12-21. No test label has been seen; only the stage run's own counts and logs were read.
- **What happened:** the stage 1-2 run (`runs/20261220T113148Z-803e27`, EC2 Spot `c5.4xlarge`, 150 GB disk, 7 containers) kept every Docker image, because `config/stages_test.yaml` lacked `remove_images`. From 23:51 UTC on 2026-12-20 the disk was full. 80 of 293 pairs got no evidence (failed pulls, containers that exited 125, cache writes that failed); 10 instances have no pair with evidence. The run then hung from 01:08 UTC until the machine's 24-hour timer stopped it at 11:31 UTC: about 10 hours of machine time wasted.
- **Tainted container runs:** 11 cached runs ended with exit 0 but have `No space left on device` in their logs; such a run can show test failures the patch did not cause. Every cached run that ended after the first tainted run started (23:51 UTC) is dropped: 97 of 527. The 430 that ended earlier are kept, because the disk was not full while they ran. This is decided from file times and logs alone, without labels.
- **Rerun:** the same config with `remove_images: true`, which only frees disk (the test for config twins ignores it). Starting from the 430 kept runs, all 293 pairs run again, so those 430 are cache hits and the rest runs anew. The rerun is a new run, and `config/verifier_test.yaml` names it as the evidence run; the first run stays committed as a record. This is the plan's "rerun once for pairs with no evidence", widened to the tainted runs. Pairs still without evidence afterwards are scored by rule (D-043).
- **Cost:** AWS credits reached $0.00, so the rerun is charged to the card (the human's OK, about $1-2). The machine gets an 8-hour timer.

## D-062 Assay is renamed falsegreen

- Date: 2026-12-24. The package `assay/` became `falsegreen/`, and docs and commands now say falsegreen. Entries above, `docs/PREREGISTRATION.md`, `prompts/` and `runs/` keep the old name as written. Sandbox markers (`ASSAY_*`), `HARNESS_VERSION = "assay-sandbox-2"`, the temp file names in sandbox scripts, the container prefix `assay-` and the User-Agent stay unchanged, because they are part of cache keys or recorded outputs; no number or run changes.

## D-063 The public repository holds the project, not the working files

- Date: 2026-12-24. Before the repository is made public, the assistant's working files (CLAUDE.md, `.claude/`, HOW_TO_USE.md, `prompts/`, docs/STATUS.md, docs/ROADMAP.md) leave the repository; entries above that cite them keep their wording, and the rules they held are in CONTRIBUTING.md under the same numbers. The explainer video and its Remotion project are removed too; the README keeps the animated hero (docs/img/hero.svg), still built from the committed runs by `python -m falsegreen.explainer`.
