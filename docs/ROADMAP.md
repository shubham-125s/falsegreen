# Roadmap

Each milestone is one or two Claude Code sessions. A milestone is done only when its gate passes and `STATUS.md` is updated. Do not start the next one early.

| # | Milestone | Gate (must be true to move on) |
|---|---|---|
| M0 | Foundations, budget guard, fake LLM, CI | CI green; gateway refuses calls past the budget in a test |
| M1 | Data, labels, splits, pre-registration | Labels built on a pilot of 10 instances; split frozen; PREREGISTRATION committed |
| M2 | Sandbox executor and result cache | Same (instance, patch) gives same result twice; cache hit on second run; egress test fails as expected |
| M3 | Baseline B0 ("tests pass") + eval harness | `make eval` outputs PR curve, calibration, cost for B0 on dev split |
| M4 | Verifier stages 1-2: static features + full-suite run | Beats B0 on dev, or the negative result is written down |
| M5 | Stage 3: differential testing (incl. cross-patch consensus) | Ablation on dev shows contribution of each signal |
| M6 | Stages 4-5 + cascade router + LLM-judge baseline B1 | Cost-vs-accuracy frontier on dev; router thresholds frozen |
| M7 | Calibration, ablations, single final run on test split | `docs/RESULTS.md` matches `runs/` exactly |
| M8 | Packaging: README, demo, write-up, resume bullets | Fresh clone reproduces dev table with one command |

## Scale ladder (do not skip rungs)
Pilot 10 instances, then 50, then 100-150 (stop where budget or disk allows). Report the final sample size and its confidence intervals; say when it is too small to conclude.

## Cut order if time or budget runs out
Drop first: M5 consensus variant, then the multi-model judge comparison, then mutation stage. Never drop: baselines, frozen test split, honest write-up.
