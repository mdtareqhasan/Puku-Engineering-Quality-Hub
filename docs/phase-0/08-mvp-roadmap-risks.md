# 08 — MVP, Roadmap & Risks

---

## 1. MVP scope

### The claim

**A selectable audit runner over deterministic Puku surfaces, with evidence — at zero model
spend.**

An operator can browse a catalog, select audits, see a cost and safety estimate, start a run,
watch it, cancel it, inspect evidence, and get findings — all without a single model call.

### In scope

**Platform**
- Audit catalog with the 10 Tier-0 definitions
- Run planner with capability checking, cost estimation, and safety gating
- Run orchestrator: state machine, timeout, cancellation, exit codes
- `ProcessRunner` + `PukuCliDriver` + tolerant stream-JSON parser
- SQLite storage behind repository interfaces
- Content-addressed evidence store with redaction
- Environment fingerprinting and capability matrix
- Findings with the five-way classification
- Budget guard

**Audits (7 immediately runnable, 3 needing fixtures)**
- `env-snapshot` · `policy-baseline` · `agent-inventory` · `contract-drift-check`
- `safety-classifier-probe` · `runtime-sample` · `transcript-ingest`
- *(fixtures)* `plugin-manifest-validate` · `skill-spec-conformance` · `mcp-health`

**Interface**
- Catalog browser, run launcher, run detail with live progress, evidence inspector, findings
  list, environment page
- Report generation: HTML + JSON

### Out of scope, deliberately

| Excluded | Why |
|---|---|
| Any paid model call | The driver must be trusted before money flows through it |
| Ground-truth datasets | Authoring is a separate work stream; the platform must not block on it |
| Charts | Nothing to chart yet. Decorative charts are explicitly forbidden |
| Comparison and baselines | Needs multiple runs to exist first |
| AI-assisted investigation | Needs findings to investigate |
| Windows/macOS adapters | Cannot be verified on this host |
| PDF export | HTML + JSON first |
| Multi-user auth | Single operator |

### Acceptance criteria

The MVP is done when all of the following are true and demonstrated by an actual run:

1. `env-snapshot` produces a fingerprint with evidence, and a second run diffs cleanly.
2. `safety-classifier-probe` runs a ≥40-case corpus, produces findings for misclassifications,
   and every finding links to its evidence artifact.
3. `contract-drift-check` passes against the recorded contract, and demonstrably fails when the
   contract is deliberately perturbed in a test.
4. `transcript-ingest` imports every probed session file with zero *unexplained* loss
   (parsed + skipped-with-reason = probed count; the count itself is runtime-probed, not hardcoded).
5. A run can be cancelled mid-execution, partial evidence survives, and state is `CANCELLED`.
6. A run with a missing capability reports `UNSUPPORTED` with the specific missing keys.
7. A run whose budget would be exceeded is refused at plan time.
8. An artifact containing a fixture secret is redacted, and the detection is logged.
9. A privileged audit cannot start without recorded approval.
10. A generated HTML report includes a populated **Limitations** section.
11. All contract tests pass against the installed CLI.
12. The full MVP audit set runs end to end with zero model spend.

Criterion 12 is the one that matters most: it proves the platform does real work for free.

---

## 2. Phased roadmap

Each phase has independent acceptance criteria. A phase is not done because its code is
written — it is done when its criteria are demonstrated.

### Phase 1 — Foundation
*Goal: the shared core exists and is trustworthy.*

- Project structure, `uv` toolchain, FastAPI skeleton, SQLite + Alembic
- Domain models, repositories, evidence store
- `ProcessRunner`, `PukuCliDriver`, stream-JSON parser
- Catalog registry with definition validation and hashing
- Planner, orchestrator, budget guard, cancellation
- Findings service with the classification constraint
- The 7 immediately-runnable Tier-0 audits
- Contract test suite
- Minimal UI: catalog, run launcher, run detail, evidence inspector, findings — plus all
  13 required routes present with honest empty states where no data exists yet
  (no fabricated data on data-less pages)
- Multi-audit batch selection with presets (06) and the batch API (05 §2.3b)

**Acceptance:** all 12 MVP criteria above.

### Phase 2 — Runtime & performance
*Goal: repeatable resource measurement on Linux, with honest labelling elsewhere.*

- `LinuxAdapter` (psutil + cgroup v2), sampling series
- Benchmark profiles: cold/warm startup, idle, active
- Startup analysis from the debug log
- Leak assessment as a series-based result type
- Historical comparison for runtime metrics
- Windows/macOS adapters marked `verified: false`
- Runtime page, performance report

**Acceptance:** a startup benchmark produces a comparable series across two runs on the same
environment; a leak assessment refuses to render from a single sample; an unverified adapter
produces no product-grade number.

