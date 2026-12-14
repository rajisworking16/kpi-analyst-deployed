# Commands from CLAUDE.md. Web checks run only once web/package.json exists (step 7).
PY := .venv/bin/python
HAS_WEB := $(wildcard web/package.json)

.PHONY: setup data fixture test evals dev mcp

setup:
	python3 -m venv .venv
	$(PY) -m pip install -q --upgrade pip
	$(PY) -m pip install -q -r requirements-dev.txt
ifneq ($(HAS_WEB),)
	cd web && npm install
endif

data:
	$(PY) -m scripts.load_data

fixture:
	$(PY) -m tests.fixtures.make_fixture

test:
	$(PY) -m pytest -q
	$(PY) -m ruff check .
ifneq ($(HAS_WEB),)
	cd web && npx vitest run && npx tsc --noEmit
else
	@echo "web/ not built yet (step 7): skipping vitest and tsc"
endif

evals:
	$(PY) -m scripts.run_evals

dev:
	@echo "API and web arrive in steps 5 and 7"

mcp:
	@echo "MCP server arrives in step 8"
