# Commands from CLAUDE.md. Web checks run only when web/package.json exists.
PY := .venv/bin/python
HAS_WEB := $(wildcard web/package.json)

.PHONY: setup data fixture test evals record freshness dev mcp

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
	$(PY) -m pytest -q --cov --cov-report=term
	$(PY) -m ruff check .
	$(PY) -m mypy
	$(PY) -m scripts.check_secrets
ifneq ($(HAS_WEB),)
	cd web && npx vitest run && npx tsc --noEmit && npm run build
else
	@echo "web/ not built yet (step 7): skipping vitest and tsc"
endif
	$(PY) -m scripts.check_freshness

evals:
	$(PY) -m scripts.run_evals

record:
	$(PY) -m scripts.record_llm_outputs

freshness:
	$(PY) -m scripts.check_freshness

# API on :8000 and web on :5173; Ctrl-C stops both.
dev:
	@trap 'kill 0' INT TERM; \
	$(PY) -m uvicorn app.api.main:create_app --factory --reload --port 8000 & \
	(cd web && npx vite --port 5173) & \
	wait

# MCP server on stdio. Role from MCP_ROLE (analyst|reviewer|stakeholder).
mcp:
	$(PY) -m app.mcp_server.server
