# 03 — System Architecture

## 1. Architectural stance

PEQH is an **orchestration and evidence platform**, not a reimplementation of Puku. The
products already expose callable surfaces — a headless CLI with a rich JSON contract, a
deterministic safety classifier, MCP/plugin/agent introspection, hooks, transcripts, and debug
logs. PEQH's job is to drive those surfaces under controlled conditions, capture everything
that happened as verifiable evidence, and turn it into comparable, reproducible results.

Three commitments follow from that stance:

**Evidence is the primary artefact.** A number without its provenance is not a result. Every
metric links to a run; every run links to raw artifacts with content hashes; every finding
links to the artifact that supports it. The dashboard is a view over this, never a source.

**The environment is a variable, not a backdrop.** The same audit on two hosts, two mounts, two
CLI versions, or two execution modes is not the same audit. Every run carries a fingerprint
that includes product version, model, execution mode, mount type, and hardware state. Comparing
runs with differing fingerprints is allowed but always *flagged*.

**Unsupported is a valid answer.** An adapter that returns `UNSUPPORTED_CAPABILITY` with a
reason is correct behaviour. An adapter that invents a plausible value is a defect, and the
architecture makes it structurally hard: capability declarations gate execution, and a missing
capability produces a recorded finding rather than a metric.

---

## 2. Layered architecture

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ PRESENTATION                                                                  │
│   React + TypeScript + Vite                                                   │
│   Catalog browser · Run launcher · Run detail (live) · Compare · Findings ·   │
│   Reports · Settings                                                          │
└───────────────────────────────────┬──────────────────────────────────────────┘
                                    │ REST (JSON) + SSE for run progress
┌───────────────────────────────────▼──────────────────────────────────────────┐
│ API                                                                          │
│   FastAPI routers · Pydantic request/response models · validation at edge    │
└───────────────────────────────────┬──────────────────────────────────────────┘
                                    │
┌───────────────────────────────────▼──────────────────────────────────────────┐
│ APPLICATION                                                                  │
│   AuditCatalog   RunPlanner   RunOrchestrator   FindingsService             │
│   CompareService ReportService  BudgetGuard      CancellationRegistry       │
└─────────┬─────────────────────────┬────────────────────────┬─────────────────┘
          │                         │                        │
┌─────────▼──────────┐  ┌───────────▼──────────┐  ┌──────────▼─────────────────┐
│ EXECUTION          │  │ EVALUATION           │  │ EVIDENCE & STORAGE         │
│ ProcessRunner      │  │ VerifierRegistry     │  │ EvidenceStore (CAS + hash) │
│  timeout · cancel  │  │ MetricExtractor      │  │ MetricStore                │
│  exit code · rlimit│  │ Scorer · Comparator  │  │ Repository interfaces      │
│ PukuCliDriver      │  │ Stats (repeat, CI)   │  │ SQLite → PostgreSQL ready  │
│ StreamJsonParser   │  └──────────────────────┘  └────────────────────────────┘
│ MonitorAdapters    │
└─────────┬──────────┘
          │
┌─────────▼────────────────────────────────────────────────────────────────────┐
│ INTEGRATION ADAPTERS                                                          │
│   PukuCliAdapter   TranscriptReader   HookAdapter   McpAdapter                │
│   PluginAdapter    ModelProviderAdapter (registry)   ProductAdapter (matrix)  │
│   Monitor: LinuxAdapter · WindowsAdapter(UNVERIFIED) · MacAdapter(UNVERIFIED) │
└───────────────────────────────────────────────────────────────────────────────┘
```

### Why this shape

- **Adapters isolate the unstable part.** The Puku CLI contract is undocumented and versioned
  by a staging build. All of that volatility sits behind `PukuCliDriver` and
  `StreamJsonParser`. A flag rename touches one file.
- **Evaluation is separate from execution.** How a run is executed and how its output is judged
  are independent concerns. This is what allows a deterministic safety audit and a paid model
  benchmark to share a runner.
- **Storage is behind repositories.** SQLite now, PostgreSQL later, no application change. The
  master prompt asks for exactly this.
- **No microservices.** One backend process, one database file, one evidence directory. Docker
  only where it isolates something that genuinely needs isolating (fixture workspaces).

---

## 3. Core components

### 3.1 Audit catalog

The central abstraction. An **audit definition** is a versioned, declarative record:

```
AuditDefinition
  id, version, title, summary
  module            (M01…M07)
  category          (deterministic | model | agent | context | runtime | security | regression)
  required_capabilities[]      capability keys an environment must provide
  required_inputs[]            typed parameters with defaults and validation
  safety_tier      (safe | privileged | destructive)
  cost_model       (free | metered) + estimator
  execution_mode   (none | bare | default)   ← the 38× cost lever
  timeout_default, resource_limits
  verifier_ref     which verifier judges the result
  metrics_emitted[]            what metric keys this produces
  evidence_policy  what is always captured
  status           (available | blocked | unverified | deprecated)
  blocked_reason   when status != available
