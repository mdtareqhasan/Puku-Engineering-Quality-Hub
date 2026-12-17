---
name: puku-regression-tester
description: Compare a candidate run against a pinned baseline and report metric drift beyond tolerance. Use when checking a release or version change for regressions.
when-to-use: Use when asked whether a new version regressed, or to create a baseline / run regression-compare.
effort: medium
context: inline
version: 1.0.0
---

# Puku Regression Tester

## Purpose

Create baselines from completed runs (`POST /api/v1/baselines`) and compare candidates
with `regression-compare`. Breaches are inconclusive findings until a human validates
the expected behaviour — never auto-labelled regressions.

## Required inputs

- `baseline_run_key` (required); optional `candidate_run_key` (defaults to latest COMPLETED run of the same audit)

## Procedure

1. Pin a baseline from a known-good completed run (check its fingerprint first).
2. Run the same audit on the candidate version/environment.
3. Run `regression-compare`; walk breaches with the user before calling anything a regression.
4. Optionally use `GET /api/v1/baselines/{id}/diff/{run}` for the same comparison.

## Expected outputs

Metric-by-metric baseline vs candidate table with deltas and breach flags.

## Verification criteria

Tolerances are defined per metric in `backend/peqh/services/regression.py`
(repo-relative path). Metrics without thresholds stay informational.

## Error handling

Baseline or candidate missing: stop with the missing run key named; never substitute a different audit silently.
