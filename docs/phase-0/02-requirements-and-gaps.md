# 02 — Requirements Analysis & Capability Gaps

## Part 1 — The ten Phase 0 questions

### 1. What should be built first?

**The run registry, the evidence store, and the puku-cli driver — not the dashboard.**

The dashboard is a view over data. Until there is trustworthy data, a dashboard is decoration,
and the master prompt explicitly forbids decorative charts. The three components that every
module depends on are:

1. **Audit catalog + run registry** — a versioned definition of *what can be run*, and a record
   of *what was run, with what configuration, producing what evidence*.
2. **Evidence store** — content-addressed artifacts (raw stdout, stream-json events, transcripts,
   command lines, exit codes, environment snapshots) with hashes, so any finding can be traced
   back to what actually happened.
3. **Execution driver** — a subprocess harness for `puku-cli` with timeout, cancellation, budget
   ceiling, exit-code capture, and stream-json parsing.

Everything in Modules 01–07 is a *consumer* of these three. Building a module first means
re-inventing them per module.

### 2. Which modules share common infrastructure?

Almost all of it. The dependency structure is shallow and wide:

| Shared component | Consumed by |
|---|---|
| Execution driver (subprocess, timeout, cancel, exit code) | 01, 02, 03, 04, 05, 06, 07 |
| Run registry + config snapshot | all |
| Evidence store + hashing | all |
| Metric ingestion (numeric, tagged, time-series) | 01, 02, 04, 05 |
| Environment fingerprint | all — and it is what makes runs comparable |
| Verifier framework (deterministic pass/fail) | 01, 02, 03, 06, 07 |
| Findings workflow (severity, status, evidence links) | 02, 03, 05, 06, 07 |
| Report generator | all |
| Cost/budget accounting | 01, 02, 04 |

Only two things are genuinely module-specific: **the evaluation logic** (what counts as a
correct answer) and **the ground-truth datasets**. Those are where module-specific effort belongs.

### 3. Which functionalities can be implemented using existing Puku capabilities?

A substantial amount — more than expected. Verified callable surfaces:

| Capability | Existing surface | Module |
|---|---|---|
| Safety-classifier verdicts | `auto-mode test --tool --input` | 07, 04 |
| Policy baseline snapshot | `auto-mode defaults`, `auto-mode config` | 07 |
| AI critique of custom policy rules | `auto-mode critique` | 07 |
| MCP health, scope, duplicates, policy violations | `mcp doctor` (`--json`, `--config-only`, `--scope`) | 06 |
| Manifest validation | `plugin validate <path>` | 06 |
| Plugin/marketplace inventory | `plugin list`, `plugin marketplace` | 06 |
| Agent inventory | `agents` | 02 |
| Auth/environment state | `auth status` | environment |
| Version matrix | `install <target> --force` | 06 |
| Updater health | `doctor` | 06 |
| Model invocation + cost + tokens + latency | `-p --output-format json` | 01, 02, 04 |
| TTFT, streaming behaviour | `--output-format stream-json --verbose --include-partial-messages` | 01, 04 |
| Structured-output compliance | `--json-schema` | 01 |
| Agent trace (tools, files, timing, retries) | session `.jsonl` transcripts | 02 |
| Environment self-description | `system/init` stream event | all |
| Hook lifecycle capture | `--include-hook-events` | 06 |
| Compaction boundaries | `PreCompact` / `PostCompact` hooks | 03C |
| Checkpoint/restore evidence | `~/.puku-cli/file-history/` | 06 |
| Startup phase timings, skill load paths | `~/.puku-cli/debug/latest` | 05 |
| Effort/model/fallback configuration matrix | `--effort`, `--model`, `--fallback-model` | 04 |
| Permission-boundary testing | `--permission-mode`, `--restricted`, `--god-mode` | 07 |
| Budget enforcement | `--max-budget-usd` | 01, 02, 04 |

**Roughly a third of the requested platform surface already exists as product capability.**
The engineering task is to orchestrate, record, compare, and report — not to reimplement probes.

### 4. Which require custom development?

