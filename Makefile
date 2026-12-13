PY ?= .venv/bin/python

.PHONY: setup check lint types test

setup:            ## create the virtual environment and install with the dev tools
	python3 -m venv .venv
	$(PY) -m pip install -e ".[dev]"

check: lint types test   ## everything CI runs

lint:
	$(PY) -m ruff check src tests eval

types:
	$(PY) -m mypy

test:
	$(PY) -m pytest
