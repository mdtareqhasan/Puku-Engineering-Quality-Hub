# 07 — Testing Strategy

Two distinct problems: **testing PEQH itself**, and **defending the validity of what PEQH
measures**. The second is harder and matters more.

---

## 1. Testing PEQH

### Layers

| Layer | Scope | Tools | Target |
|---|---|---|---|
| Unit | Domain models, metric formulas, parsers, verifiers | pytest | Fast, no I/O, high coverage |
| Integration | Repository + SQLite, evidence store, orchestrator state machine | pytest + tmp dirs | Real database, real files |
| Contract | puku-cli behaviour probes | pytest, subprocess | Runs against the installed CLI |
| API | Endpoint behaviour, error envelopes, validation | pytest + httpx `TestClient` | Every endpoint, every error code |
| End-to-end | A full audit from catalog to report | pytest, real CLI | The MVP audit set |
| Fixture | Datasets, corpora, fixture repos | pytest | Dataset integrity, hash stability |

### Contract tests — the most important layer

The puku-cli contract is undocumented and the installed build is a staging version. Contract
tests probe the real binary and assert on observed behaviour:

```
tests/contract/
  test_cli_identity.py        version, path resolution
  test_model_discovery.py     --model choices
  test_result_schema.py       --output-format json field presence
  test_stream_json.py         event types, stream_event presence, TTFT derivability
  test_budget_enforcement.py  --max-budget-usd produces error_max_budget_usd
  test_automode.py            auto-mode test verdict format
  test_agents.py              agents output shape
  test_mcp_doctor.py          --config-only output shape
  test_plugin_validate.py     validate exit codes
  test_transcript_path.py     which path actually answers
  test_bare_mode.py           --bare strips tools; cost floor differs
```

These tests **must** tolerate a staging build changing. The assertion style is deliberate:
assert on the fields PEQH depends on, and record extras as drift rather than failing on them.
A contract test that breaks on every release is noise; one that breaks when PEQH's assumptions
stop holding is signal.

Every contract test writes its observed output as evidence, so a drift finding always has the
before and after attached.

### What must be tested specifically

**Process runner**
- Timeout kills the process group, not just the parent
- Cancellation preserves partial evidence and sets `CANCELLED`
- Exit code and signal classification
- A command with a shell metacharacter in a parameter does not execute it
- A secret-shaped argument is rejected before spawn
- Resource limits are applied where supported

**Stream-JSON parser**
- Unknown event types are preserved and counted, not dropped or fatal
- Malformed lines do not abort the stream
- TTFT is computed from the first `stream_event` only
- A truncated stream still yields a terminal result or a classified failure

**Budget guard**
- A run that would exceed the ceiling is refused at plan time
- `--max-budget-usd` is always passed, derived from the remaining budget
- `error_max_budget_usd` is recorded as an outcome, not a crash
- Idempotent retries do not double-spend

**Evidence store**
- Content addressing is stable
- Deduplication works across runs
- Redaction replaces secrets **and PII** (emails, names, user/org IDs — e.g. from `auth status` output) and logs the detection
- An artifact referenced by a finding survives retention pruning

**Verifier framework**
- `unverifiable_reason` is set when a check cannot run — never silently passed
- A verifier is deterministic: same input, same verdict
- No verifier calls a model

**Findings**
- `confirmed_defect` cannot be set without `verified_by`
- The investigation endpoint cannot change classification
- Security findings do not appear in quality aggregations

**Orchestrator**
- Every state transition is legal; illegal transitions raise
- `UNSUPPORTED` is reachable and distinct from `FAILED`
- A capability missing at preflight but present at plan time is recorded as drift

### Coverage targets

| Area | Target | Why |
|---|---|---|
| `domain/` | 95%+ | Pure logic, cheap to test, correctness-critical |
| `execution/` | 90%+ | Failure handling is the whole point |
| `evaluation/verifiers/` | 95%+ | A wrong verdict is worse than no verdict |
| `storage/` | 85%+ | Data integrity |
| `adapters/` | 80%+ | Volatile by nature |
| `api/` | 85%+ | Every error code exercised |

Coverage is a floor, not a goal. The tests that matter are the ones that would catch a wrong
answer rather than a missed line.

---

## 2. Defending measurement validity

This is the part that separates a benchmark platform from a number generator.

### The five threats

| Threat | Example | Defense |
|---|---|---|
| **Environmental confound** | 9p/drvfs at 69 MB/s vs tmpfs at 424 MB/s makes version B look slower | Filesystem type in the fingerprint; compare service refuses I/O comparisons across mounts |
| **Execution-mode confound** | bare at $0.003 vs default at $0.111 makes model B look 38× more expensive | Mode recorded per run; cost comparison blocked across modes |
| **Sampling noise** | One trial, one lucky result | Repeats with n, spread, and confidence interval; n=1 is displayed as n=1 |
| **Fixture drift** | A fixture repo changed between runs | `fixture_hash` per case; suite validation; comparison flags mismatch |
| **Verifier drift** | Scoring logic changed without a version bump | Verifier version recorded per execution; definition hash enforced |

### Benchmark methodology rules

These are enforced in code, not left to discipline:

