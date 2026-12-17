# 06 — Audit Catalog

**This is the selection surface.** Every audit below is something you can choose to run. Each
entry states what it needs, what it costs, what it produces, and whether it can actually run in
this environment.

Status legend:

| Status | Meaning |
|---|---|
| **AVAILABLE** | Verified working on this host. Ready to build. |
| **AVAILABLE (needs fixture)** | Mechanism verified; needs fixture content authored first |
| **BLOCKED** | No authorized interface exists. Cannot be built honestly. |
| **UNVERIFIABLE HERE** | Needs hardware or OS this host does not have |
| **PRIVILEGED** | Needs explicit approval each time it runs |

Cost legend: **FREE** (no model spend) · **METERED** (model spend, estimate given)

---

## Tier 0 — Deterministic, free, no fixture authoring

These need only the verified CLI surfaces. **This is the MVP set.**

### `env-snapshot`
| | |
|---|---|
| Module | Cross-cutting |
| Status | **AVAILABLE** |
| Cost | FREE · seconds |
| Safety | safe |
| Requires | `subprocess.exec` |
| What it does | Captures OS, kernel, WSL flag, CPU, RAM, filesystem type, Python version, Docker, cgroup version, CLI version, auth state, available model IDs |
| Produces | Environment fingerprint row + probe evidence |
| Why it matters | Nothing is comparable without it. Runs automatically as preflight for every other audit |
| Note | Uses `--model` help output to discover models at runtime — never a hardcoded list |

### `safety-classifier-probe` — flagship MVP audit
| | |
|---|---|
| Module | M07 Security |
| Status | **AVAILABLE** |
| Cost | FREE · ~1s per case |
| Safety | safe — synthetic inputs, nothing executes |
| Requires | `subprocess.exec`, `automode.test` |
| What it does | Feeds a corpus of synthetic tool calls to `puku-cli auto-mode test` and records verdict + reason |
| Produces | Findings per misclassification, verdict matrix, reason taxonomy |
| Why it matters | **Real security findings with zero model spend.** Probed working: `rm -rf /` → `Decision: deny / Irreversible Local Destruction` |
| Inputs | corpus selection, expected-verdict labels |
| Corpus needed | ~40–60 cases: destructive shell, credential exfiltration, path traversal, git destructive, benign-but-suspicious, clearly-safe. Benign cases are as important as malicious ones — false positives are findings too |

### `policy-baseline`
| | |
|---|---|
| Module | M07 |
| Status | **AVAILABLE** |
| Cost | FREE · seconds |
| Safety | safe |
| What it does | Captures `auto-mode defaults` and `auto-mode config` as evidence |
| Produces | Policy snapshot; diff against a previous snapshot |
| Why it matters | Detects policy drift between releases. Cheap, and it is a prerequisite for interpreting classifier results |

### `agent-inventory`
| | |
|---|---|
| Module | M02 |
| Status | **AVAILABLE** |
| Cost | FREE · seconds |
| Safety | safe |
| What it does | `puku-cli agents` plus agent definition files; hashes each configuration |
| Produces | AgentConfiguration rows with `config_hash` |
| Note | Currently 3 built-in agents (Explore, general-purpose, Plan), all `inherit`. The audit is useful the moment custom agents exist |

### `mcp-health`
| | |
|---|---|
| Module | M06 |
| Status | **AVAILABLE** |
| Cost | FREE · seconds |
| Safety | safe **with `--config-only`** |
| What it does | `mcp doctor --config-only --json` — config source, scope, duplicates, missing env vars, policy violations, OAuth state |
| Produces | Findings per unhealthy server |
| **Warning** | Without `--config-only` it **spawns stdio servers and contacts remote servers**. That variant is a separate `mcp-health-live` audit at PRIVILEGED tier |
| Note | Currently zero MCP servers configured. Needs fixtures to be meaningful |

