# 04 — Data Model

Normalized, version-aware, evidence-linked. SQLite for development; every table is reachable
through a repository interface so PostgreSQL is a connection-string change.

---

## 1. Entity-relationship diagram

```
┌──────────────┐        ┌───────────────────┐
│   Product    │1──────*│  ProductVersion   │
└──────┬───────┘        └─────────┬─────────┘
       │                          │
       │                          │
       │                 ┌────────▼─────────┐          ┌──────────────┐
       │                 │    Environment   │*────────1│   Baseline   │
       │                 └────────┬─────────┘          └──────┬───────┘
       │                          │1                          │
       │                          │                           │
       │                 ┌────────▼─────────┐                 │
       └────────────────*│   BenchmarkRun   │*────────────────┘
                         └────────┬─────────┘
                                  │1
              ┌───────────────────┼───────────────────┐
              │*                  │*                  │*
     ┌────────▼────────┐ ┌────────▼────────┐ ┌────────▼─────────┐
     │ TestExecution   │ │  MetricRecord   │ │  EvidenceArtifact│
     └────────┬────────┘ └─────────────────┘ └──────────────────┘
              │1
              │*
     ┌────────▼────────┐        ┌──────────────┐
     │ ExecutionEvent  │        │   Finding    │*──────────*┌─────────┐
     └─────────────────┘        └──────┬───────┘            │  Report │
                                      │                     └─────────┘
     ┌──────────────┐                 │
     │  TestSuite   │1───*┌───────────▼────────┐
     └──────┬───────┘    │     TestCase       │
            │*           └────────────────────┘
     ┌──────▼───────┐    ┌──────────────┐   ┌───────────────────┐
     │ TestProfile  │    │ ModelProvider│1─*│       Model       │
     └──────────────┘    └──────────────┘   └───────────────────┘
                                               ┌───────────────────┐
                                               │ AgentConfiguration│
                                               └───────────────────┘
     ┌──────────────┐    ┌──────────────┐
     │     Skill    │    │ AuditDefn    │  (versioned catalog)
     └──────────────┘    └──────────────┘
```

---

## 2. Entities

### Product & ProductVersion

```
Product
  id            PK
  key           UNIQUE   e.g. "puku-cli"
  name
  adapter_ref            which adapter implements it
  capability_matrix      JSON — declared capabilities (not assumed)
  created_at

ProductVersion
  id            PK
  product_id    FK
  version       e.g. "1.8.70-staging-3"
  channel       stable | staging | local
  install_path
  discovered_at
  source        probe | declared | installed
  UNIQUE(product_id, version)
```

Version is a first-class dimension, not a string on a run. A new CLI build is a new row, and
every run points at one.

### ModelProvider & Model

```
ModelProvider
  id, key UNIQUE, name
  adapter_ref
  base_url            nullable — from env, never hardcoded
  auth_mode           env | keyring | oauth
  discovered_at

Model
  id            PK
  provider_id   FK
  model_id      e.g. "puku-ai-2.7"
  display_name
  context_window        from modelUsage — observed, nullable
  max_output_tokens     from modelUsage — observed, nullable
  discovered_via        --model help | modelUsage | manual
  discovered_at
  is_available
  UNIQUE(provider_id, model_id)
```

**No price columns.** Pricing is not published, so a price field would be an invented number
that someone would eventually trust. Cost is stored per call as reported by the CLI.

`context_window` and `max_output_tokens` are nullable because they are observed from
`modelUsage` on a successful call — a model that has never been called has no known window.

### AgentConfiguration

```
AgentConfiguration
  id, key UNIQUE, name
  agent_type          built-in | custom
  model_id            FK → Model, nullable (inherit)
  effort              low | medium | high | max | null
  system_prompt       TEXT, nullable
  append_system_prompt
  tools_allowed       JSON
  tools_denied        JSON
  permission_mode
  mcp_servers         JSON
  skills              JSON
  memory_config       JSON
  config_hash         sha256 of the above — enables "same config" detection
  source_path         where the definition came from
  created_at
```

`config_hash` is what makes agent comparison honest. Two runs with the same hash used the same
configuration; two runs with different hashes are not comparable without saying so.

### Environment

