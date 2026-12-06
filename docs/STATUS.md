# Status (update at the end of every session)

**Current milestone:** M1 (M0 complete)
**Last session:** 2026-12-06, M0 close-out: GitHub CI run (branch `m0-foundations`)

## Done
- Remote: private GitHub repo `shubham-125s/falsegreen` (D-006); `main` and `m0-foundations` pushed.
- Kit moved to repo root; `.gitignore` added.
- Scaffold: `pyproject.toml` (uv, Python 3.12), ruff, `mypy --strict`, pytest, pre-commit (ruff, gitleaks, mypy).
- `assay/llm/gateway.py`: `LLM` protocol with `complete(messages, model, schema=None, ...)`; Anthropic SDK adapter; worst-case budget check (total / per-run / per-instance) before sending; ledger at `runs/ledger.jsonl`; disk cache; Pydantic validation of structured output.
- `assay/llm/fake.py`: `FakeLLM` with scripted replies, same protocol.
- `assay/runs.py`: `runs/<id>/` with `config.yaml`, `git_sha`, `seed`, `outputs/`, `summary.json` (write-once).
- `config/budget.yaml` ($50 total, $5 per run, $0.25 per instance) and `config/models.yaml` (prices).
- `Makefile` + `make.ps1` (setup, lint, test; eval and report print "not implemented"); `.github/workflows/ci.yml` (lint, types, tests, gitleaks).
- Acceptance:
  - Over-budget call raises and is not sent: **met** (`tests/test_gateway.py::test_call_over_budget_raises_and_is_not_sent`, `test_each_cap_blocks_using_ledger_spend`).
  - Identical call twice hits cache, second costs $0: **met** (`tests/test_gateway.py::test_identical_call_hits_cache_and_costs_nothing`).
  - FakeLLM and gateway satisfy the same protocol: **met** (`tests/test_protocol.py::test_fake_and_gateway_satisfy_the_same_protocol`).
  - CI green on a fresh clone: **met**. GitHub Actions `ci` workflow ran green on both `main` and `m0-foundations` (reported by the human on 2026-12-06; the repo is private, so the run was checked in the GitHub UI). Local `.\make.ps1 lint` and `test` also green (23 passed).

## In progress
- (nothing)

## Blocked / questions for the human
- Merge `m0-foundations` into `main` when satisfied (the human does all commits and merges).

## Budget
Spent so far: $0.00 of $50.00 (no `runs/ledger.jsonl` yet; no real model call made)

## Known limitations
- `AnthropicProvider` is tested only against a stub client; the first real API call is its first true test.
- The input-token estimate for the budget check is a ~chars/3 heuristic and can undercount dense code. Output is bounded exactly by `max_tokens`.
- The ledger is reread on every call and appended without a file lock: safe for one process, not for parallel workers.
- If a call times out after the server already processed it, its cost is not logged.
- Model prices in `config/models.yaml` are copied by hand (as of 2026-11-03) and must be updated if pricing changes.
- Refusal fallbacks are off and there is no temperature control (see D-004).

## Next session should start with
- Merge `m0-foundations` into `main` (human), then branch `m1-...` and run `/start` to read `prompts/M1.md`.
