.PHONY: test lint fmt

test:
	uv run pytest -n auto

lint:
	uv run ruff check .
	uv run ruff format --check .

fmt:
	uv run ruff format .
	uv run ruff check --fix .

.PHONY: e2e pictures docs bump

# The whole of Lend with containers, on networks of their own. Needs podman or docker.
e2e:
	uv run tests/e2e/run.py

pictures:
	uv run --with pillow scripts/screens.py
	uv run scripts/diagrams.py
	uv run --with pillow scripts/social.py

docs:
	cd site && npm ci && npm run dev

# make bump VERSION=0.2.0: the same version in every file that holds one
bump:
	uv run python scripts/release.py bump $(VERSION)