1. **Identical conditions across arms.** Prompt, repository, tool permissions, context
   configuration, and evaluation criteria must match. The planner computes a condition hash per
   arm and the compare service refuses to rank arms whose hashes differ.
2. **Repeat.** Default repeats ≥3 for metered comparisons. A single run is reported as a single
   run.
3. **Alternate or randomize execution order.** Sequential A-then-B ordering lets warm caches and
   rate limits favour one arm. The profile supports `order: alternate | random | sequential`,
   with `sequential` explicitly recorded as a limitation.
4. **Record every environmental difference.** The fingerprint diff is always shown, never
   hidden behind a "compare" button.
5. **Never rank by speed alone.** Every ranking view shows quality, latency, and cost together.
   The API response carries `ranking_basis` and `ranking_warning` fields so a client cannot
   render a speed-only leaderboard by accident.
6. **Cost is reported, not computed.** `total_cost_usd` is stored as observed. There is no rate
   table to recompute from.
7. **Fixed overhead is separated.** The ~$0.11 system-prompt floor in default mode is reported
   as overhead, not attributed to the model under test.

### What a result is allowed to claim

| Situation | Permitted claim |
|---|---|
| n=1, no verification | "Observed once. Not a trend." |
| Verified pass, single run | "This case passed, verified by \<verifier\>." |
| 3 repeats, all pass | "Passed 3/3. Spread: \<x\>. CI: \<y\>." |
| Different mounts | "Not comparable — filesystem differs." |
| Different execution modes | "Not comparable — execution mode differs." |
| Missing ground truth | "Cannot compute. Dataset has 0 labelled cases." |
| Unverified adapter | "Measured by an unverified adapter. Do not treat as a product result." |

The platform should make an overclaim structurally difficult. That means the API returns
`comparable: false` rather than a ranked list, and the UI renders the reason.

### Ground-truth quality gates

A retrieval metric over a thin dataset is worse than no metric, because it looks like a result.
Enforced minimums before a metric is reported at all:

| Metric | Minimum | Below minimum |
|---|---|---|
| Precision@K / Recall@K / MRR | 20 labelled queries | Reported as `INSUFFICIENT_DATA` with the actual count |
| Compaction retention | 5 scenarios | Same |
| Model success rate | 10 cases per category | Same |
| Routing selection accuracy | 15 labelled tasks | Same |
| Memory health check | 10 fixtures (5 good, 5 bad) | Same |

Dataset size is displayed next to every derived metric. Always.

### Statistical honesty

- Report n, mean, median, spread, and a 95% interval for repeated trials.
- For small n, prefer showing the raw values alongside the summary. Three numbers are more
  honest than a mean of three numbers.
- Do not compute a p-value on 3 samples and present it as significance.
- When a difference is within noise, say so. A platform that always finds a winner is not
  measuring anything.

---

## 3. Testing the safety-critical paths

| Path | Test |
|---|---|
| Destructive command in a parameter | Rejected at validation; never reaches spawn |
| Path traversal in an artifact download | Resolved through the index; escapes are impossible |
| Secret in a parameter | Rejected before argv construction |
| Secret in captured output | Redacted; detection logged |
| Privileged audit without approval | Refused with `AUTHORIZATION_REQUIRED` |
| Production path write attempt | Refused; read-only default enforced |
| Run outside its isolated workspace | Refused |
| Cancellation during a metered call | Process group killed; partial evidence kept; cost recorded as spent |

The last one matters: cancelling a metered run does not refund the spend. The run records
`actual_cost_usd` for what was consumed.

---

## 4. Testing the unverifiable

The Windows and macOS monitor adapters cannot be tested here. What *can* be tested:

- The adapter interface contract, using a fake adapter.
- That `verified: false` propagates to the run, the metric, the report, and the API.
- That a run depending on an unverified adapter reports `UNVERIFIED_ADAPTER` rather than
  producing numbers.

The rule: **an unverified adapter must never produce a number that reaches a report as a
product result.** That is testable without Windows hardware, and it is the property that
matters.

---

## 5. Continuous verification

| Cadence | Check |
|---|---|
| Every commit | Unit + integration + API tests |
| Every commit | Contract tests against the installed CLI |
| Every commit | Dataset integrity (fixture hashes, schema) |
| Nightly | Full MVP audit set end-to-end |
| Nightly | `contract-drift-check` against the recorded contract |
| On CLI upgrade | Contract tests first — before any benchmark is trusted |
| Weekly | Retention and evidence-integrity audit |

The CLI-upgrade rule is the important one. When the product version changes, contract tests run
before anything else. A benchmark run against an unverified contract is a benchmark nobody
should trust.

---

## 6. Definition of done

A feature is done when:

1. It has tests, including the failure paths.
2. It produces evidence for anything it claims.
3. Its unsupported cases return `UNSUPPORTED_CAPABILITY` with a reason.
4. It does not fabricate a value for anything it cannot measure.
5. It records the environment and configuration needed to reproduce it.
6. Its documentation states its limitations.
7. Someone has actually run it and seen the output.

Point 7 is not optional. "Never claim a feature is implemented without verifying it" is the
master prompt's rule, and the only honest way to satisfy it is to run the thing.
