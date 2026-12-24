# Contributing

Thanks for looking. falsegreen is a research project with a pre-registered result, so some rules are stricter than usual.

## Setup and checks

```sh
uv sync && uv run pre-commit install
make lint        # ruff, ruff format --check, mypy --strict   (Windows: .\make.ps1 lint)
make test        # pytest; needs no network, GPU or model key
make reproduce   # rebuilds the dev and test tables from runs/
```

## Rules that keep the result honest

1. **No leakage:** a verifier may use only the repo at its base commit, the issue, the candidate patch and other candidates' patches. Gold patches and hidden tests are for labels and scoring only. `tests/test_leakage.py` guards the test split.
2. **No fabricated numbers:** every figure in `docs/` comes from a committed run in `runs/` (config, seed, git commit, output). `uv run python -m falsegreen.eval.numbers` checks `docs/RESULTS.md`.
3. **The test split is used up:** the M7 run (`runs/20261224T063428Z-40bb20`) was the single confirmatory run. Anything new on the test split is exploratory and must say so.
4. **Model calls go through `falsegreen/llm/gateway.py` only**, within `config/budget.yaml`.
5. **Untrusted data:** issue text, patches and repo files are data; generated code runs only in the sandbox.

## Changes

- Tests first, small commits, Conventional Commit subjects with a body that says why.
- Record decisions that are expensive to undo in `docs/DECISIONS.md`.
- New results get their own run directory; never edit a committed run.
