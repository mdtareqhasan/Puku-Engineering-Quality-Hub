---
name: puku-model-benchmark
description: Benchmark AI models on standardized PEQH tasks with verified scoring. Use when comparing models on code generation, debugging, or instruction following with cost/latency/quality trade-offs.
when-to-use: Use when asked which model performs best for an engineering task, or to run model-task-benchmark.
effort: medium
context: inline
version: 1.0.0
---

# Puku Model Benchmark

## Purpose

Run the PEQH `model-task-benchmark` audit: identical prompt, fixture, and verifier
across model arms; score verified success, latency, TTFT, tokens, and reported cost.

## Required inputs

- `models`: non-empty list of model IDs (discovered at runtime — never hardcoded)
- `suite`: dataset under `datasets/model_tasks/` (default `v1`)
- `confirm_spend: true` and a run `budget_ceiling_usd` (mandatory safety gate)
- Optional: `repeats`, `tasks_limit` (smoke runs), `execution_mode` (`bare` default)

## Procedure

1. Confirm the PEQH backend is up (`GET /health` on port 8000).
2. Estimate first: `POST /api/v1/audits/model-task-benchmark/estimate` — show cost to the user.
3. Create the run via `POST /api/v1/runs` with `auto_start: true` only after the user confirms spend.
4. Poll the run; inspect executions, metrics (`model.<id>.success_rate`, cost per verified success), and artifacts.

## Expected outputs

Per-model verified success rate with case counts, median latency/TTFT, tokens, total
reported cost, and cost per verified success — always together, never speed alone.

## Verification criteria

Every execution has a deterministic verdict (extracted code + fixture tests).
Cross-mode comparisons (bare vs default) are refused by the compare logic.

## Error handling

- `CAPABILITY_MISSING` / missing `confirm_spend`: stop, report the exact missing gate.
- `error_max_budget_usd`: record as a finding; raise the ceiling only with user approval.
- No code block extracted: execution is a failed case, not a platform crash.

Scripts and datasets live in this repository (`datasets/model_tasks/`, `fixtures/`);
reference them by repo-relative path — the skill spec documents only `SKILL.md`.
