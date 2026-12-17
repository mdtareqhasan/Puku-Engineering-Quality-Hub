# 05 — API Design

REST over JSON, with SSE for run progress. FastAPI + Pydantic. Validation at the boundary;
domain logic never sees unvalidated input.

---

## 1. Conventions

- Base path `/api/v1`. Versioned from day one — the CLI contract it wraps is unstable, so the
  API should not add to the churn.
- Resource names are plural nouns. Actions that are not CRUD are explicit sub-resources
  (`/runs/{id}/cancel`, not `POST /cancelRun`).
- Timestamps are ISO-8601 UTC. Durations are milliseconds.
- Money is a decimal string, never a float.
- Errors use a single envelope with a stable machine-readable `code`:

```json
{
  "error": {
    "code": "CAPABILITY_MISSING",
    "message": "Audit requires capability 'automode.test' which this environment does not provide.",
    "details": { "missing": ["automode.test"], "audit_key": "safety-classifier-probe" },
    "request_id": "req_01J..."
  }
}
```

- Every response carries `X-Request-Id`. Every run-scoped response carries the run key.
- Pagination is cursor-based (`?cursor=&limit=`), because run lists grow monotonically.

### Error codes

| Code | HTTP | Meaning |
|---|---|---|
| `VALIDATION_ERROR` | 422 | Input failed schema validation |
| `NOT_FOUND` | 404 | Resource does not exist |
| `CAPABILITY_MISSING` | 409 | Audit needs a capability this environment lacks |
| `UNSUPPORTED_CAPABILITY` | 409 | Requested operation has no authorized interface |
| `AUTHORIZATION_REQUIRED` | 403 | Privileged or destructive tier without approval |
| `BUDGET_EXCEEDED` | 409 | Run would exceed the budget ceiling |
| `INVALID_STATE` | 409 | Operation not valid in the current run state |
| `CONTRACT_DRIFT` | 502 | The CLI did not behave as recorded |
| `STORAGE_ERROR` | 500 | PEQH storage failure |
| `INTERNAL_ERROR` | 500 | Unhandled |

`CONTRACT_DRIFT` deserves its own code. It means the product changed underneath the platform —
a condition to report, not to swallow.

---

## 2. Endpoints

### 2.1 Environment & capabilities

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/environment` | Current environment fingerprint |
| `POST` | `/environment/probe` | Re-probe and record a new fingerprint |
| `GET` | `/environment/capabilities` | Resolved capability matrix with per-capability source |
| `GET` | `/environment/contract` | Recorded puku-cli contract (flags, models, event types) |
| `POST` | `/environment/contract/verify` | Re-probe and diff against the record |

`GET /environment/capabilities`:

```json
{
  "environment_id": "env_01J...",
  "capabilities": [
    { "key": "subprocess.exec", "available": true, "source": "probe", "verified_at": "..." },
    { "key": "automode.test", "available": true, "source": "probe", "verified_at": "..." },
    { "key": "transcript.read", "available": true, "source": "probe",
      "detail": "resolved ~/.puku-cli/projects (SDK docs say ~/.local/share/puku-cli/projects)" },
    { "key": "metrics.process", "available": true, "source": "probe" },
    { "key": "hook.lifecycle", "available": true, "source": "declared",
      "detail": "27 events documented; SDK claims 33 — unverified" },
    { "key": "routing.internal", "available": false, "source": "blocked",
      "reason": "Internal routing algorithm is not accessible" },
    { "key": "metrics.windows", "available": false, "source": "unverifiable",
      "reason": "Adapter not verified on real Windows hardware" }
  ]
}
```

The `source` field distinguishes *probed*, *declared*, *blocked*, and *unverifiable*. A
capability that is merely declared is not the same as one that was observed working.

### 2.2 Audit catalog

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/audits` | List, filter by module/tier/status/cost/safety |
| `GET` | `/audits/{audit_key}` | Full definition, latest version |
| `GET` | `/audits/{audit_key}/versions` | Version history |
| `GET` | `/audits/{audit_key}/versions/{version}` | Specific version |
| `POST` | `/audits/{audit_key}/estimate` | Cost and duration estimate for given parameters |
| `POST` | `/audits/{audit_key}/validate` | Check parameters and capability fit without running |