```
Environment
  id            PK
  fingerprint_hash   UNIQUE
  os_name, os_version, kernel, arch
  is_wsl             bool
  cpu_model, cpu_count, total_ram_bytes
  filesystem_type    ext4 | drvfs | apfs | ntfs    ← benchmark-validity variable
  mount_path
  python_version
  cli_version        FK → ProductVersion, nullable
  docker_available
  cgroup_version     v1 | v2 | null
  capabilities       JSON — resolved capability matrix
  probe_evidence_id  FK → EvidenceArtifact
  captured_at
```

`filesystem_type` exists because of the measured 6× drvfs penalty. Two environments with
different filesystem types are not comparable for I/O-sensitive audits, and the compare service
needs the field to say so.

`probe_evidence_id` makes the fingerprint auditable: it points at the raw probe output that
produced it.

### AuditDefinition

```
AuditDefinition
  id            PK
  audit_key     e.g. "safety-classifier-probe"
  version       semver
  title, summary, description
  module        M01..M07
  category      deterministic | model | agent | context | runtime | security | regression
  required_capabilities   JSON
  required_inputs         JSON schema
  safety_tier   safe | privileged | destructive
  cost_model    free | metered
  cost_estimator_ref
  execution_mode  none | bare | default
  timeout_seconds
  resource_limits      JSON
  verifier_key, verifier_version
  metrics_emitted      JSON
  evidence_policy      JSON
  status        available | blocked | unverified | deprecated
  blocked_reason
  definition_hash       sha256 of the definition body
  created_at
  UNIQUE(audit_key, version)
```

Versioned and hashed so a result can always be attributed to the exact definition that produced
it. Changing an audit's verification logic without bumping the version would silently
invalidate historical comparisons — so the registry refuses to load a changed definition under
an existing version.

### TestSuite, TestCase, TestProfile

```
TestSuite
  id, key UNIQUE, name, module
  version           semver — bump when cases change
  description
  dataset_ref       path or dataset id
  dataset_version
  case_count
  created_at

TestCase
  id, suite_id FK
  case_key         UNIQUE within suite
  title, description
  difficulty       easy | medium | hard | expert
  fixture_ref      repo/fixture path
  fixture_hash     sha256 — proves the fixture was identical
  initial_state    JSON
  prompt           TEXT
  expected_behavior TEXT
  evaluation_criteria JSON
  verification_procedure TEXT
  metadata         JSON
```

`fixture_hash` is essential. If a fixture changes and nobody notices, every comparison across
that boundary is wrong.

```
TestProfile
  id, key UNIQUE, name
  module
  parameters       JSON — repeats, order strategy, concurrency, warmup
  timeout_seconds
  resource_limits  JSON
  created_at
```

Profiles exist so "run this the same way every time" is a stored object rather than a habit.

### BenchmarkRun

The central record. **Everything needed to reproduce the run lives here or is linked from
here.**

```
BenchmarkRun
  id                PK
  run_key           UNIQUE, human-readable (e.g. "run-20261217-0042")
  audit_id          FK → AuditDefinition
  audit_version
  product_id, product_version_id   FK
  environment_id    FK
  model_id          FK, nullable
  agent_config_id   FK, nullable
  suite_id          FK, nullable
  profile_id        FK, nullable
  baseline_id       FK, nullable
  execution_mode    none | bare | default
  parameters        JSON — actual resolved inputs
  plan_snapshot     JSON — the plan as approved
  state             PLANNED|PREFLIGHT|RUNNING|COLLECTING|VERIFYING|SCORING|
                    COMPLETED|FAILED|CANCELLED|UNSUPPORTED
  started_at, finished_at
  duration_ms
  estimated_cost_usd, actual_cost_usd
  budget_ceiling_usd
  cancellation_reason
  failure_class     ContractDrift | Timeout | BudgetExceeded | SubprocessFailed |
                    VerifierError | CapabilityMissing | StorageError | null
  failure_detail
  triggered_by
  parent_run_id     FK, nullable — suite runs
  batch_id          FK, nullable — multi-audit batch this run belongs to (see RunBatch)
  created_at
```

### RunBatch

One user selection of **one or more audits** executed as a group — this is the stored answer
to *"which audits do I want to run?"* Created via `POST /run-batches`; children are
`BenchmarkRun` rows linked by `batch_id`.