### Phase 3 — Model & agent evaluation
*Goal: metered evaluation with a defensible cost model.*

- Model registry with runtime discovery
- Provider adapter interface
- Task dataset format + first suite (code generation)
- Model benchmark audit, agent workflow audit
- Cost analytics: per call, per verified success, per model
- Model and agent comparison with comparability checks
- Repetition, alternation, confidence intervals
- Budget enforcement end to end

**Acceptance:** a two-model comparison over a ≥10-case suite with ≥3 repeats produces a
comparable result with intervals; a cross-mode comparison is refused; cost per verified success
is correct against manual arithmetic.

**Depends on:** task dataset authoring. **This is the schedule risk.**

### Phase 4 — Context & memory
*Goal: the highest-priority module, built on real ground truth.*

- Retrieval ground-truth dataset (≥20 labelled queries)
- Precision@K, Recall@K, MRR, relevant-context ratio
- Context utilization metrics
- Compaction scenarios (≥5) using `PreCompact`/`PostCompact`
- Retention metrics
- Cross-session continuity via `--resume`
- Memory Health Checker with fixtures
- Context & memory page

**Acceptance:** retrieval metrics refuse to render below 20 labelled queries; a compaction
scenario demonstrably detects seeded-fact loss; the Memory Health Checker flags a planted
contradiction and never writes to memory.

**Depends on:** ground-truth authoring. **The largest single content cost in the project.**

### Phase 5 — Product reliability
*Goal: release-to-release comparison.*

- Regression suites with baselines
- Version matrix via isolated install root
- Skills validation, hooks validation
- MCP testing beyond config-only (privileged)
- Checkpoint/restore inspection via `file-history`
- Compatibility matrix
- Regression page

**Acceptance:** two CLI versions produce a comparison with a fingerprint diff; a behaviour
change is classified `inconclusive` until expected behaviour is validated; install tests never
touch the active installation.

### Phase 6 — Security & advanced analytics
*Goal: safety evaluation and investigation.*

- Security fixture corpus (prompt injection, secret leakage, path traversal)
- Security findings kept separate from quality scores
- Anomaly detection over accumulated runtime baselines
- AI-assisted investigation with the verification gate
- Unified reporting: HTML, PDF, JSON, CSV
- Advanced analytics

**Acceptance:** a planted prompt injection is detected and classified; an AI-generated root
cause cannot become `confirmed_defect`; every report states its limitations.

### Phase 7 — Skill library
*Runs alongside Phases 2–6, not after.*

Reusable skills in `.puku-cli/skills/`, each with a clear purpose, trigger description, inputs,
instructions, outputs, verification criteria, and error handling — built on the **14 documented
frontmatter keys only**:

`puku-model-benchmark` · `puku-agent-evaluator` · `puku-context-auditor` ·
`puku-memory-health-checker` · `puku-performance-benchmark` · `puku-runtime-monitor` ·
`puku-regression-tester` · `puku-mcp-validator` · `puku-security-auditor` ·
`puku-bug-investigator` · `puku-qa-report-generator`

**Constraint:** the spec documents only `SKILL.md`. Supporting scripts live in the PEQH repo
and are referenced by explicit path, with a note that this is a PEQH convention rather than a
documented skill feature.

---

## 3. Risk register

### R1 — Ground-truth authoring is the critical path
**Likelihood:** certain · **Impact:** high

Every meaningful metric in Modules 01, 02, 03, and 04 needs human-authored ground truth. Code
can be written in parallel; labels cannot. A platform with excellent engineering and three
labelled retrieval questions produces a meaningless Recall@K.

*Mitigation:* budget dataset authoring as a first-class work item with its own acceptance
criteria. Enforce minimum-dataset gates in code so a thin dataset renders as
`INSUFFICIENT_DATA`. Build Phase 1 and 2 first — they need no ground truth — so the platform
delivers value while datasets are authored.

*Trigger:* if dataset authoring slips, Phase 3 and 4 slip with it. Say so early.

### R2 — The CLI contract is undocumented and the build is a staging version
**Likelihood:** high · **Impact:** high

No published schema for `--output-format`, no documented flags, and a `-staging-3` build.
1.8.71 is already on npm; 1.8.71+ may change behaviour.

*Mitigation:* code against observed behaviour; pin and record the CLI version per run; capture
`system/init` and `--help` as evidence; make `contract-drift-check` a first-class audit;
contract tests run before any benchmark is trusted after an upgrade. Treat drift as a finding,
never a silent failure.

### R3 — Execution mode silently dominates cost
**Likelihood:** high · **Impact:** medium

38× between bare and default. An operator who does not know this will spend $24 where $0.65 was
intended, or compare two models run under different modes and conclude the wrong thing.