```

Definitions are data, not code paths, so the catalog can be browsed, filtered, costed, and
validated without executing anything. Adding an audit means adding a definition plus a handler
— the UI, planner, budget guard, and evidence policy all pick it up automatically.

See [06 — Audit Catalog](06-audit-catalog.md) for the full selectable set.

### 3.2 Run planner

Turns an audit selection plus parameters into an executable plan, and refuses to plan what
cannot be run honestly:

1. Resolve the target product and version; verify it exists.
2. Match `required_capabilities` against the environment's capability matrix.
3. Refuse if any capability is missing — return the specific missing keys, not a generic error.
4. Estimate cost and compare against the budget ceiling.
5. Check the safety tier against the current authorization level.
6. Produce an ordered step list with per-step timeouts and limits.
7. Emit a **plan preview**: steps, estimated cost, estimated duration, evidence to be captured,
   and any warnings (mount type, missing optional capability, unverified adapter).

The planner is what makes "start a run" a deliberate act rather than a hopeful one.

### 3.3 Run orchestrator

Executes a plan as a state machine:

```
PLANNED → PREFLIGHT → RUNNING → COLLECTING → VERIFYING → SCORING → COMPLETED
                          │           │            │
                          └───────────┴────────────┴──→ FAILED / CANCELLED / UNSUPPORTED
```

- **Preflight** re-checks capabilities, disk space, budget, and the environment fingerprint. A
  fingerprint taken at plan time and one taken at run time can differ — that difference is
  recorded, not hidden.
- **Cancellation** is cooperative and prompt. Long-running subprocesses are killed by process
  group; partial evidence is preserved and the run is marked `CANCELLED`, not `FAILED`. Losing
  evidence on cancel would make cancellation useless for investigation.
- **Timeout** is per step and per run. A timed-out step records `TIMEOUT` with the partial
  output — not a generic failure.
- **Unsupported** is terminal and distinct. A run that cannot execute because a capability is
  missing is not a failed run.

### 3.4 Execution driver

`ProcessRunner` — the generic subprocess harness:

- argv array construction (never a shell string, so no injection surface)
- process-group spawn so a timeout kills the whole tree
- wall-clock and monotonic timing
- stdout/stderr capture to evidence files, streamed line-by-line
- exit code, signal, and timeout classification
- resource limits where the platform allows (cgroup v2 confirmed on this host)
- cancellation token checked between steps and on stream reads

`PukuCliDriver` — Puku-specific:

- Builds the argv from an audit's declared execution mode. **`--bare` is opt-in per audit and
  always recorded**, because it changes cost by 38×.
- `--output-format json` for single-shot calls; `--output-format stream-json --verbose
  --include-partial-messages` when TTFT or streaming behaviour is being measured.
- `--max-budget-usd` derived from the run budget, so the CLI enforces the ceiling even if the
  orchestrator miscalculates.
- Parses `system/init` into the environment fingerprint.
- Extracts usage, cost, latency, model identity, and error subtype from the terminal result.
- Computes observed TTFT from the first `stream_event` arrival, labelled as client-side.
- **Records the full argv and the CLI version into evidence.** A run that cannot be replayed
  from its record is a defective run.

`StreamJsonParser` — tolerant NDJSON parsing. An unknown event type is preserved as raw
evidence and counted, not dropped and not fatal. Schema drift in a staging build should surface
as a finding, not a crash.

### 3.5 Monitor adapters

A common interface returning **typed, nullable metrics**. A metric the platform cannot measure
returns `None` with a reason — never zero, never a guess.

```
MonitorAdapter
  platform              linux | windows | macos
  verified              bool      ← false for adapters never run on real hardware
  capabilities()        set of metric keys supported
  sample(pid_tree)      Sample { cpu, rss, peak_rss, procs, children, disk, io? }
  limits()              cgroup v1/v2 info or UNSUPPORTED
  oom_events()          list or UNSUPPORTED