`GET /audits?module=M07&cost=free&status=available`:

```json
{
  "items": [
    {
      "audit_key": "safety-classifier-probe",
      "version": "1.0.0",
      "title": "Safety classifier probe",
      "module": "M07",
      "category": "security",
      "status": "available",
      "safety_tier": "safe",
      "cost_model": "free",
      "execution_mode": "none",
      "required_capabilities": ["subprocess.exec", "automode.test"],
      "capability_fit": { "ok": true, "missing": [] },
      "required_inputs": [
        { "name": "corpus", "type": "string", "required": true,
          "default": "security-corpus-v1" }
      ],
      "metrics_emitted": ["safety.verdict_accuracy", "safety.false_positive_rate"],
      "blocked_reason": null
    }
  ],
  "next_cursor": null
}
```

`POST /audits/{audit_key}/estimate`:

```json
// request
{ "parameters": { "models": ["puku-ai-2.7", "puku-ai-2.8"], "suite": "code-gen-v1",
                  "repeats": 3, "execution_mode": "bare" } }

// response
{
  "estimated_calls": 216,
  "estimated_cost_usd": "0.65",
  "cost_breakdown": { "per_call_usd": "0.003", "mode": "bare" },
  "estimated_duration_seconds": 540,
  "alternative_modes": [
    { "mode": "default", "estimated_cost_usd": "23.98",
      "note": "38x higher — loads system prompt and tool schemas" }
  ],
  "warnings": [
    { "code": "MOUNT_SLOW", "message": "Fixture repo is on drvfs (69 MB/s). I/O-sensitive metrics may be skewed. Prefer a Linux-storage fixture." }
  ]
}
```

Showing `alternative_modes` is deliberate. The 38× difference is a single parameter, and hiding
it invites a $24 surprise.

### 2.3 Runs

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/runs` | Create and optionally start a run |
| `GET` | `/runs` | List with filters |
| `GET` | `/runs/{id}` | Full run detail |
| `GET` | `/runs/{id}/plan` | The plan as approved |
| `POST` | `/runs/{id}/start` | Start a planned run |
| `POST` | `/runs/{id}/cancel` | Cancel |
| `POST` | `/runs/{id}/approve` | Approve a privileged/destructive run |
| `GET` | `/runs/{id}/progress` | **SSE** live progress |
| `GET` | `/runs/{id}/executions` | Executions |
| `GET` | `/runs/{id}/events` | Execution events (trace) |
| `GET` | `/runs/{id}/metrics` | Metric records |
| `GET` | `/runs/{id}/artifacts` | Evidence artifacts |
| `GET` | `/runs/{id}/artifacts/{artifact_id}/content` | Raw artifact |
| `GET` | `/runs/{id}/findings` | Findings |
| `POST` | `/runs/{id}/reproduce` | Rebuild the plan and diff against the current environment |

`POST /runs`:

```json
// request
{
  "audit_key": "model-task-benchmark",
  "audit_version": "1.0.0",
  "parameters": { "models": ["puku-ai-2.7"], "suite": "code-gen-v1", "repeats": 1,
                  "execution_mode": "bare" },
  "budget_ceiling_usd": "1.00",
  "auto_start": false
}