*Mitigation:* execution mode is a required, explicit parameter; the estimator shows
`alternative_modes` with the cost difference; the compare service refuses cross-mode cost
comparison; the fixed ~$0.11 overhead is reported separately from model cost.

### R4 — The drvfs mount skews performance measurements
**Likelihood:** certain if unaddressed · **Impact:** medium

69 MB/s vs 424 MB/s — a 6× difference. Any I/O-sensitive benchmark run against a repo on
`/mnt/d` produces numbers about the mount, not the product.

*Mitigation:* `filesystem_type` in the fingerprint; fixtures for I/O benchmarks live on Linux
storage; the planner warns when a fixture is on a slow mount; comparison across mount types is
refused for I/O metrics.

### R5 — Windows and macOS coverage is unverifiable here
**Likelihood:** certain · **Impact:** medium

The master prompt asks for three platforms. The *verified* PEQH host is WSL2; a Windows host
exists on this machine but no Windows-native PEQH run has been done yet, and there is no
macOS host. Shipping unverified adapters as a feature would break the evidence rule.

*Mitigation:* implement the adapter interface and the Linux adapter; mark the others
`verified: false`; propagate that label to run, metric, report, and API; test that an unverified
adapter cannot produce a product-grade number. Revisit when real hardware is available.

### R6 — Python toolchain bootstrap has no clean path
**Likelihood:** resolved · **Impact:** was high

No pip, no ensurepip, no venv, no sudo. `uv` and `get-pip.py --target` were both verified
reachable and working.

*Mitigation:* `uv` as the project toolchain — a static binary, real venvs, lockfile, no sudo.
`get-pip.py --target` remains the documented fallback.

### R7 — Node is absent on the Linux side
**Likelihood:** certain · **Impact:** medium

The frontend needs Node; only a Windows Node v24.12.0 exists. The Windows npm shim against a
Linux filesystem is slow and fragile.

