---
name: puku-memory-health-checker
description: Check project memory files for duplicates, contradictions and stale entries, with human-approval recommendations. Use when auditing PUKU.md or agent memory files.
when-to-use: Use when asked to audit memory health, find duplicate/contradictory instructions, or run memory-health-check.
effort: low
context: inline
version: 1.0.0
---

# Puku Memory Health Checker

## Purpose

Run `memory-health-check` over memory markdown: duplicate lines, overlapping lines with
opposite polarity, and stale dated entries become findings with recommendations.

## Required inputs

- `scan_dir`: directory of memory markdown (default `fixtures/memory/mixed` in PEQH)

## Procedure

1. Run the audit; group findings by type (duplicate / possible_contradiction / stale_entry).
2. Present recommendations to a human. **Never auto-overwrite memory files.**
3. Apply fixes only after explicit human approval, then re-run the checker.

## Expected outputs

Finding per issue with file, line numbers, detail, and a verification suggestion.

## Verification criteria

Re-running after an approved fix reduces the issue count. The checker is heuristic:
PUKU.md discovery order and memory formats are undocumented, so findings are labelled suspected.

## Error handling

Unreadable file: record an `unreadable` issue; continue with the rest of the directory.

Checker implementation: `backend/peqh/evaluation/memory_health.py` (repo-relative path).
