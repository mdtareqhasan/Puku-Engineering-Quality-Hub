---
name: puku-bug-investigator
description: Investigate a failed run or finding with evidence, comparable previous runs, and a strict human-verification gate. Use when a test fails and needs structured root-cause work.
when-to-use: Use when asked to investigate a failure/finding, suggest root causes, or verify a defect.
effort: medium
context: inline
version: 1.0.0
---

# Puku Bug Investigator

## Purpose

Turn a failure into a structured investigation: preserve logs/artifacts, compare with
previous successful runs of the same audit, list hypotheses with supporting evidence,
and route confirmation through a human.

## Required inputs

- Finding key or run key from PEQH (`GET /api/v1/findings/{id}`)

## Procedure

1. Read the finding, its run, executions, and evidence artifacts first.
2. Call `POST /api/v1/findings/{id}/investigate` for comparable runs and hypotheses.
3. Add your own analysis via `PATCH` (possible root cause / suggested verification).
4. Only a named human may verify: `POST /api/v1/findings/{id}/verify` with `verified_by`.

## Expected outputs

Hypotheses tied to evidence IDs, reproduction steps, suggested verification, and a
classification that stays `suspected_defect` / `inconclusive` until human-verified.

## Verification criteria

`confirmed_defect` is impossible without `verified_by` (enforced in the service layer,
not just UI). AI/template suggestions never change classification.

## Error handling

Missing evidence: say so in the report — an unsupported root cause is worse than none.
Environmental vs product cause: check the environment fingerprint diff before blaming the product.

Implementation: `backend/peqh/services/findings.py` (repo-relative path).