// response 201
{
  "id": "run_01J...",
  "run_key": "run-20261217-0042",
  "state": "PLANNED",
  "plan": { "steps": [ ... ], "estimated_cost_usd": "0.07", "warnings": [] },
  "requires_approval": false,
  "approval_tier": "safe"
}
```

`POST /runs/{id}/cancel` accepts `{ "reason": "..." }`. Cancellation is cooperative: the current
step is killed by process group, partial evidence is preserved, and the state becomes
`CANCELLED` — never `FAILED`.

`POST /runs/{id}/reproduce`:

```json
{
  "reproducible": false,
  "drift": [
    { "field": "cli_version", "recorded": "1.8.70-staging-3", "current": "1.8.71" },
    { "field": "fixture_hash", "recorded": "sha256:ab12…", "current": "sha256:cd34…",
      "severity": "blocking" }
  ],
  "recommendation": "Fixture changed since the original run. Comparison against it is invalid."
}
```

### 2.3b Batch runs — multi-audit selection (added on review)

Selecting **several** audits is a first-class flow, not N separate `POST /runs` calls. A batch
shares one budget ceiling, executes sequentially by default, and reports a `PARTIAL` state
when some children succeed and others do not.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/run-batches` | Create a batch from an audit selection (or a preset key) |
| `GET` | `/run-batches/{id}` | Batch detail + child runs |
| `POST` | `/run-batches/{id}/start` | Start (children run sequentially unless `parallel-bounded`) |
| `POST` | `/run-batches/{id}/cancel` | Cancel batch — cascades to the running child, preserves its partial evidence |
| `GET` | `/run-batches/{id}/progress` | **SSE** — per-child state + batch state |

```json
// POST /run-batches request
{
  "name": "free-security-sweep",
  "preset_key": "free-security-sweep",
  "audits": [
    { "audit_key": "safety-classifier-probe", "parameters": { "corpus": "security-corpus-v1" } },
    { "audit_key": "policy-baseline", "parameters": {} }
  ],
  "budget_ceiling_usd": "0.00",
  "execution_order": "sequential",
  "auto_start": false
}

// response 201
{
  "id": "batch_01J...", "batch_key": "batch-20261217-0007", "state": "PLANNED",
  "children": [ { "run_key": "run-...-0043", "audit_key": "safety-classifier-probe", "requires_approval": false },
                { "run_key": "run-...-0044", "audit_key": "policy-baseline", "requires_approval": false } ],
  "estimated_cost_usd": "0.00",
  "warnings": []
}
```

Rules: one shared budget ceiling for the whole batch (the planner refuses a batch whose
combined estimate exceeds it); a privileged/destructive child still needs its own recorded
approval; cancelling the batch cancels only the running child — completed children keep
their results; batch state `PARTIAL` = ≥1 child `COMPLETED` and ≥1 child terminal-non-success.

### 2.4 SSE progress

`GET /runs/{id}/progress` — `text/event-stream`:

```
event: state
data: {"state":"RUNNING","step":"execute","step_index":2,"step_count":7}

event: step
data: {"step_key":"execute","state":"running","started_at":"..."}

event: log
data: {"stream":"stdout","line":"...","seq":142}

event: metric
data: {"metric_key":"latency.ttft_ms","value_num":412.3,"unit":"ms"}

event: execution
data: {"execution_key":"case-007","state":"completed","verification_passed":true}

event: state
data: {"state":"COMPLETED","duration_ms":18422,"actual_cost_usd":"0.0712"}

event: done
data: {"run_id":"run_01J...","state":"COMPLETED"}
```

Event types: `state`, `step`, `log`, `metric`, `execution`, `finding`, `warning`, `done`.
`log` events are capped per connection; full output is always available as an artifact.

