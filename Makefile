.PHONY: setup lint test eval report reproduce

setup:
	uv sync
	uv run pre-commit install

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy

test:
	uv run pytest

VERIFIER ?= b0

# run a registered verifier on the dev labels and write runs/<id>/report/
eval:
	uv run python -m falsegreen.eval.run --verifier $(VERIFIER)

# rebuild the report of an existing run: make report RUN=runs/<id>
report:
	uv run python -m falsegreen.eval.report $(RUN)

# rebuild the dev H1 table and the M7 test table from committed predictions and check them
reproduce:
	uv run python -m falsegreen.eval.reproduce