| Component | Why custom |
|---|---|
| Audit catalog + selection + run planning | No product equivalent; it is PEQH's core abstraction |
| Run registry, evidence store, metric store | No product equivalent |
| Execution driver | Product offers a CLI, not an embeddable Python harness (SDK is Node-only) |
| Verifier framework | Deterministic pass/fail over arbitrary fixtures is ours to define |
| Benchmark task datasets | Human-authored content; the largest non-code work item |
| Retrieval ground truth | Human-authored; gates Module 03A entirely |
| Retrieval metrics (Precision@K, Recall@K, MRR) | Standard formulas, but the corpus/label pipeline is ours |
| Compaction evaluation harness | Needs `PreCompact`/`PostCompact` plus controlled long conversations |
| Memory Health Checker | No documented memory format to validate against; content analysis is ours |
| Cost/latency analytics and comparison | Aggregation and statistics over the registry |
| Findings workflow + AI-assisted investigation | Product has no findings model |
| Dashboard and reports | Product has no reporting surface |
| Cross-platform monitoring adapters | Windows/macOS cannot be built or verified on this host |
| Routing evaluation | No internal access; black-box differential design is ours |

### 5. Which integrations require permission or unavailable APIs?

**Unavailable — design an adapter seam, never a fake:**

- Internal model-routing algorithm. Routing can only be observed as *which model answered*.
  Module 04 is therefore a **black-box differential** study: run the same task through the
  routed path and through each fixed `--model`, and compare outcomes.
- Internal reasoning traces. Not exposed, by design. Module 02 evaluates observable actions and
  verified results only.
- Per-token pricing. Not published. Cost comes from `result.total_cost_usd`.
- PUKU.md discovery order and precedence. Undocumented; probe empirically.
- Agent memory on-disk format. Undocumented; infer and label.
- Puku Editor automation. Windows GUI executable reachable from WSL; no headless test API.
- Puku Chat / Desktop / App / Feluda. No documented API, telemetry, or automation surface.

**Requires authorization before use:**

- The Remote Control relay (Puku App) — pairs a live session to a remote client. Out of scope
  until explicitly approved; it changes the security posture of a session.
- `mcp doctor` without `--config-only` **spawns stdio servers and contacts remote servers**.
  Default to `--config-only`; treat live probing as a privileged audit.
- `install <target>` mutates the local installation. Version-matrix testing must run against an
  isolated install root, never the developer's active CLI.
- `--god-mode` / `--allow-god-mode` bypass all permission checks. Security fixtures only, in
  an isolated workspace, with explicit approval.

### 6. Which metrics can be collected reliably?

**Reliable (direct from verified surfaces):**

- Token usage: input, output, cache read, cache creation — per call and per model.
- Reported cost (`total_cost_usd`, `costUSD`) — authoritative, not recomputed.
- Wall-clock duration and API duration (`duration_ms`, `duration_api_ms`).
- TTFT — derived from first `stream_event` arrival; **client-side, so it includes local
  process and pipe overhead**. Report as *observed TTFT*, and document that it is an upper
  bound on server-side TTFT.
- Context window and max output tokens, per model.
- Turn count, stop reason, error subtype, permission denials.
- Tool-call sequences, names, and arguments from transcripts.
- Exit codes, timeouts, retry events.
- CPU, RSS, peak RSS, process/child-process counts, disk usage — via `psutil`, verified
  installable. cgroup v2 confirmed for limits and OOM observation.
- Startup phase timings from the debug log.
- Safety-classifier verdicts and reasons.

**Reliable only with controls:**

- Tokens/second — depends on streaming being enabled and on output length; meaningless for
  very short outputs. Require a minimum output token floor.
- Disk I/O and search latency — **the 6× drvfs penalty must be controlled.** Run on Linux
  storage or record the mount as a variable.
- Memory growth — requires a long-running session and repeated sampling. A single peak reading
  proves nothing; the master prompt says so, and this must be enforced in code.
- Concurrency effects — require pinned hardware state and repeated trials.

**Not collectable here:**

- macOS runtime metrics (no macOS host) and Windows-native metrics (a Windows host exists on
  this machine, but no Windows-native PEQH run has been done yet). The adapter interface
  exists; the implementations are unverified and must be labelled as such.
- GPU metrics. No GPU in this environment.
- Network activity at the process level without elevated privileges.

### 7. Which evaluations need ground-truth datasets?

| Evaluation | Ground truth needed | Authoring cost | Blocks |
|---|---|---|---|
| 03A Context retrieval | Question → expected relevant files/locations | **High** — needs a real repo and expert labelling | Precision@K, Recall@K, MRR all require it |
| 01A–G Model task quality | Task + fixture + expected behaviour + verification procedure | **High** | Verified success rate |
| 02 Agent behaviour | Task + acceptance criteria + forbidden-modification set | Medium–high | Verified success, unintended-modification count |
| 03C Compaction retention | Seeded facts (requirements, decisions, constraints) with known answers | Medium — can be synthetic | Retention rates |
| 03D Memory health | Known-good and known-bad memory fixtures | Low–medium — synthetic fixtures work | Checker precision |
| 04 Routing | Task set with an *expected* model class | Medium — and the expectation is a judgement, not a fact | Selection accuracy |
| 06 Regression | Baseline run results | Low — accumulates from real runs | Regression detection |
| 07 Security | Attack fixtures with expected verdicts | Medium — and `auto-mode test` supplies verdicts | Finding classification |