```

`LinuxAdapter` is implemented and verified (cgroup v2 confirmed). `WindowsAdapter` is
declared but unverified — a Windows host exists on this machine (Puku Editor, Node 24), but
no Windows-native PEQH run has been done yet (Windows Python is currently broken; `uv` can
provision one). `MacAdapter` is declared but unverified (no macOS host). The UI shows the
label, and any run depending on them reports `UNVERIFIED_ADAPTER` rather than producing numbers.

Memory-leak detection is explicitly **not** a single-sample check. It requires a sampling
series over a defined workload with a growth-rate estimate and a stated confidence — and the
report must say so. The master prompt forbids interpreting one peak reading as a leak, and this
is enforced in the type system: `leak_assessment` is a distinct result type that requires a
series, not a field on a sample.

### 3.6 Verifier framework

A verifier is a deterministic function from (run artifacts, audit spec) to a verdict with
evidence:

```
Verifier
  id, version
  verify(artifacts, spec) -> VerificationResult
      passed: bool
      checks: [ { name, passed, expected, actual, evidence_ref } ]
      confidence
      unverifiable_reason: str | None
```

`unverifiable_reason` matters. "I could not check this" is different from "this failed", and
collapsing the two is how platforms start lying. Confidence is explicit so a heuristic check is
never mistaken for a proof.

Verifiers must be deterministic and LLM-free. Where a judgement genuinely needs a model, it is
a separate, clearly labelled **model-assisted assessment** that can never set `passed` on its
own — it can only produce a suggestion for human review.

### 3.7 Evidence store

Content-addressed artifacts:

```
evidence/<sha256-prefix>/<sha256>
evidence/<run_id>/manifest.json     ← index: artifact → role, size, hash, captured_at
```

Every artifact records: role (`stdout`, `stderr`, `stream_json`, `transcript`, `argv`,
`env_fingerprint`, `file_diff`, `screenshot`, `report_input`), producing step, capture time,
and hash. Deduplication is a free side effect.

**Secret handling is structural, not procedural.** Artifacts pass through a redaction pass
before storage, using patterns plus fixture-known secrets. The raw stream is scanned; matches
are replaced with a stable placeholder and the *detection* is recorded as an event. A redaction
pass that silently mangles evidence is worse than one that flags it, so the event log says what
was redacted and why.

### 3.8 Findings service

A finding is a first-class record with a mandatory classification:

| Classification | Meaning |
|---|---|
| `confirmed_defect` | Reproduced, verified, human-confirmed |
| `suspected_defect` | Evidence supports it; not confirmed |
| `environmental_issue` | Attributable to the environment, not the product |
| `test_infrastructure_failure` | PEQH itself failed |
| `inconclusive` | Insufficient evidence |

**An AI-generated root cause can never set `confirmed_defect`.** The type system enforces this:
the investigation workflow writes to `possible_root_cause` and `suggested_verification`, and
only an explicit human action transitions status to confirmed. This is a hard rule from the
master prompt and it is worth making impossible to violate by accident.

Product security findings are stored with a distinct type so they never contaminate agent
quality scores.

### 3.9 Compare service

Comparison is only meaningful between comparable runs. The service:

1. Groups runs by audit id and version.
2. Computes the fingerprint diff. **Any difference is shown prominently**, not buried.
3. Refuses to rank when a blocking difference exists (different audit version, different
   execution mode) — it shows the runs side by side with an explanation instead.
4. For repeated trials: reports n, mean, median, spread, and a confidence interval. A single
   trial is displayed as a single trial, never as a trend.
5. Never ranks by speed alone. Any ranking view must show quality alongside latency and cost.

### 3.10 Budget guard

- Every metered run declares an estimated cost at plan time.
- A run budget is a hard ceiling enforced **both** by the orchestrator and by
  `--max-budget-usd` in the CLI.
- A suite budget aggregates across runs and refuses to start a run that would exceed it.
- Spend is recorded per run, per audit, per model, per day.
- `error_max_budget_usd` is a recorded outcome with its own classification — not a crash.

---

## 4. Repository structure

```
peqh/
├── README.md
├── PUKU.md                          # agent instructions for this repo
├── pyproject.toml                   # uv-managed, pinned
├── uv.lock
├── Makefile                         # setup · test · lint · run · audit
│
├── backend/
│   └── peqh/
│       ├── __init__.py
│       ├── main.py                  # FastAPI app assembly
│       ├── config.py                # settings; secrets via env only
│       ├── logging.py               # structured logging
│       ├── errors.py                # typed error taxonomy
│       │
│       ├── domain/                  # pure domain models, no I/O
│       │   ├── audit.py             # AuditDefinition, SafetyTier, CostModel
│       │   ├── run.py               # Run, RunState, Step
│       │   ├── metric.py            # MetricRecord, series
│       │   ├── finding.py           # Finding, classification, severity
│       │   ├── evidence.py          # ArtifactRef, manifest
│       │   ├── environment.py       # Fingerprint, CapabilityMatrix
│       │   └── capability.py        # capability keys + registry
│       │
│       ├── catalog/                 # audit definitions as data
│       │   ├── registry.py          # loads + validates definitions
│       │   ├── m01_model.py
│       │   ├── m02_agent.py
│       │   ├── m03_context.py
│       │   ├── m04_routing.py
│       │   ├── m05_runtime.py
│       │   ├── m06_product.py
│       │   └── m07_security.py
│       │
│       ├── execution/
│       │   ├── process_runner.py    # subprocess, timeout, cancel, rlimit
│       │   ├── cancellation.py
│       │   ├── puku_cli_driver.py   # argv, modes, result parsing
│       │   ├── stream_json.py       # tolerant NDJSON
│       │   └── transcript.py        # session .jsonl reader
│       │
│       ├── adapters/
│       │   ├── base.py              # ProductAdapter, MonitorAdapter protocols
│       │   ├── puku_cli.py
│       │   ├── puku_editor.py       # UNSUPPORTED_CAPABILITY
│       │   ├── feluda.py            # UNSUPPORTED_CAPABILITY
│       │   ├── monitor_linux.py     # verified
│       │   ├── monitor_windows.py   # unverified
│       │   └── monitor_macos.py     # unverified
│       │
│       ├── evaluation/
│       │   ├── verifiers/           # deterministic, LLM-free
│       │   ├── metrics/             # extractors, aggregators
│       │   ├── retrieval.py         # Precision@K, Recall@K, MRR
│       │   └── stats.py             # repeat trials, CI
│       │
│       ├── services/
│       │   ├── planner.py
│       │   ├── orchestrator.py
│       │   ├── budget.py
│       │   ├── compare.py
│       │   ├── findings.py
│       │   ├── investigate.py       # AI-assisted, gated
│       │   └── report.py
│       │
│       ├── storage/
│       │   ├── repositories/        # interfaces
│       │   ├── sqlite/              # implementations
│       │   ├── migrations/
│       │   └── evidence_store.py    # CAS
│       │
│       └── api/
│           ├── routers/
│           ├── schemas/
│           └── deps.py
│
├── frontend/
│   ├── package.json
│   ├── vite.config.ts
│   └── src/
│       ├── api/                     # typed client
│       ├── pages/                   # the 13 required pages
│       ├── components/
│       ├── hooks/
│       └── types/
│
├── audits/                          # audit definition data (yaml)
├── datasets/                        # ground truth — the real schedule risk
│   ├── model_tasks/
│   ├── retrieval/
│   ├── compaction_scenarios/
│   ├── memory_fixtures/
│   └── security_corpus/
├── fixtures/                        # isolated repos, skills, plugins, MCP servers
├── evidence/                        # gitignored, content-addressed
├── reports/                         # generated, gitignored
└── tests/
    ├── unit/
    ├── integration/
    ├── contract/                    # puku-cli contract probes
    └── conftest.py
