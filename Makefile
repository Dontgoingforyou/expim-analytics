PYTHON ?= python3

.PHONY: venv install test lint format run

venv:
	$(PYTHON) -m venv .venv

install: venv
	.venv/bin/pip install -e ".[dev]"

test:
	.venv/bin/pytest

lint:
	.venv/bin/ruff check .
	.venv/bin/ruff format --check .

format:
	.venv/bin/ruff format .
	.venv/bin/ruff check --fix .

run:
	.venv/bin/python -m app.main