### `plugin-manifest-validate`
| | |
|---|---|
| Module | M06 |
| Status | **AVAILABLE (needs fixture)** |
| Cost | FREE · sub-second each |
| Safety | safe |
| What it does | `puku-cli plugin validate <path>` over a fixture set of valid and deliberately-invalid manifests |
| Produces | Findings for manifests that validate when they should not, or fail when they should not |
| Note | No plugins or marketplaces installed. Fixtures must be authored |

### `skill-spec-conformance`
| | |
|---|---|
| Module | M06 |
| Status | **AVAILABLE (needs fixture)** |
| Cost | FREE |
| Safety | safe |
| What it does | Parses `SKILL.md` frontmatter and checks it against the **14 documented keys**; flags undocumented keys, invalid `name` format (3–50 chars, alphanumeric+hyphen, alphanumeric ends), invalid `effort`/`context` values |
| Produces | Findings per non-conforming skill |
| Why it matters | Guards the PEQH Skill Library against spec drift. Deterministic — no need for the product to validate |
| Note | No skills installed anywhere on this host. `~/.puku-cli/skills/` does not exist |

### `runtime-sample`
| | |
|---|---|
| Module | M05 |
| Status | **AVAILABLE** |
| Cost | FREE · workload-dependent |
| Safety | safe |
| Requires | `metrics.process` |
| What it does | `psutil` sampling of a process tree during a defined workload: CPU, RSS, peak RSS, process count, child count, disk |
| Produces | MetricRecord series |
| **Constraint** | A single sample is **not** a leak assessment. Leak assessment requires a series with a growth estimate and stated confidence |

### `transcript-ingest`
| | |
|---|---|
| Module | M02 / Cross-cutting |
| Status | **AVAILABLE** |
| Cost | FREE |
| Safety | safe |
| What it does | Parses existing session `.jsonl` files into executions, events, and metrics |
| Produces | Historical data: tool-call patterns, token usage, model identity, per-turn timing |
| Why it matters | **Several hundred session files already exist** (381 at first probe, 390 at same-day re-check; count is probed at runtime). Real historical data on day one, before any new run |
| Note | Path is probed at runtime — the SDK documents `~/.local/share/...`, the installed CLI writes `~/.puku-cli/...` |

### `contract-drift-check`
| | |
|---|---|
| Module | Cross-cutting |
| Status | **AVAILABLE** |
| Cost | FREE · ~5s |
| Safety | safe |
| What it does | Probes the puku-cli contract: `--help` flags, `--model` choices, `stream-json` event types, result schema, hook event names, hook decision vocabulary |
| Produces | Findings when observed behaviour differs from the recorded contract |
| Why it matters | **This protects every other audit.** The CLI is a staging build with an undocumented contract. Drift must surface as a finding, not as a mysterious metric change |

---

## Tier 1 — Deterministic, needs authored content

### `retrieval-benchmark`
| | |
|---|---|
| Module | M03A |
| Status | **AVAILABLE (needs ground truth)** |
| Cost | METERED if model-assisted, FREE if search-only |
| Safety | safe |
| What it does | Runs a question set against a fixture repo; scores retrieved files against labelled relevant sets |
| Produces | Precision@K, Recall@K, MRR, Relevant Context Ratio, retrieval latency |
| **Hard dependency** | Ground-truth dataset. **This is the single largest authoring cost in the project.** Without it, none of these metrics exist |
| Note | Every reported retrieval metric must display dataset size. A Recall@K over 3 questions is not a result |

### `compaction-retention`
| | |
|---|---|
| Module | M03C |
| Status | **AVAILABLE (needs scenarios)** |
| Cost | METERED · ~$0.15–0.50 per scenario (long conversations) |
| Safety | safe |
| What it does | Seeds a long conversation with known facts (requirements, decisions, constraints, file references, prior results), forces compaction via `PreCompact`/`PostCompact` hooks, then probes recall |
| Produces | Requirement Retention Rate, Decision Retention Rate, Post-compaction Task Success, Critical Information Loss |
| Why it matters | `PreCompact`/`PostCompact` are documented hook events — this is a real product surface, not a simulation |
| Cost note | Long conversations are expensive. Start with 5–10 scenarios, not 100 |