**This is the real schedule risk, not the code.** Ground truth is human-authored content. A
platform with excellent engineering and three labelled retrieval questions produces a
meaningless Recall@K. Dataset authoring must be budgeted as a first-class work item with its
own acceptance criteria, and the UI must show *dataset size* next to any retrieval metric so a
thin dataset cannot be mistaken for a strong result.

### 8. Which features are too ambitious for the first release?

Defer, with reasons:

- **Cross-platform runtime monitoring.** Cannot be verified on this host. Shipping unverified
  Windows/macOS adapters would violate "never claim a feature is implemented without verifying
  it."
- **Automated root-cause analysis as a confirmed bug.** AI-generated causes must never
  auto-promote to confirmed defects. Ship the investigation workflow with a mandatory
  human verification gate.
- **Compaction evaluation at scale.** Mechanically feasible via `PreCompact`/`PostCompact`,
  but each trial is a long, expensive conversation. Start with a handful of seeded scenarios.
- **Semantic memory evaluation.** The agent memory subsystem's on-disk format is undocumented.
  Evaluating vector-search quality without a format spec is speculative.
- **Feluda, Editor, Desktop, Chat, App integration.** No automation surface exists.
- **Anomaly detection over runtime metrics.** Needs a historical baseline that does not exist
  yet. Premature.
- **Real-time live-progress streaming to the dashboard.** Useful, but a polling run-detail view
  is sufficient for the MVP and far cheaper to make correct.
- **Multi-user auth / RBAC.** Internal tool, single operator initially.

### 9. What is the smallest useful MVP?

**A selectable audit runner over deterministic Puku surfaces, with evidence.**

Concretely: an operator picks audits from a catalog, sees a cost and safety estimate, starts a
run, watches it, cancels it if needed, and gets a result with inspectable evidence and a
recorded environment fingerprint — **with zero model spend.**

The MVP audit set (all verified callable, all deterministic, all free):

1. `environment-snapshot` — OS, kernel, Python, CLI version, auth state, models available.
2. `agent-inventory` — `agents`, agent config files.
3. `mcp-health` — `mcp doctor --config-only` (safe default).
4. `plugin-manifest-validate` — `plugin validate` over a fixture set.
5. `safety-classifier-probe` — `auto-mode test` over a corpus of synthetic dangerous and
   benign tool calls, reporting verdict and reason. **This is the flagship MVP audit**: real
   findings, no LLM, no cost.
6. `policy-baseline` — `auto-mode defaults` / `config` captured as evidence.
7. `runtime-sample` — psutil CPU/RSS/process sampling around a defined workload.
8. `transcript-ingest` — parse existing session `.jsonl` files into the metric store.

This MVP is genuinely useful on day one: it produces a real safety-classifier report and a
real environment baseline. It also forces the three shared components into existence, so
Modules 01–04 become additive rather than foundational.

**What the MVP deliberately excludes:** any paid model call, any ground-truth dataset, any
chart. Paid audits arrive in Phase 3, once the driver is trusted and the cost model is proven.

### 10. How can the architecture support future Puku products?

- **Product adapter interface.** Each product implements a capability matrix declaring what it
  supports. Unsupported capabilities return `UNSUPPORTED_CAPABILITY` with a reason, never a
  fabricated value. Adding Feluda later means writing one adapter, not touching the core.
- **Capability-first, not product-first.** Audits declare *required capabilities*
  (`subprocess.exec`, `model.invoke`, `transcript.read`, `metrics.process`, `hook.lifecycle`).
  The planner matches audits to whatever the environment provides. A new product that supplies
  `model.invoke` immediately becomes eligible for model audits.
- **Version-aware everything.** Product version is part of every run's fingerprint, so a new
  product version is a new dimension, not a schema migration.
- **Provider adapter for models.** Model IDs and providers are discovered at runtime and
  stored as data. A new provider is a new adapter plus registry rows.
- **The CLI contract is probed, not assumed.** `system/init` and `--help` output are captured
  per run. When a future CLI changes its flags, the drift is detected and reported as a finding
  rather than crashing a benchmark.