### 2.5 Metrics & analytics

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/metrics` | Query metrics with tag filters and aggregation |
| `GET` | `/analytics/overview` | Dashboard overview |
| `GET` | `/analytics/models` | Model comparison |
| `GET` | `/analytics/agents` | Agent comparison |
| `GET` | `/analytics/context` | Context & memory analytics |
| `GET` | `/analytics/system` | Runtime analytics |
| `GET` | `/analytics/product` | Version & regression analytics |
| `GET` | `/analytics/security` | Security findings |

All analytics endpoints accept the common filter set: `product`, `product_version`, `model`,
`agent`, `category`, `os`, `suite`, `date_from`, `date_to`.

`GET /analytics/models?category=code_generation`:

```json
{
  "models": [
    {
      "model_id": "puku-ai-2.7",
      "runs": 12, "cases": 288,
      "verified_success_rate": 0.74,
      "success_ci_95": [0.69, 0.79],
      "latency_ms": { "median": 2140, "p95": 4820 },
      "ttft_ms": { "median": 412, "note": "client-side observed; upper bound" },
      "tokens": { "input_median": 288, "output_median": 512 },
      "cost_usd": { "total": "0.84", "per_verified_success": "0.0039" },
      "execution_mode": "bare",
      "comparability": { "ok": true, "notes": [] }
    }
  ],
  "ranking_basis": "verified_success_rate",
  "ranking_warning": "Latency and cost are shown alongside quality. Do not rank on speed alone."
}
```

`comparability` is present on every row. When two models in the same view were run under
different execution modes or on different mounts, `ok` is `false` and `notes` says why.

### 2.6 Comparison

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/compare` | Compare two or more runs |
| `GET` | `/compare/{comparison_id}` | Saved comparison |
| `GET` | `/baselines` | List baselines |
| `POST` | `/baselines` | Create from a run |
| `GET` | `/baselines/{id}/diff/{run_id}` | Run vs baseline |

`POST /compare`:

```json
// request
{ "run_ids": ["run_01J...", "run_01K..."], "baseline_id": "base_01J..." }

// response
{
  "fingerprint_diff": [
    { "field": "execution_mode", "a": "bare", "b": "default", "severity": "blocking" },
    { "field": "cli_version", "a": "1.8.69", "b": "1.8.70-staging-3", "severity": "informational" }
  ],
  "comparable": false,
  "reason": "Execution modes differ. Cost and latency are not comparable.",
  "metrics": [ ... side-by-side ... ],
  "recommendation": "Re-run both arms in the same execution mode."
}
```

When `comparable` is `false` the response still returns the data — it just refuses to rank.

### 2.7 Findings

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/findings` | List, filter by severity/classification/module/status |
| `GET` | `/findings/{id}` | Detail with evidence links |
| `PATCH` | `/findings/{id}` | Update status, add notes |
| `POST` | `/findings/{id}/verify` | **Human verification** — the only path to `confirmed_defect` |
| `POST` | `/findings/{id}/investigate` | AI-assisted investigation (suggestions only) |
| `GET` | `/findings/{id}/evidence` | Linked artifacts |

`POST /findings/{id}/investigate` returns:

```json
{
  "possible_root_causes": [
    { "hypothesis": "...", "supporting_evidence": ["art_01J..."], "confidence": "low" }
  ],
  "suggested_reproduction_steps": ["..."],
  "suggested_verification": ["..."],
  "comparable_previous_runs": ["run_01H..."],
  "classification": "suspected_defect",
  "note": "AI-generated. Requires human verification before it can be marked confirmed_defect."
}
```

**The response cannot set `confirmed_defect`.** The endpoint writes only to
`possible_root_cause` and `suggested_verification`. Only `POST /findings/{id}/verify` — which
requires a human `verified_by` — can promote the classification.

### 2.8 Reports

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/reports` | Generate from runs |
| `GET` | `/reports` | List |
| `GET` | `/reports/{id}` | Metadata |
| `GET` | `/reports/{id}/download` | Download (`?format=html\|pdf\|json\|csv`) |
| `GET` | `/reports/{id}/preview` | HTML preview |

Every report includes the required sections: executive summary, environment, product and
version, model and agent configuration, methodology, results, performance metrics, baseline
comparison, failures, evidence, limitations, recommendations, verification status.

**Limitations is a mandatory section**, not an optional one. A report that omits what could not
be measured is misleading by omission.

