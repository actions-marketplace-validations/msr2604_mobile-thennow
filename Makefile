PY ?= .venv/bin/python

.PHONY: setup check lint types test lock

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

lock:             ## renew what the GitHub Action installs, with checksums (needs uv and npm)
	uv pip compile pyproject.toml action-deps/build.in --generate-hashes --python-version 3.12 \
	    --python-platform x86_64-unknown-linux-gnu --no-header --no-annotate -q \
	    -o action-deps/requirements.txt
	cd action-deps && npm install --package-lock-only --silent
