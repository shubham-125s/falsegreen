# Pre-registration (fill in during M1, before any verifier result is seen; then only append)

## Research question
Can a cost-aware cascade verifier detect plausible-but-incorrect AI patches better than (B0) "tests pass" and (B1) a single LLM judge, at lower or equal cost per verdict?

## Definitions (finalize in M1 after reading the harness)
- **Plausible patch:** passes the benchmark's official validation.
- **Wrong (label = 1):** plausible but fails tests that pass under the gold patch (exact test set to be defined in M1).
- **Soft label (secondary):** plausible patch whose behavior diverges from the gold patch on differential tests.
- **Correct (label = 0):** plausible and passes the same extended tests.

## Data
- Source, instance selection rule, seed, dev/test split sizes, exclusion rules.

## Hypotheses
- H1: Stage 1-2 features beat B0 on dev.
- H2: Differential signals add measurable value over H1.
- H3: The cascade reaches B1-level accuracy at lower cost per verdict.
(Each with the metric and the margin that counts as support.)

## Metrics
Precision and recall for label 1 at a fixed false-alarm rate; PR-AUC; calibration (ECE, reliability curve); dollars and seconds per verdict; bootstrap 95% CIs.

## Analysis rules
- Tune only on dev. Test split is run once in M7.
- Report all baselines and all negative results.
- Any deviation from this file is logged below with date and reason.

## Deviations log
- (none)