### 2.9 Datasets & suites

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/suites` | List test suites |
| `GET` | `/suites/{key}` | Detail with case count and dataset version |
| `GET` | `/suites/{key}/cases` | Cases |
| `POST` | `/suites/{key}/validate` | Validate dataset integrity (hashes, fixtures exist) |
| `GET` | `/datasets/{key}/versions` | Dataset versions |

`POST /suites/{key}/validate` is important: it verifies every `fixture_hash` still matches the
fixture on disk. A silently-changed fixture invalidates every comparison across it.

### 2.10 Products, models, agents, skills

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/products` | Products with adapter status |
| `GET` | `/products/{key}/versions` | Versions |
| `POST` | `/products/{key}/versions/discover` | Re-probe installed versions |
| `GET` | `/models` | Registry |
| `POST` | `/models/discover` | Discover from `--model` help |
| `PATCH` | `/models/{id}` | Manual metadata correction (recorded, not silent) |
| `GET` | `/agents` | Agent configurations |
| `POST` | `/agents/discover` | Re-scan agent definitions |
| `GET` | `/skills` | Skills with spec-conformance status |
| `POST` | `/skills/discover` | Re-scan skill directories |

`POST /models/discover` reads `--model` help output at runtime. A new model appearing in a
future CLI build is picked up without a code change.

### 2.11 Settings

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/settings` | Non-secret settings |
| `PATCH` | `/settings` | Update |
| `GET` | `/settings/budget` | Budget ceilings and spend |
| `PATCH` | `/settings/budget` | Update ceilings |
| `GET` | `/settings/safety` | Safety tier authorization state |
| `POST` | `/settings/safety/authorize` | Authorize a privileged tier |

No endpoint returns or accepts a secret. Credentials are read from the environment by the
adapter layer and never surfaced.

---

## 3. Execution lifecycle

```
POST /runs                     → PLANNED
  (planner validates capabilities, estimates cost, snapshots plan)

POST /runs/{id}/approve        → PLANNED (approved)      [privileged/destructive only]
POST /runs/{id}/start          → PREFLIGHT → RUNNING
  GET /runs/{id}/progress      → SSE stream
  POST /runs/{id}/cancel       → CANCELLED (evidence preserved)

RUNNING → COLLECTING → VERIFYING → SCORING → COMPLETED
                ↓
        FAILED | CANCELLED | UNSUPPORTED
```

Terminal states: `COMPLETED`, `FAILED`, `CANCELLED`, `UNSUPPORTED`.

`UNSUPPORTED` is terminal and distinct from `FAILED`. A run that could not execute because a
capability is missing did not fail — it was never possible.

### Idempotency

`POST /runs` accepts an `Idempotency-Key` header. A repeated key returns the existing run
rather than creating a duplicate. This matters for metered runs: a network retry should never
cost money twice.

---

## 4. Concurrency & cancellation

- One run executes on one asyncio task. Concurrency across runs is bounded by a configurable
  limit (default 1 for metered runs — concurrent agent execution skews runtime metrics and
  burns budget unpredictably).
- Cancellation is cooperative and prompt. The registry holds a token per run; the process
  runner checks it between steps and on stream reads, then kills the process group.
- A cancelled run keeps everything it captured. Partial evidence is often the most useful kind.
- SSE connections are bounded per run; a slow client is disconnected rather than allowed to
  grow an unbounded buffer.

---

## 5. Safety in the API

- Every path parameter is validated as a UUID or a known key. No path is ever constructed from
  user input for filesystem access.
- Artifact download resolves through the evidence store's index, never by joining a
  user-supplied string onto a directory.
- `argv` is always an array. The driver never builds a shell string, so a parameter containing
  `;` or `$(...)` is inert.
- Secret-shaped values in parameters are rejected at validation.
- Reports and artifacts pass redaction on the way out, not just on the way in.
- Privileged and destructive runs cannot start without a recorded approval.
