# PEQH — run from WSL2 (the verified host). The repo itself lives on /mnt/d (9p, slow):
# the Python venv and frontend node_modules are therefore kept on ext4 ($HOME).
export PATH := $(HOME)/.local/bin:$(PATH)
export UV_PROJECT_ENVIRONMENT := $(HOME)/peqh-venv
export PYTHONPATH := backend

.PHONY: setup backend-setup frontend-setup test test-unit test-contract run frontend build

setup: backend-setup frontend-setup ## Full first-time setup (uv + venv + node_modules symlink)

backend-setup:
	uv sync --extra dev

frontend-setup:
	mkdir -p $(HOME)/peqh-ui-modules
	ln -sfn $(HOME)/peqh-ui-modules frontend/node_modules
	export NVM_DIR="$(HOME)/.nvm"; [ -s "$$NVM_DIR/nvm.sh" ] && . "$$NVM_DIR/nvm.sh"; npm install --prefix frontend --no-audit --no-fund

test:
	uv run pytest -q

test-unit:
	uv run pytest tests/unit tests/integration -q

test-contract:
	uv run pytest tests/contract -q

run:
	uv run python -m peqh.main

frontend:
	export NVM_DIR="$(HOME)/.nvm"; [ -s "$$NVM_DIR/nvm.sh" ] && . "$$NVM_DIR/nvm.sh"; npm run dev --prefix frontend

build:
	export NVM_DIR="$(HOME)/.nvm"; [ -s "$$NVM_DIR/nvm.sh" ] && . "$$NVM_DIR/nvm.sh"; npm run build --prefix frontend
