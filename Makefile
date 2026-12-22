.PHONY: test lint fmt

test:
	uv run pytest -n auto

lint:
	uv run ruff check .
	uv run ruff format --check .

fmt:
	uv run ruff format .
	uv run ruff check --fix .