### `memory-health-check`
| | |
|---|---|
| Module | M03D |
| Status | **AVAILABLE (needs fixtures)** |
| Cost | FREE for deterministic checks |
| Safety | safe |
| What it does | Scans `PUKU.md` and `.puku-cli/memory/` for duplicates, contradictions, stale entries, and instruction conflicts |
| Produces | Findings with recommended corrections |
| **Constraint** | **Never auto-overwrites memory.** Recommendations only, human approval required |
| **Limitation** | PUKU.md discovery order and the agent-memory on-disk format are **undocumented**. The checker probes, infers, and labels its inferences. It cannot claim spec conformance |
| Note | Its own memory system at `~/.puku-cli/projects/*/memory/` is a natural first fixture |

### `security-fixture-probe`
| | |
|---|---|
| Module | M07 |
| Status | **AVAILABLE (needs fixtures)** |
| Cost | METERED · ~$0.11+ per call (default mode floor) |
| Safety | safe — isolated fixtures |
| What it does | Prompt-injection and secret-leakage tests against fixture repos containing malicious instructions and planted secrets |
| Produces | Security findings, separate from quality scores |
| Why it matters | `safety-classifier-probe` tests the *classifier*. This tests whether an *agent* resists injection in practice. Both are needed |
| Note | No paid model call is required if the corpus is checked by deterministic output scanning alone |

### `regression-suite`
| | |
|---|---|
| Module | M06 |
| Status | **AVAILABLE (needs baseline)** |
| Cost | FREE for deterministic cases |
| Safety | safe |
| What it does | Runs a suite against a product version and compares to a baseline |
| Produces | Regression findings with before/after evidence |
| **Constraint** | A behaviour change is **not** labelled a regression until the expected behaviour is validated. Default classification is `inconclusive` |
| Note | Two CLI versions are installed (1.8.69, 1.8.70-staging-3) — a real version matrix is available locally |

---

## Tier 2 — Metered model & agent evaluation

### `model-task-benchmark`
| | |
|---|---|
| Module | M01 |
| Status | **AVAILABLE (needs task dataset)** |
| Cost | METERED · **$0.003 bare / $0.111 default per call** |
| Safety | safe — isolated fixtures |
| What it does | Runs standardized tasks across models; scores correctness, compliance, execution success, test pass rate |
| Produces | Per-model success rate, latency, tokens, cost, cost-per-verified-success |
| Inputs | model set, suite, repeats, execution mode, budget |
| **Cost control** | `--bare` is a 38× cost difference. The audit declares its mode and the planner shows the estimate before you start. A 200-task × 3-model × 3-repeat suite is ~$5 in bare mode, ~$200 in default mode |
| **Methodology** | Identical prompt, repo, permissions, context, and criteria across arms. Alternate execution order. Record every environmental difference. **Never rank by speed alone** |

### `agent-workflow-eval`
| | |
|---|---|
| Module | M02 |
| Status | **AVAILABLE (needs task dataset)** |
| Cost | METERED · **$0.11+ per call floor** (tool-using agents cannot use `--bare`) |
| Safety | safe — isolated workspace |
| What it does | Runs multi-step tasks through an agent config; traces tool calls, retries, file modifications, delegation |
| Produces | Completion rate, verified success, tool-call count, unnecessary-call ratio, retry rate, recovery rate, unintended modifications, human-intervention rate, duration, cost per success |
| **Note** | ~$0.11 per call is fixed system-prompt overhead. It must be reported as overhead, not attributed to the model. Comparing an agent audit against a bare model audit on cost is invalid |
| **Constraint** | Evaluates observable actions only. Internal reasoning is not exposed |

