# PEQH repository instructions

You are working in the Puku Engineering Quality Hub (PEQH) repository.

## Hard rules

- Never commit secrets, API keys, tokens, or personal data. Evidence and runtime
  data live outside the repo (`~/.local/share/peqh` in WSL2).
- Never fabricate metrics, model results, or product capabilities. Unsupported
  capabilities return UNSUPPORTED with a reason.
- Paid model calls require explicit `confirm_spend: true` plus a budget ceiling.
- AI-generated analysis can never mark a finding `confirmed_defect` — only a
  human verifier can.

## Environment

- Verified host is WSL2 Ubuntu. The repo is on `/mnt/d` (9p, slow): the Python
  venv (`~/peqh-venv`) and `frontend/node_modules` symlink live on ext4.
- Backend: `make run` (serves built UI + API on http://localhost:8000).
- Tests: `make test` (unit + integration + live puku-cli contract probes).
- Frontend build: `make build` (needed after UI changes for port 8000).

## Layout

- `backend/peqh/` — FastAPI backend (domain, catalog, execution, services, storage, api)
- `frontend/` — React + TypeScript + Vite dashboard (13 pages)
- `audits/` — audit definitions (YAML single source of truth), presets, corpus
- `datasets/` — model tasks, retrieval ground truth, compaction scenarios
- `fixtures/` — plugin/skill/hooks/memory/security fixtures with expectations
- `docs/phase-0/` — architecture, data model, API design, roadmap, risks