```
RunBatch
  id, batch_key UNIQUE (e.g. "batch-20261217-0007")
  name              preset name or free-text selection label
  preset_key        nullable — catalogue preset it came from
  budget_ceiling_usd   ONE ceiling shared across all child runs
  execution_order   sequential (default) | parallel-bounded
  state             PLANNED|RUNNING|COMPLETED|PARTIAL|FAILED|CANCELLED
  triggered_by, created_at, finished_at
```

`PARTIAL` is a batch-level state: some audits completed, others failed/were unsupported.
Per-audit approval for privileged/destructive tiers is still enforced **per child run** — a
batch never bypasses it, and the batch plan preview lists every child that needs approval.

### TestExecution

One execution of one case within a run.

```
TestExecution
  id, run_id FK, case_id FK (nullable for non-case audits)
  execution_key
  sequence          order within the run
  attempt           retry counter
  state             pending|running|completed|failed|timeout|cancelled|skipped|unsupported
  started_at, finished_at, duration_ms
  exit_code
  signal
  argv              JSON — exact command, never a shell string
  model_used        observed, from modelUsage
  input_tokens, output_tokens
  cache_read_tokens, cache_creation_tokens
  cost_usd          reported by the CLI
  duration_api_ms
  ttft_ms           nullable — client-side observed
  num_turns
  stop_reason
  error_subtype
  permission_denials JSON
  result_text       TEXT
  verification_passed   bool, nullable
  verification_detail  JSON
  metrics_summary   JSON
```

`model_used` is observed rather than requested. In Module 04 this is the entire point: the
requested model and the model that answered may differ, and that difference is the signal.

### ExecutionEvent

Fine-grained trace. High volume — partitioned by run, pruned by retention policy.

```
ExecutionEvent
  id, run_id FK, execution_id FK (nullable)
  seq
  event_type        tool_call | tool_result | retry | error | permission_denial |
                    hook | compaction | state_change | file_modified | warning
  occurred_at
  tool_name
  tool_input_hash   sha256 — enables repetition detection without storing payloads twice
  tool_input        JSON, nullable
  duration_ms
  detail            JSON
  evidence_id       FK, nullable
```

`tool_input_hash` is what makes "repeated tool call" detection cheap and exact.

### MetricRecord

```
MetricRecord
  id
  run_id FK, execution_id FK (nullable)
  metric_key        e.g. "latency.ttft_ms"
  metric_type       gauge | counter | duration | ratio | score
  value_num
  value_str         nullable
  unit
  tags              JSON — model, os, category, mount, ...
  recorded_at
  aggregation       point | mean | median | p95 | min | max
  sample_count
  confidence_low, confidence_high   nullable — for repeated trials
```

Tags are what make the dashboard's filters work without a schema change per dimension.
Confidence bounds are stored, not computed at render time, so a thin-sample metric is visible
as such.

### EvidenceArtifact

```
EvidenceArtifact
  id
  run_id FK, execution_id FK (nullable)
  role              stdout | stderr | stream_json | transcript | argv | env_fingerprint |
                    file_diff | fixture | probe_output | redaction_log | report_input
  storage_path      content-addressed
  sha256
  size_bytes
  content_type
  redacted          bool
  redaction_count
  captured_at
  step_key
```

### Finding

```
Finding
  id
  finding_key       UNIQUE, human-readable (e.g. "F-2026-0042")
  run_id FK, execution_id FK (nullable)
  module, category
  severity          critical | high | medium | low | info
  classification    confirmed_defect | suspected_defect | environmental_issue |
                    test_infrastructure_failure | inconclusive
  title, description
  affected_product_id, affected_version
  environment_id FK
  reproduction_steps TEXT
  expected_behavior, actual_behavior
  possible_root_cause    TEXT — AI-generated allowed
  suggested_verification TEXT — AI-generated allowed
  verification_status    unverified | verified | refuted | cannot_verify
  verified_by, verified_at       ← human only
  is_security_finding    bool — kept separate from quality scores
  created_at, updated_at
  UNIQUE(run_id, title, environment_id)  — dedupe within a run
```

**The `confirmed_defect` constraint is enforced in the repository layer**, not just the UI: the
only code path that can set `classification = confirmed_defect` requires a `verified_by` value.
An AI-generated root cause writes to `possible_root_cause` and stops.

### Baseline

```
Baseline
  id, key UNIQUE, name
  run_id FK                the run that defines "good"
  audit_key, audit_version
  product_version_id FK
  environment_id FK
  metrics_snapshot        JSON — the metric values at baseline time
  created_at
  is_active
```