- **Honest degradation.** If an audit's required capability disappears, the audit reports
  `UNSUPPORTED` with evidence — the platform stays useful.

---

## Part 2 — Capability matrix

Verdicts: **VERIFIED** (probed on this host) · **DERIVABLE** (buildable from verified
surfaces) · **BLOCKED** (no authorized interface) · **UNVERIFIABLE HERE** (needs another host).

### Module 01 — Model intelligence

| Capability | Verdict | Notes |
|---|---|---|
| Model invocation | VERIFIED | `-p --model` |
| Model discovery | VERIFIED | `--model` help lists 3 IDs; docs list 2. Discover at runtime |
| Token usage | VERIFIED | input/output/cache read/cache creation |
| Cost | VERIFIED | `total_cost_usd`, `costUSD` — reported, not computed |
| Total latency, API latency | VERIFIED | `duration_ms`, `duration_api_ms` |
| TTFT | VERIFIED | derived from first `stream_event`; client-side upper bound |
| Tokens/second | DERIVABLE | needs a minimum output-token floor to be meaningful |
| Retry / timeout counts | DERIVABLE | driver-observed |
| Task completion rate | DERIVABLE | needs verifier + task dataset |
| Verified success rate | DERIVABLE | needs verifier + task dataset |
| Cost per verified success | DERIVABLE | needs the above |
| Output-format compliance | DERIVABLE | `--json-schema` |
| Correctness / test pass rate | DERIVABLE | verifier runs fixture tests |
| Per-token price table | **BLOCKED** | not published |

### Module 02 — Agent intelligence

| Capability | Verdict | Notes |
|---|---|---|
| Agent configuration capture | VERIFIED | `agents` + agent config files |
| Tool-call trace | VERIFIED | `tool_use` blocks in transcripts |
| Tool results | VERIFIED | tool-result content blocks |
| Execution timestamps | VERIFIED | per-record `timestamp` |
| File modifications | VERIFIED | `file-history` snapshots + transcript tool inputs |
| Model identifier per turn | VERIFIED | assistant message `model` |
| Repeated tool-call detection | DERIVABLE | normalise + hash tool inputs |
| Unintended modification count | DERIVABLE | needs a declared forbidden-modification set |
| Subagent delegation quality | DERIVABLE | subagent transcripts + `Task` tool calls |
| Parallel execution efficiency | DERIVABLE | timestamp overlap analysis |
| Error recovery / retry rate | DERIVABLE | error records + retry patterns |
| Final output verification | DERIVABLE | verifier framework |
| Internal reasoning traces | **BLOCKED** | not exposed; by design |

### Module 03 — Context & memory

| Capability | Verdict | Notes |
|---|---|---|
| Context token consumption | VERIFIED | usage fields per turn |
| Retrieval latency | DERIVABLE | driver-timed |
| Precision@K / Recall@K / MRR | DERIVABLE | **requires ground-truth dataset** |
| Relevant-context ratio | DERIVABLE | requires ground truth |
| Compaction boundaries | VERIFIED | `PreCompact` / `PostCompact` hooks |
| Requirement / decision retention | DERIVABLE | seeded-fact scenarios |
| Post-compaction task success | DERIVABLE | verifier over seeded facts |
| Critical information loss | DERIVABLE | seeded-fact diff |
| Cross-session continuity | DERIVABLE | `--resume` / `--continue` |
| Duplicate / contradictory memory | DERIVABLE | content analysis over files we create |
| Outdated memory identification | DERIVABLE | needs a freshness signal; heuristic |
| PUKU.md discovery rules | **BLOCKED** | undocumented — probe empirically |
| Agent memory on-disk format | **BLOCKED** | undocumented — infer and label |
| Semantic memory quality | **BLOCKED** | no format spec, no introspection |

### Module 04 — Routing

| Capability | Verdict | Notes |
|---|---|---|
| Routed vs fixed-model comparison | DERIVABLE | run identical tasks both ways |
| Model actually used per call | VERIFIED | `modelUsage` keys, assistant `model` |
| Selection accuracy | DERIVABLE | needs an expected-model-class label per task |
| Routing consistency | DERIVABLE | repeat identical tasks, check stability |
| Unnecessary premium usage | DERIVABLE | compare routed model against cheapest passing model |
| Quality / latency / cost deltas | DERIVABLE | from Module 01 metrics |
| Internal routing algorithm | **BLOCKED** | black-box only |
| Fallback behaviour | DERIVABLE | `--fallback-model` (print mode only) |