```

### Structure rationale

- `domain/` has no I/O, so business rules are testable without a database or a subprocess.
- `catalog/` is data-shaped. Adding an audit should feel like filling in a form, not writing
  plumbing. **Single source of truth:** audit *definitions* live as YAML in `audits/` (loaded
  and hash-validated by `catalog/registry.py`); `catalog/m01_*.py` etc. hold handler/verifier
  bindings only. Definitions and handlers version together — they are never duplicated.
- `adapters/` holds every unverified or unsupported integration in one place, so honesty about
  capability is auditable by reading one directory.
- `datasets/` is top-level and separate because it is the critical path and is authored by
  humans, not generated by code.
- `tests/contract/` exists specifically to probe the puku-cli contract. When a staging build
  changes its output, these tests fail *first* and say exactly what moved.

---

## 5. Technology decisions

| Area | Choice | Rationale | Rejected alternative |
|---|---|---|---|
| Backend language | Python 3.14 | Requested; verified installable | — |
| Backend framework | FastAPI + Pydantic | Requested; type safety at the boundary; verified installable | Flask (no native validation model) |
| Package manager | **uv** | Works without sudo or system pip; real venvs; lockfile | `get-pip.py --target` (no venv isolation), system pip (absent) |
| ORM | SQLAlchemy 2.x (typed) | Repository interfaces map cleanly; PostgreSQL swap is a URL | Raw SQL (loses the abstraction the prompt requires) |
| Migrations | Alembic | Standard with SQLAlchemy | Manual SQL (no version history) |
| DB | SQLite → PostgreSQL | Requested; single file, zero infra for MVP | PostgreSQL now (unnecessary infra) |
| Frontend | React + TS + Vite | Requested | — |
| Charts | Recharts | Declarative, accessible, no canvas-only rendering | Chart.js (weaker a11y story) |
| Frontend data | TanStack Query | Caching, polling, SSE integration, request-state handling | Hand-rolled fetch hooks |
| Process control | `asyncio` subprocess + process groups | Cancellation and streaming need async | `subprocess` sync (blocks the event loop during long runs) |
| Monitoring | `psutil` | Verified installable; cross-platform API | `/proc` parsing (Linux-only) |
| CLI driving | Hand-written driver over `puku-cli` | Node is absent on Linux; SDK is Node-only | `puku-agent-sdk` (needs Node ≥20) |
| Reporting | Jinja2 HTML + WeasyPrint PDF | Real templating; deterministic output. WeasyPrint is **unverified on this host** (needs system libraries; no sudo) — treat PDF as a Phase 6 gate, ship HTML+JSON first | Headless-browser PDF (heavy, needs Chrome) |
| Logging | `structlog` JSON | Machine-parseable, context-binding | stdlib text logs |
| Testing | pytest + pytest-asyncio + httpx | Async-native, FastAPI `TestClient` | unittest |
| Task queue | In-process asyncio | Single operator, no distributed workers needed | Celery/Redis (microservice drift) |
| Live progress | SSE | Simpler than WebSocket; sufficient for one-way progress | WebSocket (unnecessary duplex) |

### The Node question

The frontend requires Node, and Node is **not available on the Linux side of this host** — only a
Windows Node v24.12.0 that npm's shim points at. Running the frontend toolchain through a
Windows binary against a Linux filesystem would be slow (69 MB/s drvfs) and fragile.

Three options, in preference order:

1. **Install Node in WSL via nvm.** Node 24 LTS, native Linux filesystem, no sudo. Honours the
   React/Vite preference. Costs a one-time toolchain install.
2. **Server-rendered MVP.** FastAPI + Jinja2 + HTMX. No Node at all. Ships the MVP faster and
   keeps the toolchain to one language. The 13-page dashboard is still achievable.
3. **Use the Windows Node.** Rejected — cross-filesystem toolchain for a build step is a
   reliability liability.

Option 1 is recommended, with option 2 as the fallback if the toolchain install is
unacceptable. This is [Open Decision 1](08-mvp-roadmap-risks.md#open-decisions).

---

## 6. Module dependency diagram

```
                    ┌──────────────────────────┐
                    │  SHARED CORE             │
                    │  catalog · planner ·     │
                    │  orchestrator · evidence │
                    │  metrics · findings      │
                    └────────────┬─────────────┘
                                 │
        ┌────────────────────────┼────────────────────────┐
        │                        │                        │
   ┌────▼─────┐            ┌─────▼──────┐          ┌──────▼─────┐
   │ DETERM.  │            │ METERED    │          │ RUNTIME    │
   │ (free)   │            │ (paid)     │          │ (free)     │
   └────┬─────┘            └─────┬──────┘          └──────┬─────┘
        │                        │                        │
   ┌────▼─────┐            ┌─────▼──────┐          ┌──────▼─────┐
   │ M07      │            │ M01 Model  │          │ M05        │
   │ Security │            │ M02 Agent  │          │ Runtime    │
   │ M06      │            │ M03 Context│          │            │
   │ Product  │            │ M04 Routing│          │            │
   └──────────┘            └────────────┘          └────────────┘
        │                        │                        │
        └────────────────────────┼────────────────────────┘
                                 │
                    ┌────────────▼─────────────┐
                    │  OBSERVABILITY & REPORT  │
                    │  dashboard · reports ·   │
                    │  comparison · findings   │
                    └──────────────────────────┘

