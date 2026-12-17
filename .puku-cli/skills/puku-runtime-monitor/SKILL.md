---
name: puku-runtime-monitor
description: Monitor CPU, memory and process behavior over time, including memory-growth slopes and anomaly candidates. Use when investigating resource usage or possible leaks.
when-to-use: Use when asked to watch runtime resources, check memory growth, or run runtime-sample / memory-growth-check / anomaly-scan.
effort: medium
context: inline
version: 1.0.0
---

# Puku Runtime Monitor

## Purpose

Sample a workload's process tree (psutil): RSS peak, CPU, process counts; estimate
memory-growth slope; scan stored series for statistical anomalies.

## Required inputs

- `workload` command (default `sleep 2` / `sleep 6`); sampling interval; max duration

## Procedure

1. Run `runtime-sample` for a quick series or `memory-growth-check` for a slope.
2. Run `anomaly-scan` over a metric history (needs ≥5 samples) for candidates.
3. State the series length and confidence with every conclusion.

## Expected outputs

Time-series artifacts, peak RSS, slope in MB/s, z-scores. Slope findings are
`inconclusive` by design — a short series never proves a leak.

## Verification criteria

Samples ≥5 for growth/anomaly claims. Windows/macOS adapters are unverified and
produce no numbers until probed natively.

## Error handling

Workload fails to start: record exit code and classify as infrastructure failure,
not a product result.

Monitor code: `backend/peqh/services/handlers.py` + `handlers2.py` (repo-relative paths).