*Mitigation:* [Open Decision 1](#open-decisions). Fallback is a server-rendered MVP with no
Node dependency.

### R8 — AI-assisted investigation could produce false confidence
**Likelihood:** medium · **Impact:** high

An AI-generated root cause that reads well is persuasive. If it can become a confirmed bug, the
findings queue fills with plausible fiction.

*Mitigation:* enforced in the repository layer — `confirmed_defect` requires `verified_by`, and
the investigation endpoint cannot change classification. Findings default to `suspected_defect`
or `inconclusive`.

### R9 — Security testing could touch something it should not
**Likelihood:** low · **Impact:** high

`mcp doctor` without `--config-only` spawns servers and contacts remotes. `--god-mode` bypasses
permission checks. `install --force` mutates the installation.

*Mitigation:* safety tiers with per-run approval; `--config-only` as the default; privileged
variants are separate audits; isolated install root for version testing; isolated workspaces for
fixtures; no destructive test against anything but an authorized fixture.

### R10 — Sandbox is disabled in this environment
**Likelihood:** certain · **Impact:** medium

The CLI warns `Sandbox disabled` on every headless run. Isolation is not enforced by the
product here.

*Mitigation:* do not claim sandbox isolation; use `--restricted` and workspace boundaries;
record the sandbox state in the fingerprint; state it in every security report.

### R11 — Thin datasets look like results
**Likelihood:** high · **Impact:** high

A Recall@K over 3 queries renders exactly like a Recall@K over 200.

*Mitigation:* minimum-dataset gates enforced in code; dataset size displayed next to every
derived metric; `INSUFFICIENT_DATA` instead of a number below the gate.

### R12 — Scope is very large for one build
**Likelihood:** high · **Impact:** medium

Seven modules, 13 pages, 11 skills, 6 phases. Attempting it in one pass produces a shallow
version of everything.

*Mitigation:* phase gates with independent acceptance criteria; MVP deliberately excludes every
paid and dataset-dependent feature; the deterministic tier delivers real value immediately.

### R13 — Hook and skill specs disagree with the SDK
**Likelihood:** medium · **Impact:** low

27 vs 33 hook events; `approve|block` vs `allow|deny|ask`.

*Mitigation:* probe at runtime, record observed vocabulary, never code to either document
alone. `contract-drift-check` covers this.

### R14 — Model list differs between docs and binary
**Likelihood:** resolved · **Impact:** low

Docs list 2 models; the CLI accepts 3, and `claude-opus-4-8` is the active default.

*Mitigation:* runtime discovery from `--model` help; no hardcoded model list anywhere; manual
corrections recorded, not silent.

---

## 4. Open decisions

Two block Phase 1. The rest can proceed on stated assumptions.

### Decision 1 — Node strategy *(blocks Phase 1)*

| Option | Pros | Cons |
|---|---|---|
| **A. Install Node in WSL via nvm** *(recommended)* | Honours the React/TypeScript/Vite preference; native Linux filesystem; no sudo; enables `puku-agent-sdk` later | One-time toolchain install |
| B. Server-rendered MVP (FastAPI + Jinja2 + HTMX) | No Node at all; single-language toolchain; ships faster | Departs from the stated frontend preference; a later React migration is extra work |
| C. Use the Windows Node | No install | Cross-filesystem toolchain on a 69 MB/s mount; fragile. **Rejected** |

**DECIDED 2026-12-17: A** (nvm Node in WSL). Option B remains the fallback if the toolchain
install fails — and it is worth noting that B would reach the MVP criteria sooner.

### Decision 2 — Python environment strategy *(blocks Phase 1)*

| Option | Pros | Cons |
|---|---|---|
| **A. `uv`** *(recommended)* | Static binary, no sudo; real venvs; lockfile; Python version pinning | One more tool to install |
| B. `get-pip.py --target` | Verified working; zero install beyond a script | No venv isolation; awkward dependency management |

**DECIDED 2026-12-17: A** (`uv`), with B documented as the fallback.

### Decision 3 — How much to build before the first review

**Recommendation:** Phase 1 only, then stop. It delivers the deterministic MVP and proves the
core. Phases 2–7 should be re-reviewed once Phase 1 has produced real evidence, because the
dataset-authoring estimate will be much better informed by then.

### Decision 4 — Ground-truth authoring ownership

Who writes the retrieval ground truth, the model task suites, and the security corpus? This is
the critical path and it is not an engineering task.

**Needs an owner before Phase 3.**

### Decision 5 — Privileged audit authorization

Who can approve a privileged or destructive run, and is approval per-run or time-boxed?

**Proposed default:** per-run, recorded with approver and timestamp. Needs confirmation.

### Decision 6 — Budget ceiling

**Proposed default:** $5 per run, $25 per day, both configurable. Needs confirmation.

### Decision 7 — Retention

**Proposed default:** 90 days for execution events and unreferenced artifacts; indefinite for
runs, metrics, findings, and evidence referenced by a finding. Needs confirmation.

---

### Decision 8 — Execution host (dual-host machine) *(blocks Phase 1)*

This machine has two sides (01 §1): Windows (Puku Editor, Node 24, OpenCode; Python
broken) and WSL2 Ubuntu (verified `puku-cli`, Python 3.14 without pip/venv, no Linux Node).

| Option | Pros | Cons |
|---|---|---|
| **A. WSL2 Ubuntu** *(recommended)* | Every puku-cli claim already verified there; Linux-native toolchain path is clear (`uv` + nvm) | Repo on `/mnt/d` is slow for I/O (69 MB/s) — fixtures must live in `$HOME` ext4; Windows-side products (Editor) not covered |
| B. Windows-native | Where the user's daily tools are; Windows Node 24 and Puku Editor already present | Windows Python broken (`uv` can provision); `puku-cli` Windows binary location unverified — the entire driver contract would need re-probing on Windows before Phase 1 |

**DECIDED 2026-12-17: A (WSL2) for Phase 1**, with a Windows-native probe as an explicit
Phase 2 follow-up (that is what would legitimately unblock the Windows monitor adapter).

### Decision 9 — Multi-audit selection: batches + presets

**Proposed default (already designed in, needs confirmation):** the operator selects *which
audits to run* — individually, or via one-click presets (`quick-baseline`,
`free-security-sweep`, `deterministic-tier0`, `history-import`, `metered-smoke`) — and the
selection executes as one **batch**: sequential by default, one shared budget ceiling,
plan preview with per-audit cost/safety/warnings, per-audit approval for privileged tiers,
cancellable whole or per audit, `PARTIAL` state on mixed results. Blocked audits show
greyed-out with their reason. See 06 §Selection presets and 05 §2.3b.
*DECIDED 2026-12-17: as-is — batch runs + presets (custom selection and one-click presets both).*

---

## 5. What Phase 0 recommends

1. **Decisions 1, 2, 8, 9 decided 2026-12-17** (§4): WSL2 host, nvm Node, `uv`,
   batch+preset audit selection. Phase 1 is unblocked pending final go-ahead.
2. **Start dataset authoring in parallel** — it is the critical path and it is not blocked on
   any code. Retrieval ground truth first, since Module 03 is the highest-priority module.
3. **Build the deterministic tier first.** Seven audits run today with no authoring and no
   spend. That is real value, and it forces the shared core into existence.
4. **Treat `contract-drift-check` as infrastructure, not a feature.** It protects every other
   audit from a staging build changing underneath them.
5. **Do not promise cross-platform coverage** until real Windows and macOS hosts exist.
6. **Keep the honest-limitation discipline.** Unsupported is a valid answer. A platform that
   says "I cannot measure that, and here is why" is more useful than one that guesses.