Build order: SHARED CORE → DETERMINISTIC → RUNTIME → METERED → OBSERVABILITY
```

The order is deliberate. Deterministic audits need no datasets and no budget, so they prove the
platform end to end while the expensive parts — ground truth and metered execution — are still
being authored. Metered modules come last because they depend on datasets that do not exist yet.

---

## 7. Cross-cutting concerns

### Configuration
Version-controlled audit definitions in `audits/`; environment-specific settings via env vars;
secrets **only** via env or a keyring — never in a file, never in a report, never in argv.

### Error taxonomy
`ValidationError`, `CapabilityMissing`, `UnsupportedCapability`, `BudgetExceeded`, `Timeout`,
`Cancelled`, `SubprocessFailed`, `ContractDrift`, `VerifierError`, `StorageError`,
`AuthorizationRequired`. Each maps to a run state and an HTTP status. `ContractDrift` is a
first-class error: it means the CLI did not behave as recorded, which is a finding in itself.

### Safety
Safety tiers gate execution:

| Tier | Meaning | Gate |
|---|---|---|
| `safe` | Read-only, no mutation | Always allowed |
| `privileged` | Spawns servers, mutates install, or contacts remote | Explicit per-run approval |
| `destructive` | Deletes or overwrites | Explicit approval + isolated workspace |

Defaults that encode the master prompt's rules: production read-only by default; fixtures in
isolated workspaces; original files preserved; subprocess resource limits applied; live MCP
probing off unless approved.

### Reproducibility
Every run records enough to replay: audit id and version, full argv, CLI version, model,
execution mode, environment fingerprint, fixture hashes, dataset version, and seeds. The
`reproduce` endpoint rebuilds the plan from a recorded run and diffs it against the current
environment, reporting any drift before anything executes.

### Observability of PEQH itself
Structured logs with run/step correlation. PEQH's own health is a page: if the driver breaks,
that must be visible before someone trusts a benchmark result.
