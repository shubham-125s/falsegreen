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
