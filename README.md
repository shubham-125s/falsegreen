# falsegreen: catching AI patches that pass their tests but are wrong

![Animation, 20-second loop: 293 green squares, one per AI patch in the held-out test split, all passing their tests. 10 of them are wrong, yet 'tests pass' scores every one the same. A scan line stands for stages 1-2 (reading the diff, then running the repository's own tests in a sandbox). The squares then re-sort by P(wrong), and only after sorting do the 10 wrong patches turn red and get an X: 5 fall before the 10% false-alarm line and 5 are missed. The top-ranked patch, sympy__sympy-12489, breaks 54 tests that passed before.](docs/img/hero.svg)

A 38-second version with captions: [docs/media/falsegreen.mp4](docs/media/falsegreen.mp4). Both are built from one data file, regenerated from the committed runs by `uv run python -m falsegreen.explainer`.

A "false green" is a patch whose tests turn green although it does not fix the bug. falsegreen is a verifier that looks for them.

AI coding agents often submit patches that pass the benchmark's tests and are still wrong: the tests are weak, or the patch changes behaviour nobody tested.
falsegreen takes a repository, an issue and a candidate patch, and estimates the probability that the patch is wrong although its tests pass.
It is measured against an external ground truth: labels built from extended tests on SWE-bench Verified, never seen by the verifier.
Hypotheses and metrics were pre-registered (`docs/PREREGISTRATION.md`), and the held-out test split was run exactly once.
**Result: on the test split, running the repository's own existing test suite (stages 1-2) ranks wrong patches clearly better than "tests pass" (H1 supported), but with 10 wrong patches nobody can say by how much.**

## Headline result (test split, single run)

`runs/20261224T063428Z-40bb20`: 293 labelled patches from 104 instances in 10 Python repositories; **10 of them are wrong**. Intervals: bootstrap over instances, 2,000 resamples.

| system | PR-AUC | difference from B0 | ROC-AUC (95%) | recall at 10% false alarms (95%) |
|---|---|---|---|---|
| B0: "tests pass" means correct | 0.034 [0.007, 0.072] | | 0.500 | 0.000 |
| **Stages 1-2 (pre-registered primary)** | 0.333 [0.045, 0.837] | **+0.298 [+0.025, +0.817]** | 0.831 [0.679, 0.987] | 0.500 [0.125, 1.000] |
| Stage 1 alone (static features, ablation) | 0.086 [0.014, 0.266] | +0.052 [+0.002, +0.182] | 0.695 [0.429, 0.878] | 0.200 [0.000, 0.632] |
| Stage 2 alone (existing test suite, ablation) | 0.578 [0.117, 1.000] | +0.544 [+0.232, +0.895] | 0.956 [0.890, 0.998] | 0.900 [0.455, 1.000] |

![PR-AUC with 98.33% intervals: B0 0.034, stage 1 alone 0.086, stages 1-2 0.333, stage 2 alone 0.578](docs/img/pr_auc.svg)

![Ranking of the 293 test patches: B0 ties them all; stages 1-2 catch 5 of the 10 wrong patches at 10% false alarms, stage 2 alone 9](docs/img/ranking.svg)

PR-AUC intervals are 98.33% for the systems and for the primary difference, 95% for the exploratory ablation differences. H1 asked for a PR-AUC gain of at least 0.10 with a lower bound above 0: both hold. H2 (stage 3, model-written probes) and H3 (a cost-aware cascade against an LLM judge) were not tested on the test split, for cost (D-060); their dev readings are in `docs/RESULTS.md`. No model call is needed for stages 1-2.

## How it works

![falsegreen pipeline: the patch goes to stage 1 (static features of the diff) and stage 2 (the repository's own tests, sandboxed); a combiner turns both into P(wrong)](docs/img/pipeline.svg)

Stages 3 and 5 (model-written probes, an LLM judge) and the cascade were evaluated on dev only.

- **Stage 1** reads the diff only: files touched, checks removed, special cases added, files the issue does not mention.
- **Stage 2** runs every test file of the repository at the base commit twice, then with the patch, in a Docker sandbox with no network, dropped capabilities and resource limits. A test that passes on base and fails twice with the patch is a new failure.
- **Labels** (ground truth) come from the official fix's tests, extended with tests near the fix, run against each patch; gold data is used only for labels and scoring, never by a verifier (CLAUDE.md, rule 1).

## Quickstart (5 minutes, no Docker, no cloud, no model call)

```sh
git clone https://github.com/shubham-125s/falsegreen.git && cd falsegreen
uv sync                  # Python 3.12, installs pinned dependencies
make reproduce           # Windows: .\make.ps1 reproduce
```

`make reproduce` rebuilds the dev H1 table and the test table above from the committed predictions and labels in `runs/`: metrics, bootstrap intervals and comparisons, then checks every table line against the committed reports (about a minute). `uv run python -m falsegreen.demo` shows one real wrong-but-passing patch (sympy-12489 on test): "tests pass" gives every patch the same score, stages 1-2 rank it first of 293, with the tests it breaks. `make test` runs the test suite; `uv run python -m falsegreen.eval.numbers` checks every number in `docs/RESULTS.md` against the runs it cites.

## Full rerun (hours of machine time, costs money)

Every step is a committed, cached, resumable job; its run directory in `runs/` records config, seed and git commit.

1. `uv run python -m falsegreen.data.fetch`: the pinned SWE-bench Verified file into `data/raw/` (gitignored, checked byte for byte). Leaderboard patches are fetched on first use.
2. Labels: `uv run python -m falsegreen.data.pilot config/labels_dev.yaml` (and `labels_dev2.yaml`); the test split: `uv run python -m falsegreen.data.held_out_labels config/labels_held_out.yaml`. Each pair runs twice in Docker.
3. Stages 1-2: `uv run python -m falsegreen.eval.stage_run config/stages_dev_all.yaml` (dev) or `config/stages_test.yaml` (test).
4. Fit and score on dev: `uv run python -m falsegreen.eval.fit_combiner` (the fitted models in use: `runs/20261218T123304Z-4e48eb`, settings in its `config.yaml`), then `make eval VERIFIER=stages12`. The single test run, `uv run python -m falsegreen.eval.final`, refuses to run again: the test split is used once.

Measured machine time: the held-out stage 1-2 rerun executed 57,877.7 container seconds (`runs/20261221T180139Z-e015b9`); the new-dev stage run 45,296.0 (`runs/20261217T150514Z-4da1e5`). We used EC2 Spot `c5.4xlarge` machines (16 CPUs, 7 containers at once) at about $0.25-0.28 an hour, so a full held-out stage run is roughly 4 to 15 hours, a few dollars. Container images need disk: give a machine 150 GB and keep `remove_images: true` (D-061). Model calls (stage 3, judges, dev only) cost $19.23 in total (`runs/ledger.jsonl`), at assumed prices (D-033); stages 1-2 need none.

## Limitations

- **Scope:** Python only; SWE-bench Verified only; patches from its public leaderboard. 10 wrong patches in the test split, 7 of them from sympy, from 7 instances. Seven of the ten repositories have no wrong patch in the test sample.
- **The size of the gain is not known:** the 98.33% interval runs from +0.025 to +0.817.
- **Part of stage 2's signal is built into the labels:** labels come from tests near the fix, and stage 2 runs those tests' base versions too. On dev most of its catches also came from other tests; on test this split was not computed.
- **Labels are a lower bound on "wrong":** breakage outside the tests labels are built from is not seen.
- **False alarms:** 86 of 283 correct test patches also break an existing test; some because the fix changes what an old test expects, some from style tests.
- **Cost:** stage 2 takes 2198.671 container seconds per verdict on average on test [1831.493, 2611.759], because it runs the whole suite.

## What did not work

- **Stage 3, model-written probes (H2, dev only):** no reliable gain over stages 1-2 (PR-AUC +0.040, interval includes 0), and at equal regularisation strengths none. Many issue-only probes were wrong themselves.
- **The cascade (H3, dev only):** it saved model cost (40% of the judge's) but could not be told apart from the judge, and both were weak (PR-AUC 0.122 against 0.144).
- **Stage 1 adds noise to stage 2:** on test, stage 2 alone did better than stages 1-2 together (exploratory, chosen on test, so not a claim).
- **Infrastructure:** the first held-out stage run filled a 150 GB disk with container images and lost 80 pairs; it was rerun before any label was seen (D-061). Dev numbers depend on the fold seed (D-051).

## Repository map

`falsegreen/` (data, sandbox, stages, llm gateway, eval), `config/` (every experiment), `runs/` (immutable outputs, one per run), `docs/RESULTS.md` (all figures with their runs), `docs/PREREGISTRATION.md` (hypotheses and the dated deviations log), `docs/DECISIONS.md` (D-001 to D-061), `docs/THREAT_MODEL.md`, `docs/MODEL_CARD.md`.

License: MIT.