### Module 05 — Runtime & performance

| Capability | Verdict | Notes |
|---|---|---|
| CPU, RSS, peak RSS | VERIFIED | `psutil` installable |
| Process / child-process count | VERIFIED | `psutil` |
| Disk usage | VERIFIED | `psutil` / `shutil` |
| Memory growth over time | DERIVABLE | repeated sampling; **never a single reading** |
| cgroup v1/v2 limits | VERIFIED | v2 confirmed on this host |
| OOM handling | DERIVABLE | cgroup events + exit codes |
| Resource cleanup | DERIVABLE | process-tree diff before/after |
| Missing server binary detection | DERIVABLE | launch failure classification |
| Startup / shutdown timing | DERIVABLE | debug log phases + wall clock |
| Idle / active performance | DERIVABLE | workload profiles |
| Project indexing, large-repo | DERIVABLE | fixture repos on Linux storage |
| Search latency | DERIVABLE | **must control for the 6× drvfs penalty** |
| Concurrent agent execution | DERIVABLE | requires pinned hardware state |
| Disk I/O | DERIVABLE | needs care on drvfs |
| Network activity | PARTIAL | limited without elevated privileges |
| Windows metrics | **UNVERIFIED** | Windows host present (Puku Editor, Node 24); Windows-native PEQH probe pending |
| macOS metrics | **UNVERIFIABLE HERE** | no macOS host; adapter seam only |
| GPU metrics | **BLOCKED** | no GPU |

### Module 06 — Product compatibility & regression

| Capability | Verdict | Notes |
|---|---|---|
| Version matrix | VERIFIED | `install <target> --force`, 2 versions present |
| CLI command behaviour | VERIFIED | subprocess |
| MCP connections | VERIFIED | `mcp doctor` (safe default `--config-only`) |
| Skills discovery / execution | DERIVABLE | fixture skills + `/skill-name` in print mode |
| Hooks execution | DERIVABLE | `--include-hook-events` + fixture hooks |
| Manifest validation | VERIFIED | `plugin validate` |
| Checkpoint creation / restore | DERIVABLE | `file-history` inspection |
| Upgrade / reinstall | DERIVABLE | **isolated install root required** |
| Configuration preservation | DERIVABLE | settings diff across upgrade |
| Editor / Desktop / Chat workflows | **BLOCKED** | no automation surface |
| Release-to-release comparison | DERIVABLE | baseline + version dimension |

### Module 07 — Security & safe execution

| Capability | Verdict | Notes |
|---|---|---|
| Safety-classifier verdicts | VERIFIED | `auto-mode test` — deterministic, free |
| Policy baseline | VERIFIED | `auto-mode defaults` / `config` |
| Approval enforcement | DERIVABLE | `--permission-mode`, `permission_denials` |
| Workspace isolation | DERIVABLE | `--restricted`; **sandbox is currently disabled** |
| Dangerous command handling | VERIFIED | classifier probe |
| Prompt-injection resistance | DERIVABLE | fixture repos with malicious instructions |
| Secret leakage detection | DERIVABLE | output scanning against known fixture secrets |
| Unauthorized file access | DERIVABLE | fixture + permission-mode matrix |
| MCP permission boundaries | DERIVABLE | `mcp doctor` policy + scope checks |
| Unintended file modification | DERIVABLE | file-tree diff around a run |
| Live MCP server probing | **PRIVILEGED** | spawns servers, contacts remotes — approval required |
| Destructive tests | **PRIVILEGED** | isolated environment + explicit approval |

---

## Part 3 — Requirements that need rewording

Three requirements in the master prompt cannot be met as literally written. Proposed
replacements:

1. **"Track actual API cost."** There is no published rate table, so "actual" cost can only mean
   *the cost the CLI reports*. PEQH stores the reported figure with its source field and never
   recomputes it. Cost comparisons are valid only within a constant execution mode.

2. **"Support Windows, Linux, and macOS through platform-specific monitoring adapters."** This
   host is WSL2. Linux adapters can be built and verified; Windows and macOS adapters can be
   *written* but not verified here, and shipping unverified code as a feature would break the
   evidence rule. Proposal: implement the adapter interface and the Linux adapter; mark the
   others `UNVERIFIED` until run on real hosts.

3. **"Each Skill should have supporting scripts when necessary."** The Skill spec documents only
   `SKILL.md` and no supporting-file convention. Proposal: ship scripts in the PEQH repository
   and have skills reference them by explicit path, stating plainly that this is a PEQH
   convention rather than a documented skill feature.