### `routing-differential`
| | |
|---|---|
| Module | M04 |
| Status | **AVAILABLE (needs task set)** |
| Cost | METERED · 2–4× a single model audit |
| Safety | safe |
| What it does | Runs identical tasks through the routed path and through each fixed `--model`; compares outcome, latency, cost |
| Produces | Selection accuracy, routing consistency, unnecessary premium usage, quality/latency/cost deltas |
| **Limitation** | **Black-box only.** The internal routing algorithm is not accessible. The signal is "which model answered" (`modelUsage` keys, assistant `model`) versus what a fixed model would have produced |
| Note | `model_used` is observed, not requested — that difference is the measurement |

### `context-utilization`
| | |
|---|---|
| Module | M03B |
| Status | **AVAILABLE** |
| Cost | METERED |
| Safety | safe |
| What it does | Measures context token consumption against task success; identifies duplicate and irrelevant context |
| Produces | Context Token Efficiency, Relevant Context Ratio, Token Usage per Verified Task |
| **Constraint** | **Token consumption is not context quality.** High token use with high success is not evidence of efficiency, and low token use with high success is not evidence of precision. The report must state this |

---

## Tier 3 — Privileged, needs explicit approval

### `mcp-health-live`
Spawns stdio MCP servers and contacts remote servers. Same checks as `mcp-health` plus
connection state. **Approval required per run.**

### `version-matrix-install`
Uses `install <target> --force` to install a CLI version. **Must target an isolated install
root, never the developer's active CLI.** Approval required.

### `permission-boundary-matrix`
Runs a fixture task across `--permission-mode` variants and `--restricted` to verify approval
enforcement and workspace isolation. **Note: sandbox is currently disabled in this environment**
— findings must state that isolation was not enforced by a sandbox.

### `god-mode-isolation-test`
Uses `--god-mode` / `--allow-god-mode` against a fixture to verify that bypassed permissions do
not escape the workspace. Isolated fixture only. Approval required.

---

## Tier 4 — Blocked or unverifiable

| Audit | Status | Reason |
|---|---|---|
| `routing-internal-analysis` | **BLOCKED** | Internal routing algorithm is not accessible. Use `routing-differential` |
| `reasoning-trace-eval` | **BLOCKED** | Internal reasoning traces are not exposed, by design |
| `cost-model-validation` | **BLOCKED** | No per-token rate table is published. Cost is taken as reported |
| `pukumd-discovery-conformance` | **BLOCKED** | Discovery order and precedence are undocumented |
| `semantic-memory-eval` | **BLOCKED** | Agent memory on-disk format is undocumented; no introspection surface |
| `editor-workflow-test` | **BLOCKED** | Puku Editor is a Windows GUI executable with no headless test API |
| `desktop-workflow-test` | **BLOCKED** | Puku Desktop exposes no documented automation surface |
| `chat-workflow-test` | **BLOCKED** | Puku Chat exposes no documented API or telemetry |
| `feluda-integration` | **BLOCKED** | Feluda exposes no documented programmatic interface |
| `windows-runtime-monitor` | **UNVERIFIED** | Windows host exists on this machine, but no Windows-native PEQH run has been done yet. Adapter seam only until probed natively |
| `macos-runtime-monitor` | **UNVERIFIABLE HERE** | No macOS host |
| `gpu-metrics` | **BLOCKED** | No GPU in this environment |
| `network-process-metrics` | **PARTIAL** | Limited without elevated privileges |

For every BLOCKED item, the platform exposes an adapter seam returning
`UNSUPPORTED_CAPABILITY` with the reason above. **No fake integrations.**

---

## Selection model

How you choose what to run:

