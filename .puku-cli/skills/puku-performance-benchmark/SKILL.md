---
name: puku-performance-benchmark
description: Benchmark startup and runtime performance with repeated timings and series artifacts. Use when comparing product versions or measuring cold/warm startup.
when-to-use: Use when asked for startup benchmarks, performance comparisons, or to run runtime-benchmark.
effort: medium
context: inline
version: 1.0.0
---

# Puku Performance Benchmark

## Purpose

Run `runtime-benchmark` (repeated process-start timings: median/min/max) and
`runtime-sample` (CPU/RSS series around a workload) with environment fingerprints
so comparisons are honest.

## Required inputs

- `repeats` (default 5) for startup; `workload` for sampling
- Same host, same mount type for compared runs (fingerprint shows both)

## Procedure

1. Record an `env-snapshot` first; compare only runs with matching fingerprints.
2. Run the benchmark; inspect the series artifact, not just the headline number.
3. Report n, median, spread. A single sample is never a trend or a leak claim.

## Expected outputs

Startup median/min/max with sample count; RSS/CPU series; fingerprint diff vs baseline.

## Verification criteria

Repeats ≥3 all succeeded. I/O-sensitive numbers from the repo's 9p mount are flagged —
prefer fixtures on ext4 storage (`$HOME` in WSL).

## Error handling

Failed repetitions become findings; report how many of the repeats actually succeeded.

Benchmark implementations: `backend/peqh/services/handlers2.py` (repo-relative path).
