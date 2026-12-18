.PHONY: setup lint format test check clean

PYTHON ?= python3
VENV := .venv
BIN := $(VENV)/bin

setup:  ## Create the virtual env, install the package and dev tools, install git hooks
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install --upgrade pip
	$(BIN)/pip install -e ".[dev]"
	$(BIN)/pre-commit install

lint:  ## Check style and common bugs
	$(BIN)/ruff check .
	$(BIN)/ruff format --check .

format:  ## Fix style
	$(BIN)/ruff check --fix .
	$(BIN)/ruff format .

test:  ## Run the tests
	$(BIN)/pytest

check: lint test  ## Everything CI runs, locally
	$(BIN)/pre-commit run --all-files

clean:  ## Remove caches
	rm -rf .pytest_cache .ruff_cache build dist
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
