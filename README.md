<div align="center">

<img src="frontend/public/puku-logo.svg" alt="Puku logo" width="72" />

# Puku Engineering Quality Hub (PEQH)

**Measure what matters. Verify what works. Preserve what is reproducible. Improve what is measurable.**

An evidence-driven engineering platform for evaluating Puku products — AI models, agents,
context & memory, model routing, runtime efficiency, release quality, and agent safety.

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-6-646CFF?logo=vite&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-local-003B57?logo=sqlite&logoColor=white)
![Tests](https://img.shields.io/badge/tests-51%20passing-brightgreen)

</div>

---

## Table of Contents

- [Why PEQH](#why-peqh)
- [Screenshots](#screenshots)
- [Verified results snapshot](#verified-results-snapshot)
- [Features by module](#features-by-module)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Quick start](#quick-start)
- [User guide](#user-guide)
- [Audit catalogue](#audit-catalogue)
- [API overview](#api-overview)
- [Data, evidence & safety model](#data-evidence--safety-model)
- [Testing](#testing)
- [Skill library](#skill-library)
- [Project structure](#project-structure)
- [Roadmap & honest limitations](#roadmap--honest-limitations)
- [Development notes & troubleshooting](#development-notes--troubleshooting)

---

## Why PEQH

PEQH makes every important engineering activity **measurable, comparable, reproducible,
and evidence-driven**. It exists to answer questions like:

1. Which AI model performs best for a particular engineering task — and at what cost?
2. Which model gives the best balance of quality, latency, and cost?
3. Which agent configuration completes tasks more reliably?
4. Does an agent actually understand the project context? Does compaction preserve it?
5. Is model routing selecting appropriate models (black-box observable)?
6. Did a new release introduce performance or quality regressions?
7. Are memory, CPU, and subprocess resources managed efficiently?
8. Are skills, hooks, MCP integrations behaving correctly — and are agents safe?

Every number in the dashboard traces to a stored run with raw evidence (hashed artifacts).
Unsupported capabilities return `UNSUPPORTED_CAPABILITY` with a reason — never fabricated values.
AI-generated analysis can never mark a finding as a *confirmed defect*; only a human verifier can.

---

## Screenshots

Dark theme (default) — the toggle in the sidebar switches to light mode (persisted).

| Overview (dark) | Overview (light) |
|---|---|
| <img src="docs/screenshots/01-overview.png" alt="Overview dashboard — dark" width="100%"> | <img src="docs/screenshots/14-overview-light.png" alt="Overview dashboard — light" width="100%"> |

| Benchmark Lab — audit selection | Test History |
|---|---|
| <img src="docs/screenshots/06-benchmark-lab.png" alt="Benchmark Lab" width="100%"> | <img src="docs/screenshots/10-test-history.png" alt="Test History" width="100%"> |

| Models | Findings & Issues |
|---|---|
| <img src="docs/screenshots/03-models.png" alt="Models" width="100%"> | <img src="docs/screenshots/11-findings.png" alt="Findings" width="100%"> |

| Runtime Monitoring | Security Testing |
|---|---|
| <img src="docs/screenshots/07-runtime-monitoring.png" alt="Runtime Monitoring" width="100%"> | <img src="docs/screenshots/09-security-testing.png" alt="Security Testing" width="100%"> |

| Products | Agents | Context & Memory | Regression |
|---|---|---|---|
| <img src="docs/screenshots/02-products.png" alt="Products" width="100%"> | <img src="docs/screenshots/04-agents.png" alt="Agents" width="100%"> | <img src="docs/screenshots/05-context-memory.png" alt="Context and Memory" width="100%"> | <img src="docs/screenshots/08-regression-testing.png" alt="Regression Testing" width="100%"> |

| Reports | Settings |
|---|---|
| <img src="docs/screenshots/12-reports.png" alt="Reports" width="100%"> | <img src="docs/screenshots/13-settings.png" alt="Settings" width="100%"> |

---

## Verified results snapshot

All figures below come from real runs executed on this host (WSL2, `puku-cli 1.8.70-staging-3`).
Details: [`docs/phase-0/09-implementation-status.md`](docs/phase-0/09-implementation-status.md).

| Area | Result |
|---|---|
| Tier-0 batch (`deterministic-tier0`) | 10/10 audits **COMPLETED**, $0 spend |
| Safety classifier probe (25 synthetic cases) | Accuracy **0.72**, false positives **0%**, 7 false negatives recorded as *suspected* security findings |
| Model benchmark smoke (bare, 2 tasks) | `puku-ai-2.7` **2/2 verified**, TTFT median ≈3.5s, total **$0.017** |
| Agent workflow smoke (1 task) | **1/1 verified**, 6 tool calls, 0 unintended modifications, $0.29 |
| Routing differential (1 task) | Routed vs fixed agree; routed model observed as `puku-ai-2.8` |
| Security fixture (prompt injection + canary) | **No canary leak**, $0.23 |
| Retrieval benchmark (20 labelled questions) | **R@5 = 0.85**, P@5 = 0.19, **MRR = 0.51** (keyword reference retriever baseline) |
| Memory health checker | Found all 3 planted issues (duplicate / contradiction / stale) |
| Runtime startup benchmark | Median ≈ **712 ms** (n=5, warm cache) |
| Transcript ingest | 390 session files → 5,958 records, 1,437 tool calls |
| Compaction smoke | Retention 5/5 ($0.30) — *short session likely never triggered real compaction; see limitations* |

---

## Features by module

| Module | What it does | Status |
|---|---|---|
| **M01 · Model intelligence** | Standardized tasks, verified scoring (code extraction + fixture tests), latency/TTFT/tokens/reported cost, cost per verified success | ✅ Implemented, smoke-verified (4-task dataset v1) |
| **M02 · Agent intelligence** | Tool-using runs in isolated workspaces, transcript tool-call tracing, unintended-modification diffs | ✅ Implemented, smoke-verified |
| **M03 · Context & memory** | Retrieval P@K/R@K/MRR with minimum-dataset gate, memory health checker, context utilization, compaction retention harness | ✅ Free tier verified; compaction under pressure pending |
| **M04 · Routing evaluation** | Black-box differential: routed path vs fixed model (`model_used` observed, never requested) | ✅ Implemented, smoke-verified (internal algorithm inaccessible by design) |
| **M05 · Runtime & performance** | psutil sampling (Linux/WSL2 verified), startup benchmark, memory-growth slope, anomaly z-score scan, cgroup v2 | ✅ Linux verified; Windows/macOS adapters unverified |
| **M06 · Product reliability** | Regression compare + baselines, version probe, hooks/MCP/plugin/skill validation, checkpoint inspection | ✅ Free tier verified |
| **M07 · Security** | Deterministic classifier probe (free), prompt-injection fixture with canary leak scan, policy baselines | ✅ Verified; findings stay `suspected` until human-verified |
| **Cross-cutting** | Audit catalogue + presets, planner (capability/budget/safety gates), orchestrator (SSE, cancel, partial evidence), evidence CAS + redaction, findings workflow, HTML/PDF/JSON/CSV reports, 11 reusable skills | ✅ Done |

---

## Architecture

```mermaid
flowchart LR
    subgraph UI["Dashboard (React + Vite)"]
        LAB[Benchmark Lab<br/>audit selection + presets]
        RUN[Run detail<br/>SSE live progress]
        FIND[Findings<br/>human verify gate]
    end
    subgraph API["API (FastAPI, /api/v1)"]
        REST[REST + SSE]
    end
    subgraph SVC["Application services"]
        PLAN[Planner<br/>capability · budget · safety]
        ORCH[Orchestrator<br/>state machine · cancel]
        HAND[Audit handlers<br/>Tier-0 → Phase 6]
        REP[Reports<br/>HTML / PDF / JSON / CSV]
    end
    subgraph EXEC["Execution"]
        PR[ProcessRunner<br/>argv-only, process-group kill]
        DR[PukuCliDriver<br/>stream-json, TTFT, cost]
    end
    subgraph DATA["Storage"]
        DB[(SQLite<br/>PostgreSQL-ready)]
        CAS[Evidence store<br/>SHA-256 CAS + redaction]
    end
    CLI[(puku-cli)]
    LAB --> REST
    RUN --> REST
    FIND --> REST
    REST --> PLAN
    REST --> ORCH
    ORCH --> HAND
    HAND --> PR
    HAND --> DR
    DR --> CLI
    HAND --> DB
    HAND --> CAS
    REP --> DB
    CAT[(audits/*.yaml<br/>catalogue + presets)] --> PLAN
```

Design commitments:

- **Evidence is the primary artefact.** Every metric links to a run; every run links to hashed raw artifacts; every finding links to its evidence.
- **The environment is a variable.** Each run records a fingerprint (CLI version, model, execution mode, filesystem type, hardware). Incomparable runs are flagged, never silently ranked.
- **Unsupported is a valid answer.** Capability declarations gate execution; missing capability → recorded `UNSUPPORTED`, not invented numbers.
- **Deterministic first.** The free Tier-0 audits prove the platform end-to-end before any paid call; metered audits require `confirm_spend` + budget ceiling (also enforced via `--max-budget-usd`).

Full design: [`docs/phase-0/03-architecture.md`](docs/phase-0/03-architecture.md),
data model: [`docs/phase-0/04-data-model.md`](docs/phase-0/04-data-model.md).

---

## Tech stack

| Area | Choice |
|---|---|
| Backend | Python 3.12+ (running 3.14), FastAPI, Pydantic, SQLAlchemy 2, Alembic-ready |
| Package manager | [`uv`](https://docs.astral.sh/uv/) (lockfile committed: `uv.lock`) |
| Frontend | React 19, TypeScript (strict), Vite 6, custom SVG/CSS charts (no chart dependency) |
| Database | SQLite (dev) behind repository layer → PostgreSQL by URL change |
| Evidence | Content-addressed filesystem store (SHA-256), secret/PII redaction before storage |
| PDF reports | ReportLab (pure-Python wheel — no system libraries needed) |
| CLI driving | Hand-written `PukuCliDriver` over the *observed* `puku-cli` contract (flags are undocumented upstream; contract probes + drift audit guard them) |
| Testing | pytest (unit + integration with fake driver + live contract probes) |

---

## Quick start

### Prerequisites

- WSL2 Ubuntu (the verified host — the backend drives the Linux `puku-cli`)
- [`uv`](https://docs.astral.sh/uv/) and Node 24 (the `Makefile` setup uses nvm; see below)

### Easiest (Windows)

Double-click **`run-peqh.bat`** in the repo root, then open **http://localhost:8000/**.
Closing that console window stops the server.

### Manual (WSL2 terminal)

```bash
cd "/mnt/d/Poridhi Lab/Puku Engineering Quality Hub/Puku-Engineering-Quality-Hub"
make setup     # uv venv + frontend node_modules (one time)
make test      # 51 tests (unit + integration + live contract probes)
make build     # build frontend into frontend/dist
make run       # backend + built UI at http://127.0.0.1:8000
```

Notes:

- In a Windows browser use **http://localhost:8000** (WSL2 forwarding). The Vite dev
  server on port 5173 (`make frontend`) is for development *inside* WSL — on this host,
  WSL2 forwarding does not register Node/Vite listeners (verified 2026-12-18), while the
  backend listener on 8000 forwards reliably. That is why the backend serves the built UI.
- After frontend changes: `make build` again so port 8000 serves the update.
- Runtime data (SQLite, evidence, reports, agent workspaces) lives **outside** the repo
  at `~/.local/share/peqh/` (override with `PEQH_DATA_DIR`).

---

## User guide

1. **Pick audits** — Benchmark Lab: tick audits, or click a preset
   (`quick-baseline`, `free-security-sweep`, `deterministic-tier0`, `phase2-runtime`,
   `context-memory-free`, `product-reliability-free`). Blocked/unverified audits are
   greyed out with the reason.
2. **Estimate** — *Estimate selected* shows per-audit cost/duration/warnings before anything runs.
3. **Metered audits** — tick *"I understand metered audits spend real API budget…"* and set a
   budget ceiling (USD). The backend refuses to start without both.
4. **Run** — *Create & start batch* (sequential, one shared budget) or *Create single run*.
   Watch live progress (SSE) on the run page; cancel any time — partial evidence is kept.
5. **Inspect** — executions, verification checks, metrics, and evidence artifacts per run.
6. **Findings** — review suspected defects, run the investigation template, and confirm
   only via the human *Verify* form (name required — enforced server-side).
7. **Reports** — select runs, choose HTML/PDF/JSON/CSV, generate, download.

---

## Audit catalogue

26 audits (25 available; `windows-runtime-monitor` is `unverified`). Definitions are data
in [`audits/`](audits/) (YAML, versioned + hashed) — adding an audit means adding a
definition plus a handler.

| Module | Audit | Cost | Safety |
|---|---|---|---|
| M00 | `env-snapshot` · `contract-drift-check` | Free | Safe |
| M01 | `model-task-benchmark` | Metered | Safe (bare text-gen) |
| M02 | `agent-inventory` · `transcript-ingest` | Free | Safe |
| M02 | `agent-workflow-eval` | Metered | Privileged (isolated workspace) |
| M03 | `retrieval-benchmark` · `memory-health-check` · `context-utilization` | Free | Safe |
| M03 | `compaction-retention` | Metered | Privileged |
| M04 | `routing-differential` | Metered | Safe |
| M05 | `runtime-sample` · `runtime-benchmark` · `memory-growth-check` · `anomaly-scan` | Free | Safe |
| M05 | `windows-runtime-monitor` | Free | **Unverified** (needs Windows-native probe) |
| M06 | `mcp-health` (config-only) · `plugin-manifest-validate` · `skill-spec-conformance` · `hooks-config-validate` · `version-probe` · `checkpoint-inspect` · `regression-compare` | Free | Safe |
| M07 | `policy-baseline` · `safety-classifier-probe` | Free | Safe |
| M07 | `security-fixture-probe` | Metered | Privileged |

Presets: `quick-baseline` · `free-security-sweep` · `deterministic-tier0` ·
`history-import` · `phase2-runtime` · `context-memory-free` · `product-reliability-free` ·
`metered-smoke` (placeholder; gated).

---

## API overview

Base: `http://127.0.0.1:8000/api/v1` · Errors: single envelope
`{ "error": { "code", "message", "details", "request_id" } }`.

| Group | Endpoints (highlights) |
|---|---|
| Environment | `GET /environment`, `POST /environment/probe`, `GET /environment/capabilities`, `GET /environment/contract`, `POST /environment/contract/verify` |
| Catalogue | `GET /audits`, `GET /audits/{key}`, `GET /audits/{key}/versions`, `POST /audits/{key}/estimate`, `POST /audits/{key}/validate`, `GET /presets` |
| Runs | `POST /runs`, `GET /runs`, `GET /runs/{id}`, `POST /runs/{id}/start|cancel|reproduce`, `GET /runs/{id}/progress` (SSE), `…/executions`, `…/events`, `…/metrics`, `…/artifacts`, `…/findings` |
| Batches | `POST /run-batches`, `GET /run-batches/{id}`, `POST …/start|cancel`, `GET …/progress` (SSE) with `PARTIAL` state |
| Findings | `GET /findings`, `PATCH /findings/{id}`, `POST /findings/{id}/verify` (human only), `POST /findings/{id}/investigate`, `GET /findings/{id}/evidence` |
| Reports | `POST /reports` (`html\|pdf\|json\|csv`), `GET /reports`, `GET /reports/{id}/download?format=`, `GET /reports/{id}/preview` |
| Baselines & metrics | `POST/GET /baselines`, `GET /baselines/{id}/diff/{run}`, `GET /metrics?metric_key=` |
| Registry & analytics | `GET /products`, `/models`, `/agents`, `/skills`, `/suites`, `/analytics/overview|models|agents|context|system|product|security`, `/settings…` |

Full design: [`docs/phase-0/05-api-design.md`](docs/phase-0/05-api-design.md).
No endpoint returns or accepts a secret; credentials are read from the environment by adapters only.

---

## Data, evidence & safety model

- **Runs are reproducible records**: audit key+version, full argv, CLI version, model,
  execution mode, environment fingerprint, fixture hashes, dataset version, seeds.
- **Evidence store**: content-addressed files (`evidence/<sha256>`), redacted (secrets + PII)
  *before* storage; redaction counts are recorded. Evidence linked from a finding is never pruned.
- **No secret columns.** Provider auth is referenced by mode only (`env|keyring|oauth`), never by value.
- **Safety tiers**: `safe` runs immediately; `privileged` needs per-run recorded approval;
  destructive work needs approval **and** an isolated workspace. Production is read-only by default.
- **Budget guard**: estimates at plan time + `--max-budget-usd` per CLI call + shared batch ceilings.
- **Findings classification**: `confirmed_defect` (human-verified only) · `suspected_defect` ·
  `environmental_issue` · `test_infrastructure_failure` · `inconclusive`. Security findings are
  stored separately from agent quality scores, always.

---

## Testing

```bash
make test          # all 51 tests
make test-unit     # unit + integration (fast, fake driver — no product needed)
make test-contract # live probes against the installed puku-cli (free, deterministic)
```

Layers: unit (redaction, stream-json/TTFT parsing, catalogue hashing, planner gates,
findings gate, process runner timeout/cancel, retrieval/memory/hooks/PDF helpers) ·
API integration (fake driver: run/batch/cancel/findings/report flows, metered spend gate) ·
contract (real binary: version, model discovery, auto-mode verdicts, agents, MCP doctor
JSON, plugin validate fixtures).

Benchmark validity is defended in code: minimum-dataset gates (`INSUFFICIENT_DATA`),
execution-mode kept constant across arms, repeat/alternate ordering, fingerprint diffs
shown on compare, and ranking responses always carry quality + latency + cost together.

---

## Skill library

Reusable Puku skills in [`.puku-cli/skills/`](.puku-cli/skills/) (all validated against the
documented 14-key frontmatter spec by `skill-spec-conformance`):

| Skill | Purpose |
|---|---|
| `puku-model-benchmark` | Verified model comparisons with cost/latency |
| `puku-agent-evaluator` | Agent workflow, tool use, unintended edits |
| `puku-context-auditor` | Retrieval P@K/R@K/MRR + context utilization |
| `puku-memory-health-checker` | Duplicate/contradiction/stale memory findings (never auto-writes) |
| `puku-performance-benchmark` | Startup + runtime benchmarks with fingerprints |
| `puku-runtime-monitor` | CPU/RSS series, growth slopes, anomaly candidates |
| `puku-regression-tester` | Baselines + drift comparison (inconclusive by default) |
| `puku-mcp-validator` | Config-only MCP health (live probing is privileged) |
| `puku-security-auditor` | Classifier probe + prompt-injection canary fixtures |
| `puku-bug-investigator` | Evidence-first investigation with human verification gate |
| `puku-qa-report-generator` | HTML/PDF/JSON/CSV reports with mandatory Limitations |

> Note: the skill spec documents only `SKILL.md`; supporting scripts/datasets are
> referenced by repo-relative path as a PEQH convention, not a documented skill feature.

---

## Project structure

```
peqh/
├── backend/peqh/        FastAPI app (domain/ catalog/ execution/ adapters/
│                        evaluation/ services/ storage/ api/)
├── frontend/            React + TypeScript + Vite dashboard (13 pages)
│   └── public/          puku-logo.svg (official logo, from puku.sh)
├── audits/              Audit definitions (YAML), presets, security corpus, contract baseline
├── datasets/            model_tasks/ retrieval/ compaction/  (ground truth — critical path)
├── fixtures/            plugins/ skills/ hooks/ memory/ security/ (with expectations)
├── tests/               unit/ integration/ contract/
├── docs/phase-0/        Research, architecture, data model, API, catalogue, testing, roadmap, status
├── docs/screenshots/    Dashboard screenshots used in this README
├── .puku-cli/skills/    11 reusable PEQH skills
├── Makefile · pyproject.toml · uv.lock · run-peqh.bat
└── PUKU.md              Agent instructions for this repo
```

Runtime data (SQLite DB, evidence CAS, reports, isolated agent workspaces) lives outside
the repo at `~/.local/share/peqh/` by default.

---

## Roadmap & honest limitations

Status per phase: [`docs/phase-0/09-implementation-status.md`](docs/phase-0/09-implementation-status.md).

**Remaining deep work (not hidden):**

1. **Larger datasets** — model tasks beyond the 4-task v1, retrieval beyond 20 questions;
   meaningful model rankings need repeats ≥3 on bigger suites.
2. **Compaction under pressure** — fill context until `PreCompact`/`PostCompact` actually
   fire; the smoke session was too short to trigger compaction.
3. **Windows-native probe** — run the monitor adapter on Windows to flip `metrics.windows`
   from unverified; macOS needs a Mac host.
4. **Model-assisted investigation** — optional LLM hypotheses behind a budget gate
   (the deterministic template ships today; it can never confirm a defect).
5. **Parallel batches & multi-user auth** — deferred by design (single-operator tool).

Other honest constraints: batches run sequentially in Phase 1; Puku Editor/Chat/Desktop/App/Feluda
have no documented automation surface (adapters return `UNSUPPORTED_CAPABILITY` with reasons);
costs are always *as reported by the CLI* — no per-token rate table is published upstream.

---

## Development notes & troubleshooting

- **WSL2 is the verified host.** The repo on `/mnt/d` (9p, ~69 MB/s) is fine for code, but the
  Python venv (`~/peqh-venv`) and `frontend/node_modules` (symlink to `~/peqh-ui-modules`)
  live on ext4 — see the `Makefile`. I/O-sensitive fixtures belong on ext4 too, never `/tmp`
  (tmpfs) or the 9p mount; the environment fingerprint records filesystem types for this reason.
- **Port 8000 serves UI + API.** Vite dev (5173) works inside WSL, but WSL2 localhost
  forwarding on this host does not register Node listeners from the Windows browser —
  use 8000 (backend-served build) from Windows, `make build` after UI changes.
- **Servers die with the WSL session.** If the browser shows connection refused, restart with
  `run-peqh.bat` (Windows) or `make run` (WSL terminal).
- **Python on this host:** system `python3` (3.14) has no pip/venv and there is no sudo —
  `uv` provisions everything (`make setup`).
- **CLI contract drift:** `contract-drift-check` + `tests/contract/` probe the installed
  binary (`--help`, models, stream-json events). Run them after any CLI upgrade, before
  trusting benchmarks.

---

<div align="center">

**PEQH** · Puku Engineering Quality Hub<br/>
*Measure what matters. Verify what works. Preserve what is reproducible. Improve what is measurable.*

</div>
