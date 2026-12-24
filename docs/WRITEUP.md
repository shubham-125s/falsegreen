# Blog post outline and resume bullets

Every number below is in `docs/RESULTS.md` with its run; `make reproduce` rebuilds the tables.

## Blog post outline: "Tests pass, patch wrong: measuring a verifier honestly"

1. **The problem.** AI agents' patches can pass the benchmark's tests and still be wrong. On our test split, 10 of 293 test-passing patches were wrong by extended tests (`runs/20261224T063428Z-40bb20`). "Tests pass" cannot rank them at all: it gives every patch the same score.
2. **The setup.** SWE-bench Verified, leaderboard patches, labels from extended tests run twice each. Pre-registered hypotheses, a frozen test split used once, a budget guard on every model call, and a deviations log written before each result it could affect.
3. **What worked.** Running the repository's own existing test suite on base and patch (stage 2) and combining it with diff features: PR-AUC 0.333 against 0.034, +0.298 [+0.025, +0.817] at 98.33%. H1 supported. Demo: one wrong sympy patch ranked first of 293 (`uv run python -m falsegreen.demo`).
4. **What did not.** Model-written probes (stage 3) gave no reliable gain on dev; a cascade with an LLM judge saved 60% of the judge's model cost but could not be told apart from it, and both were weak. Hidden instructions changed probe-writing output in 2 of 17 attacks.
5. **The caveats, plainly.** 10 wrong patches, 7 of them in sympy; the interval is wide; part of stage 2's signal is built into how labels are made; 86 of 283 correct patches also break a test.
6. **Lessons on doing it honestly.** Why the test split was run once; how a full disk nearly corrupted the evidence and how it was caught (D-061); why the result is reported with its interval, not its point estimate.

## Resume bullets

- Built falsegreen, a verifier for AI-written code patches that pass their tests but are wrong; on a pre-registered, single-use test split of SWE-bench Verified (293 patches, 104 issues, 10 repositories) it raised PR-AUC from 0.034 ("tests pass") to 0.333, a gain of +0.298 (98.33% CI +0.025 to +0.817).
- Designed the evaluation for honesty: pre-registered hypotheses and margins, a frozen test split used exactly once, labels from extended tests on external ground truth, instance-level bootstrap intervals, and an automated check that every reported number appears in a committed run.
- Ran untrusted patches and their test suites in hardened Docker sandboxes (no network, dropped capabilities, resource limits) on EC2 Spot machines, with cached, resumable jobs; caught and reran a disk-full failure before any test label was seen.
- Evaluated LLM-based stages (model-written probes, an LLM judge, a cost-aware cascade) under a $50 hard budget guard ($19.23 spent) and reported their negative or inconclusive dev results.
