.PHONY: setup lint test eval report

setup:
	uv sync
	uv run pre-commit install

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy

test:
	uv run pytest

eval report:
	@echo "$@: not implemented"
