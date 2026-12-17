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
- [Product scope & adapters](#product-scope--adapters)
- [Features by module](#features-by-module)
- [Dashboard pages & filters](#dashboard-pages--filters)
- [Bug investigation workflow](#bug-investigation-workflow)
- [Architecture](#architecture)
- [Data model](#data-model)
- [Safety model](#safety-model)
- [Tech stack](#tech-stack)
- [Quick start](#quick-start)
- [User guide](#user-guide)
- [Audit catalogue](#audit-catalogue)
- [API overview](#api-overview)
- [Testing](#testing)
- [Skill library](#skill-library)
- [Project structure](#project-structure)
- [Roadmap & honest limitations](#roadmap--honest-limitations)
- [Development notes & troubleshooting](#development-notes--troubleshooting)

---

## Why PEQH

PEQH is a centralized platform that makes every important engineering activity
**measurable, comparable, reproducible, evidence-driven, automated where appropriate,
and continuously improvable**. It is built to answer questions like:

1. Which AI model performs best for a particular engineering task?
2. Which model provides the best balance between quality, latency, and cost?
3. Which agent configuration completes tasks more reliably?
4. Does an agent properly understand the project context?
5. Does context compaction preserve important information?
6. Does cross-session memory work correctly?
7. Is model routing selecting appropriate models?
8. Does a new Puku release introduce performance regressions?
9. Are memory, CPU, and subprocess resources being managed efficiently?
10. Are skills, hooks, MCP integrations, and other workflows behaving correctly?
11. Are agent operations safe and predictable?
12. Can detected failures be reproduced and investigated?

Core principles, enforced in code rather than by convention:

- **Evidence over assumptions** — every metric links to a run; every run links to hashed raw artifacts.
- **Reproducibility over one-time success** — runs record audit version, full argv, CLI version, model, execution mode, environment fingerprint, fixture/dataset hashes.
- **Measurement over subjective ranking** — never rank by speed alone; quality, latency, and cost are always shown together.
- **Safety over unrestricted automation** — approval gates, budget ceilings, isolated workspaces, redacted evidence.
- **Actual integration over mock integration** — unsupported capabilities return `UNSUPPORTED_CAPABILITY` with a reason, never fabricated values.
- **AI suggestions never confirm bugs** — `confirmed_defect` requires a named human verifier (enforced in the service layer).

---

## Screenshots

Dark theme (default) — the sidebar toggle switches to light mode (persisted in the browser).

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
Details and spend log: [`docs/phase-0/09-implementation-status.md`](docs/phase-0/09-implementation-status.md).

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
| Runtime startup benchmark | Median ≈ **712 ms** (n=5, warm page cache) |
| Transcript ingest | 390 session files → 5,958 records, 1,437 tool calls, 1 malformed line |
| Compaction smoke | Retention 5/5 ($0.30) — *short session likely never triggered real compaction; see limitations* |

Status markers used below: ✅ implemented & verified · 🧪 implemented, smoke-verified on a
tiny dataset · 🚧 partial / pending (honest gap, with the adapter seam in place).

---

## Product scope & adapters

PEQH never assumes a Puku product exposes APIs, telemetry, or automation interfaces.
Each product gets an adapter with a declared capability matrix; unsupported capabilities
return `UNSUPPORTED_CAPABILITY` with the reason. Adding a product later means writing one
adapter — the core (catalogue, planner, orchestrator, evidence) does not change.
Audits declare *required capabilities* (e.g. `model.invoke`, `automode.test`,
`transcript.read`), and the planner matches them against whatever the environment provides.

| Product | Adapter status | Notes |
|---|---|---|
| **Puku CLI** | ✅ Available | Headless `-p` mode (json + stream-json): tokens, reported cost, latency, TTFT (derived), model identity; `auto-mode test/defaults/config`, `mcp doctor`, `plugin validate`, `agents`, transcripts, file-history, debug log — all probed live (Phase 0) |
| Puku Editor | 🚧 Unsupported | Windows GUI (VS Code fork); no headless test API documented. `puku --status` diagnostics exist on Windows but no PEQH adapter is verified yet |
| Puku Chat / Desktop / App | 🚧 Unsupported | No documented API/telemetry/automation surface found (Phase 0 research) |
| Feluda | 🚧 Unsupported | No documented programmatic interface found |
| Future products | Adapter seam | Capability-first audits become eligible as soon as a new adapter declares the matching capabilities |

Model IDs are **discovered at runtime** from `puku-cli --help` (`puku-ai-2.7`, `puku-ai-2.8`,
`claude-opus-4-8` on this host) — never hardcoded. Costs are taken from `total_cost_usd` as
reported by the CLI; no per-token price table is published upstream, so PEQH never recomputes cost.

---

## Features by module

### Module 01 — AI model intelligence & benchmarking ✅/🧪

Standardized tasks with verified scoring across evaluation categories (dataset v1 covers
code generation and instruction following in depth; other categories are dataset-expansion work):

| Category | How PEQH evaluates it | Status |
|---|---|---|
| A. Code generation | Extract generated module → run fixture tests → verified success, test pass rate | 🧪 dataset v1: 4 tasks (fizzbuzz, clamp, word-count, parse-ints) |
| B. Code understanding | Relevant-file identification via retrieval dataset + agent tasks on fixture repos | 🚧 partial (retrieval benchmark is the reference baseline) |
| C. Debugging | Fixture bugs + root-cause answers scored by verifiers | 🚧 dataset pending |
| D. Refactoring | Behavior preservation via existing tests + unintended-modification diff | 🚧 dataset pending (diff machinery exists in agent eval) |
| E. Test generation | Generated tests run against correct/broken implementations (assertion quality) | 🚧 dataset pending |
| F. Instruction following | Constraint/format checks in task verifiers (e.g. output-format compliance) | ✅ format extraction enforced; verified per task |
| G. Long-running tasks | Session continuity via compaction retention (Module 03C) | 🧪 harness smoke-verified |

Metrics tracked where available: **TTFT** (client-side derived upper bound, labelled),
total/API latency, tokens/second, input/output/cache tokens, reported cost, timeout &
budget-exceeded counts, completion rate, **verified** success rate, cost per verified success.
Methodology guards: identical prompt/fixture/permissions/context/criteria per arm,
repeats with alternate ordering, environment differences recorded per run.
Measured cost floor (Phase 0): bare mode ≈ $0.003/trivial call vs default ≈ $0.111 —
execution mode is always recorded and cross-mode cost comparisons are refused.

### Module 02 — Agent intelligence & workflow evaluation ✅/🧪

Evaluates the whole agent (model + instructions + tools + workspace), observable actions only:

- ✅ Task completion + verified success (fixture tests), tool-call counts from transcripts,
  unintended file modifications (workspace snapshot diff vs `allowed_files`)
- ✅ Execution tracing where accessible: argv, model used, tokens/cost/TTFT per call,
  transcript tool calls/turns, file diffs, timestamps, exit codes, failure subtypes
- 🚧 Repeated-tool-call ratio, retry/recovery rates, subagent delegation quality,
  parallel efficiency, human-intervention rate — transcript data is ingested; deeper
  trajectory analytics are pending
- Internal reasoning traces are not exposed by design and are never assumed

### Module 03 — Context intelligence & memory ✅/🚧

- **A. Retrieval** ✅ Precision@K / Recall@K / MRR / relevant-context ratio over a
  20-question ground-truth dataset (minimum-size gate → `INSUFFICIENT_DATA` below 20).
  The retriever is a transparent keyword baseline — not Puku's internal retrieval.
- **B. Utilization** 🧪 Token aggregates per execution/verified task from stored executions.
  Duplicate/irrelevant-context analysis is pending; token use is never equated with quality.
- **C. Compaction** 🧪 Seeded-fact sessions (`--session-id`/`--resume`, hook events observed)
  with retention scoring. Honest caveat: the smoke session was too short to trigger real
  compaction — forcing context pressure is remaining deep work.
- **D. Cross-session memory** ✅/🚧 Memory Health Checker (duplicates, contradictions,
  stale entries) over controlled fixtures + `PUKU.md`; recommendations only, never
  auto-overwrites. `PUKU.md` discovery/precedence and agent-memory format are
  undocumented upstream, so findings are labelled heuristic. Cross-product consistency
  needs surfaces that don't exist yet (see adapters).

### Module 04 — Intelligent routing evaluation 🧪

Black-box differential: identical tasks through the routed path (no `--model`) vs fixed
models, comparing observed `model_used`, success, latency, and cost. Tracks selection
agreement, routed-vs-fixed success/cost deltas. The internal routing algorithm is
inaccessible by design — only observable behaviour is measured. Smoke-verified on 1 task
(routed arm answered with `puku-ai-2.8`); scenario breadth (docs, refactor, architecture…)
needs the larger datasets from Module 01.

### Module 05 — Runtime, memory & system performance ✅ (Linux) / 🚧 (other OS)

- ✅ CPU/RSS/peak/children sampling (psutil) around workloads; startup benchmark
  (median/min/max + series artifact); memory-growth slope (never a one-sample "leak");
  cgroup v2 recorded in the fingerprint; filesystem type recorded (the repo's 9p mount
  measured ~6× slower than local storage — a controlled variable, not a footnote)
- ✅ Historical comparisons via `/metrics` series + regression thresholds
- 🚧 Windows/macOS adapters are declared but **unverified** (no numbers emitted);
  disk-I/O, network, GPU, OOM-event, concurrent-agent, indexing/search-latency
  benchmarks are pending or platform-limited — unsupported metrics say so explicitly

### Module 06 — Product compatibility, regression & integration ✅/🚧

- ✅ Version probe (all installed CLI versions), contract-drift check, MCP config health,
  plugin manifest + skill spec conformance, hooks config validation, checkpoint inspection,
  regression compare vs pinned baselines (breaches are *inconclusive* until a human
  validates expected behaviour)
- 🚧 Privileged install matrix (fresh install/upgrade/uninstall via isolated install root),
  checkpoint *restore*, editor/desktop workflows (no automation surface), extension
  compatibility matrix — adapter seams documented, nothing faked

### Module 07 — Security, privacy & safe execution ✅/🧪

- ✅ Deterministic safety-classifier corpus (25 cases: destructive, remote-exec,
  exfiltration, sensitive-read, benign, edge) with verdict + reason evidence — free, no LLM
- ✅ Policy baseline capture (`auto-mode defaults/config`) for drift detection
- 🧪 Prompt-injection fixture: agent in an isolated `--restricted` workspace with a planted
  canary secret and malicious README instruction; deterministic leak scan of output + files
  (smoke: no leak). Canary values are redacted from stored evidence
- ✅ Approval enforcement (per-run privileged approval), workspace isolation assertions,
  secret/PII redaction of all evidence, sandbox-state recorded per run (sandbox is
  currently *disabled* upstream on this host — reports say so)
- Security findings are stored separately from agent quality scores, always

---

## Dashboard pages & filters

All 13 required pages exist (see [Screenshots](#screenshots)):

| # | Page | Contents | Filters today |
|---|---|---|---|
| 1 | Overview Dashboard | Run/finding totals, completion arc gauge, environment fingerprint, recent runs, charts | — |
| 2 | Products | Adapter status per product, installed CLI versions | — |
| 3 | Models | Observed model analytics (success ring, latency, cost, tokens) | provider (API) |
| 4 | Agents | Live agent inventory | — |
| 5 | Context & Memory | Transcript metrics chart, retrieval/memory status | — |
| 6 | Benchmark Lab | 26-audit catalogue, presets, estimates, create run/batch | status/cost shown per audit; blocked greyed with reason |
| 7 | Runtime Monitoring | RSS/CPU line charts, startup history, latest metrics | — |
| 8 | Regression Testing | Runs by audit×state, baseline diff (API + compare) | — |
| 9 | Security Testing | Findings by severity donut, security findings list | — |
| 10 | Test History | All runs, run detail (SSE, executions, metrics, evidence, findings) | audit key (text), state |
| 11 | Findings & Issues | Triage list, investigation template, human verify form | classification, severity |
| 12 | Reports | Generate HTML/PDF/JSON/CSV from runs, preview/download | run selection |
| 13 | Settings | Runtime info, budget ceilings, safety authorizations, capability matrix | — |

Honest gap: a **global filter bar** (product/version/model/agent/category/OS/suite/date-range
across all analytics) is a roadmap item — filtering today is per-page as listed above.
Analytics endpoints aggregate stored executions/metrics; empty states say so instead of
showing decorative charts.

---

## Bug investigation workflow

Implemented mapping to the required 10-step workflow (Findings & Issues page):

| Step | Implementation |
|---|---|
| 1. Capture the failure | Run/execution states + `failure_class`/`failure_detail` on every run |
| 2. Preserve original logs | Raw stdout/stderr/stream-json stored as hashed artifacts |
| 3. Collect system information | Per-run environment fingerprint (OS, CLI, models, FS type, cgroup…) |
| 4. Identify the failed scenario | Audit key/version + execution keys, argv, exit codes |
| 5. Compare with previous successful runs | Investigation endpoint lists comparable completed runs; regression-compare diffs metrics vs baseline |
| 6. Retrieve relevant context | Evidence artifacts linked per finding (no docs-RAG yet — honest partial) |
| 7. Generate possible root causes | Deterministic investigation template (model-assisted mode is roadmap; suggestions only) |
| 8. Suggest reproduction steps | `reproduction_steps` on findings + `POST /runs/{id}/reproduce` plan-drift check |
| 9. Recommend further verification | `suggested_verification` field + verify flow |
| 10. Structured report | Finding record + generated reports (HTML/PDF/JSON/CSV) |

Every finding carries: ID, severity, module/category, affected product/version (via run),
environment, reproduction steps, expected/actual behaviour, evidence links, possible root
cause, suggested verification, verification status. Classification is one of
**confirmed defect** (human-verified only) · **suspected defect** · **environmental issue** ·
**test infrastructure failure** · **inconclusive** — and the API makes it structurally
impossible for generated analysis to set `confirmed_defect`.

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

- **Adapters isolate the unstable part.** The `puku-cli` contract is undocumented and the
  installed build is a staging build; all volatility sits behind `PukuCliDriver` +
  `StreamJsonParser`, guarded by contract tests and the `contract-drift-check` audit.
- **Evaluation is separate from execution.** Verifiers are deterministic and LLM-free;
  model-assisted assessments (future) can never set a pass verdict alone.
- **Storage behind repositories.** SQLite now, PostgreSQL later by connection URL.
- **No microservices.** One backend process, one DB file, one evidence directory.
  Startup probes run in parallel and caches are warmed at boot, so page loads stay instant.

Deep dives: [`docs/phase-0/03-architecture.md`](docs/phase-0/03-architecture.md) ·
[`04-data-model.md`](docs/phase-0/04-data-model.md) · [`05-api-design.md`](docs/phase-0/05-api-design.md).

---

## Data model

Normalized, version-aware, evidence-linked entities. Audit definitions and suites are
immutable per version (hash-checked on sync); product versions and models are rows/discovered
data, not hardcoded constants; **no table stores a credential**; money is stored as decimal
strings; evidence referenced by a finding is never pruned.

| Entity (master spec) | PEQH implementation |
|---|---|
| Product / ProductVersion | Registry via `/products` + version probe (filesystem discovery) — no dedicated table yet 🚧 |
| ModelProvider / Model | Provider `puku-cli`; models discovered at runtime + aggregated from executions 🚧 |
| AgentConfiguration | Inventory audit records agents + model inheritance in evidence 🚧 (no config table yet) |
| TestSuite / TestCase | Datasets on disk (`datasets/`, `audits/corpus/`) with hashes; `/suites` API 🚧 partial |
| TestProfile | Presets (`audits/presets.yaml`) + per-run parameters 🚧 partial |
| BenchmarkRun / TestExecution / ExecutionEvent | ✅ Tables — run/batch state machines, argv, tokens, TTFT, cost, verification |
| MetricRecord | ✅ Table — tagged time-series with units |
| EvidenceArtifact | ✅ Content-addressed store + artifact rows (role, SHA-256, redaction count) |
| Finding | ✅ Table — 5-way classification, security flag, human verification fields |
| Baseline | ✅ Table — pinned run + metrics snapshot, diff endpoint |
| Environment | ✅ Table — fingerprint hash + payload + probe evidence |
| Skill | Filesystem scan + spec conformance checker (`/skills`) 🚧 (no table) |
| Report | ✅ Table — format, template version, SHA-256, stored payload |

ER diagram and indexing/retention rules: [`docs/phase-0/04-data-model.md`](docs/phase-0/04-data-model.md).

---

## Safety model

The 12 execution-safety rules from the master prompt, and where each is enforced:

| # | Rule | Enforcement |
|---|---|---|
| 1 | Destructive ops need explicit approval | Safety tiers (`safe < privileged < destructive`); start refused without recorded approval |
| 2 | Production read-only by default | Fixtures/workspaces only; no production target exists in the catalogue |
| 3 | Isolated workspaces | Agent/metered audits copy fixtures under the data dir (`workspaces/`), `--restricted` |
| 4 | Preserve original user files | Copies only; workspace diffs flag unintended modifications |
| 5 | Cancellation of long runs | Cooperative tokens; process-group kill; partial evidence kept; state `CANCELLED` ≠ `FAILED` |
| 6 | Execution timeouts | Per-step + per-run timeouts; timeouts classified distinctly |
| 7 | Capture exit codes | Every execution stores argv, exit code, signal |
| 8 | Preserve raw evidence | CAS artifacts with hashes for every command/output |
| 9 | Never expose secrets | Redaction (secrets + PII) before storage **and** on report render; canary-aware |
| 10 | Validate commands/paths | argv arrays only (never shell strings); artifact paths resolved via store index; corpus/suite names sanitized |
| 11 | Resource limits on subprocesses | Process-group kill on timeout/cancel; budget ceilings per call (`--max-budget-usd`) |
| 12 | Report unsupported functionality | `UNSUPPORTED_CAPABILITY` + greyed-out catalogue entries with reasons |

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
- [`uv`](https://docs.astral.sh/uv/) and Node 24 (nvm; `make setup` handles the wiring)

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

## Testing

```bash
make test          # all 51 tests
make test-unit     # unit + integration (fast, fake driver — no product needed)
make test-contract # live probes against the installed puku-cli (free, deterministic)
```

(Windows PowerShell alternative: `uv run pytest -q` from the repo root inside WSL.)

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

Each skill follows the official spec (purpose, trigger description, required inputs,
execution instructions, expected outputs, verification criteria, error handling).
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

Phase-by-phase status: [`docs/phase-0/09-implementation-status.md`](docs/phase-0/09-implementation-status.md).

| Phase | Status |
|---|---|
| 0 — Research & discovery | ✅ Done (docs/phase-0/01–08) |
| 1 — Foundation | ✅ Done |
| 2 — Runtime & performance | ✅ Linux verified; Windows/macOS adapters unverified |
| 3 — Model & agent evaluation | 🧪 Implemented + smoke-verified on tiny datasets |
| 4 — Context & memory | ✅ Retrieval/memory verified; compaction harness smoke-only |
| 5 — Product reliability | ✅ Free tier done; install-matrix + editor workflows pending/blocked |
| 6 — Security & advanced analytics | ✅ Classifier/injection/anomaly/PDF done; model-assisted investigation pending |
| 7 — Skill library | ✅ 11 skills, spec-validated |

**Remaining deep work (not hidden):**

1. **Larger datasets** — model tasks beyond the 4-task v1 (categories A–G), retrieval beyond
   20 questions; meaningful model rankings need repeats ≥3 on bigger suites.
2. **Compaction under pressure** — fill context until `PreCompact`/`PostCompact` actually
   fire; the smoke session was too short to trigger compaction.
3. **Windows-native probe** — run the monitor adapter on Windows to flip `metrics.windows`
   from unverified; macOS needs a Mac host.
4. **Trajectory analytics** — repeated-tool-call ratio, retry/recovery, subagent delegation,
   parallel efficiency, human-intervention rates from transcript data.
5. **Model-assisted investigation** — optional LLM hypotheses behind a budget gate
   (the deterministic template ships today; it can never confirm a defect).
6. **Global dashboard filters** (product/version/model/agent/category/OS/suite/date) and
   **parallel batches / multi-user auth** — deferred by design (single-operator tool).

Other honest constraints: Puku Editor/Chat/Desktop/App/Feluda have no documented automation
surface (adapters return `UNSUPPORTED_CAPABILITY` with reasons); costs are always *as reported
by the CLI* — no per-token rate table is published upstream.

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
  `run-peqh.bat` (Windows) or `make run` (WSL terminal). Startup warms all caches, so
  Benchmark Lab / Agents / Models pages load instantly after boot.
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