Baselines reference a run rather than copying metrics, so a baseline is always traceable to
evidence.

### Skill

```
Skill
  id, key UNIQUE, name
  scope             project | personal | plugin
  path
  frontmatter       JSON — the 14 documented keys
  body_hash
  is_valid          bool
  validation_detail JSON — plugin validate / spec-check output
  discovered_at
```

Stores the documented frontmatter so a spec-conformance audit can compare against the 14 keys
without re-parsing.

### Report

```
Report
  id, report_key UNIQUE
  run_ids           JSON — which runs are covered
  format            html | pdf | json | csv
  template_version
  storage_path, sha256
  generated_at
  generated_by
  includes_security_findings  bool
```

---

## 3. Indexing

| Index | Serves |
|---|---|
| `BenchmarkRun(audit_id, audit_version, created_at)` | audit history, trends |
| `BenchmarkRun(state)` | active-run queries |
| `BenchmarkRun(product_version_id, created_at)` | release comparison |
| `TestExecution(run_id, sequence)` | run detail |
| `ExecutionEvent(run_id, seq)` | trace rendering |
| `ExecutionEvent(run_id, tool_input_hash)` | repetition detection |
| `MetricRecord(run_id, metric_key)` | metric fetch |
| `MetricRecord(metric_key, tags, recorded_at)` | cross-run analytics, dashboard filters |
| `Finding(classification, severity, created_at)` | triage queue |
| `Finding(run_id)` | run → findings |
| `EvidenceArtifact(run_id, role)` | artifact lookup |
| `EvidenceArtifact(sha256)` | dedupe |

`MetricRecord` carries a `tags` JSON column. For SQLite this is adequate at expected volume;
if PostgreSQL is adopted, add a GIN index on `tags` and consider a generated column for the
most-filtered keys (`model`, `os`, `category`).

---

## 4. Versioning rules

1. **Audit definitions are immutable per version.** Editing a definition requires a version bump.
   The registry computes `definition_hash` on load and refuses a mismatch.
2. **Test suites version on case changes.** Adding, removing, or editing a case bumps the suite
   version. Historical runs keep pointing at the old version.
3. **Fixtures are hashed.** `fixture_hash` on the case proves which fixture bytes were used.
4. **Datasets are versioned** alongside suites.
5. **Verifier versions are recorded** on the execution, so a scoring change is detectable.
6. **Product versions are rows**, not strings.
7. **Model metadata is observed, not declared.** `context_window` comes from `modelUsage` and
   can be corrected by a later observation; the first observation is preserved as evidence.

---

## 5. Retention

| Data | Policy |
|---|---|
| Runs, executions, findings | Retained indefinitely — small |
| Metric records | Retained indefinitely — small |
| Execution events | 90 days, then summarized into counts. High volume |
| Evidence artifacts | 90 days default; **referenced-by-finding artifacts retained indefinitely** |
| Reports | Indefinitely |

The rule that matters: **evidence referenced by a finding is never pruned.** A finding without
its evidence is an unsupported claim.

---

## 6. Secrets

- Never a column. No table stores a credential, token, or key.
- Provider auth is referenced by mode (`env | keyring | oauth`), never by value.
- Artifacts are redacted before storage; the redaction log records what was matched and where.
- Reports run a second redaction pass on render, because a report is the most likely place for
  a secret to escape.
- **PII is redacted too**, not only secrets: email addresses, names, user/org identifiers, and
  home-directory usernames appearing in evidence (e.g. `auth status` output, transcript
  paths). Replacement uses a stable placeholder and the detection is logged, exactly like a
  secret match. (Added on review: `auth status` returns account email/name — see 01 §2.)
- `argv` is stored in full — with the standing rule that credentials must never be passed in
  argv. The driver validates this and refuses to build a command with a secret-shaped argument.

---

## 7. Migration path to PostgreSQL

Design choices that keep this cheap:

- No SQLite-specific types. JSON is `JSON`/`JSONB`; timestamps are timezone-aware.
- All access through repository interfaces; no raw SQL outside `storage/`.
- Migrations are Alembic, dialect-agnostic where possible.
- `ExecutionEvent` is the only high-volume table — the natural first candidate for
  partitioning by `run_id` or by month.
- Evidence stays on the filesystem behind the CAS interface, so storage backend and artifact
  storage are independent decisions.
