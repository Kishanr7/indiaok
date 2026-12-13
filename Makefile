.PHONY: setup test run build
PYTHON ?= python
setup:
	$(PYTHON) -m pip install -e ".[dev]"
	npm ci
test:
	$(PYTHON) -m ruff check .
	$(PYTHON) -m pytest -q
	npm test
run:
	$(PYTHON) -m indiaok.run
build:
	npm run build