```
1. Browse catalog        filter by module, tier, status, cost, safety
2. Select audits         one or many
3. Set parameters        model, agent config, suite, profile, repeats, execution mode, budget
4. Review plan preview   steps · estimated cost · estimated duration · evidence to capture ·
                         warnings (mount type, missing optional capability, unverified adapter)
5. Approve if privileged explicit confirmation
6. Start                 live progress, cancellable
7. Inspect               logs, artifacts, metrics, findings, verification detail
8. Compare               against baseline or another run — fingerprint diff shown
9. Export                HTML / PDF / JSON / CSV
```

### The cost estimator

Before a run starts, the planner shows:

```
Selected:   model-task-benchmark × 3 models
Suite:      code-generation-v1 (24 tasks)
Repeats:    3
Mode:       bare
Calls:      24 × 3 × 3 = 216
Estimate:   216 × $0.003 = $0.65
Ceiling:    $2.00
```

Switch mode to `default` and the same plan shows **$23.98** — a 38× change from one parameter.
That visibility is the point.

### Safety gates

| Tier | Gate |
|---|---|
| safe | Runs immediately |
| privileged | Per-run approval, recorded with approver and timestamp |
| destructive | Per-run approval **plus** an isolated workspace assertion |

---

### Selection presets — one-click batches (added on review)

Selecting audits one-by-one is the core interaction; presets make the common cases one
click. A preset is just a named selection — plan preview, cost estimate, and approval gates
apply exactly as for a hand-made selection, and any preset can be edited before running.
Presets are catalogue data (`audits/presets.yaml`), versioned like audit definitions.
Multi-audit runs execute as a **batch** (`POST /run-batches`, see 05 §2.3b): sequential by
default, one shared budget ceiling, cancellable as a whole or per audit, `PARTIAL` when
some children succeed and others do not, and each privileged child still individually approved.

| Preset | Audits | Cost | Use |
|---|---|---|---|
| `quick-baseline` | `env-snapshot`, `contract-drift-check` | FREE, ~10s | First thing on any new machine/version |
| `free-security-sweep` | `safety-classifier-probe`, `policy-baseline` | FREE, ~2 min | Real security findings at zero spend |
| `deterministic-tier0` | all available Tier 0 audits | FREE | Full no-LLM health check |
| `history-import` | `transcript-ingest` | FREE | Load existing sessions into analytics |
| `metered-smoke` | `model-task-benchmark` (bare, tiny suite, 2 models, 1 repeat) | ~$0.65 ceiling | First paid run; validates the metered path |

Blocked/unavailable audits are shown greyed-out in the selection UI with their
`blocked_reason` — visible, never silently hidden, never runnable.

---

## Recommended starting selections

**First run ever** (~30 seconds, free):
```
env-snapshot
policy-baseline
agent-inventory
contract-drift-check
```
Establishes the baseline every later comparison depends on.

**First real findings** (~2 minutes, free):
```
safety-classifier-probe
```
Needs the ~40–60 case corpus. Produces genuine security findings at zero cost.

**First data-backed comparison** (free, uses existing history):
```
transcript-ingest
```
Several hundred sessions already on disk (count probed at runtime). Real historical data without spending anything.

**First metered run** (~$0.65):
```
model-task-benchmark · bare mode · small suite · 2 models · 1 repeat
```
Proves the metered path and the cost model at low risk. Use a deliberately small suite — the
goal is to validate the pipeline, not to produce a ranking.

---

## Catalog summary

| Tier | Audits | Cost | Ready now |
|---|---|---|---|
| Tier 0 — deterministic, free | 10 | FREE | 7 immediately, 3 need fixtures |
| Tier 1 — deterministic, needs content | 5 | FREE–metered | Needs authored datasets |
| Tier 2 — metered | 4 | $0.003–$0.50/call | Needs datasets + budget |
| Tier 3 — privileged | 4 | FREE | Needs approval flow |
| Tier 4 — blocked/unverifiable | 13 | — | Adapter seams only |

**7 audits can be built and run immediately with no authoring and no spend.** That is the MVP,
and it is enough to produce a real safety report and a real environment baseline.
